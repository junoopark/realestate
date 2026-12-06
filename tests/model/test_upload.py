"""결과 올리기(model/upload.py)와 model.run --api 의 건너뛰기. 네트워크는 쓰지 않는다(requests 를 바꿔 끼운다)."""

import json
import math
from pathlib import Path

import pandas as pd
import pytest

from model import predict, run, upload

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_api_base_accepts_https_and_local_only():
    assert upload.api_base("https://api.example.test/") == "https://api.example.test"
    assert upload.api_base("http://127.0.0.1:8765") == "http://127.0.0.1:8765"
    for bad in ("http://api.example.test", "https://user:pw@api.example.test", "https://api.example.test/?x=1", "", "ftp://x"):
        with pytest.raises(upload.UploadError):
            upload.api_base(bad)


def test_backtest_rows_keep_stored_columns_round_and_blank_nan():
    frame = pd.DataFrame({"t": ["2021-01"], "region": ["서울"], "y": [0.1234567891], "zero": [0.0], "e2": [float("nan")],
                          "e1": [0.2], "ar": [0.3], "trend": [0.4], "rf": [0.5], "p_up": [0.25], "p_down": [0.0001234567],
                          "y_up": [1.0], "y_down": [0.0]})
    [row] = upload.backtest_rows({6: frame})
    assert row == {"t": "2021-01", "region": "서울", "h": 6, "y": 0.123457, "e2": None, "e1": 0.2, "ar": 0.3, "trend": 0.4,
                   "p_up": 0.25, "p_down": 0.000123, "y_up": 1, "y_down": 0}
    assert isinstance(row["y_up"], int) and json.dumps(row, allow_nan=False)


def test_body_from_dir_reads_run_output(tmp_path):
    (tmp_path / "forecast.json").write_text(json.dumps({"horizons": [3], "source": {"quick": False}}), encoding="utf-8")
    pd.DataFrame({"t": ["2021-01", "2021-02"], "region": ["서울", "부산"], "y": [1.0, 2.0], "zero": 0.0, "trend": 0.1, "ar": 0.2,
                  "rf": 0.3, "et": 0.3, "xgb": 0.3, "e1": 0.3, "e2": 0.25, "p_up": 0.1, "p_up_ar": 0.2, "p_down": 0.0,
                  "p_down_ar": 0.0, "y_up": [0, 1], "y_down": 0}).to_csv(tmp_path / "backtest_h3.csv", index=False, encoding="utf-8-sig")
    body = upload.body_from_dir(tmp_path)
    assert [r["t"] for r in body["backtests"]] == ["2021-01", "2021-02"] and body["backtests"][1]["y_up"] == 1
    assert set(body["backtests"][0]) == set(upload.BACKTEST_COLUMNS)


def test_upload_dir_refuses_quick_results(tmp_path, monkeypatch):
    monkeypatch.setenv("POLICY_ADMIN_TOKEN", "t")
    (tmp_path / "forecast.json").write_text(json.dumps({"horizons": [], "source": {"quick": True}}), encoding="utf-8")
    with pytest.raises(upload.UploadError, match="점검용"):
        upload.upload_dir(tmp_path, "https://api.example.test")


class _Resp:
    def __init__(self, status, data=None):
        self.status_code, self._data, self.text = status, data, json.dumps(data)

    def json(self):
        return self._data


def test_post_retries_server_errors_but_not_rejections(monkeypatch):
    monkeypatch.setattr(upload.time, "sleep", lambda s: None)
    replies = [_Resp(503, {"detail": "잠시 뒤"}), _Resp(201, {"status": "created", "run_id": 3})]
    sent = []

    def fake_post(url, data=None, headers=None, params=None, timeout=None, allow_redirects=None):
        sent.append((url, headers["X-Admin-Token"], params, json.loads(data)))
        return replies.pop(0)

    monkeypatch.setattr(upload.requests, "post", fake_post)
    assert upload.post("https://api.example.test", "t", {"result": {}, "backtests": []}) == {"status": "created", "run_id": 3}
    assert len(sent) == 2 and sent[0][0] == "https://api.example.test/ai/forecast/research/runs" and sent[0][1:3] == ("t", None)

    detail = [{"loc": ["body", "backtests", 0, "y"], "msg": "Input should be a valid number"}]
    monkeypatch.setattr(upload.requests, "post", lambda *a, **k: _Resp(422, {"detail": detail}))
    with pytest.raises(upload.UploadError, match="HTTP 422: body.backtests.0.y: Input should be a valid number"):
        upload.post("https://api.example.test", "t", {})

    def down(*a, **k):
        raise upload.requests.ConnectionError("down")

    monkeypatch.setattr(upload.requests, "post", down)
    with pytest.raises(upload.UploadError, match="ConnectionError"):
        upload.post("https://api.example.test", "t", {})
    with pytest.raises(ValueError):          # NaN 은 보내기 전에 막는다(서버 열에 NaN 을 넣지 않게)
        upload.post("https://api.example.test", "t", {"y": math.nan})


class _Trained(Exception):
    pass


@pytest.mark.parametrize("same", [True, False])
def test_run_with_api_skips_training_when_inputs_match_the_live_run(tmp_path, monkeypatch, same):
    monkeypatch.setenv("POLICY_ADMIN_TOKEN", "t")
    monkeypatch.setattr(run, "fingerprint", lambda table: "f" * 64)
    monkeypatch.setattr(upload, "wake", lambda base: None)
    live = {"active": True, "run_id": 7, "decision_month": "2026-11", "model_version": predict.MODEL_VERSION,
            "input_sha256": "f" * 64 if same else "e" * 64}
    monkeypatch.setattr(upload, "remote_meta", lambda base: live)

    def trained(*a, **k):
        raise _Trained

    monkeypatch.setattr(predict, "forecast", trained)
    out = tmp_path / "out"
    monkeypatch.setattr("sys.argv", ["run", "--bundle", str(FIXTURES / "bundle.json.gz"), "--api", "https://api.example.test",
                                     "--out", str(out)])
    if same:
        run.main()
        assert json.loads((out / "skipped.json").read_text(encoding="utf-8"))["run_id"] == 7
        assert not (out / "forecast.json").exists()
    else:
        with pytest.raises(_Trained):
            run.main()
