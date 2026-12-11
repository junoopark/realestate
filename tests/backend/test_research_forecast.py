"""연구 모형 전망(/ai/forecast/research*): 올리기 검사, 저장·교체·정리, 읽기와 캐시. 모형은 돌리지 않고 모양만 맞춘 결과를 쓴다."""

import copy
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import ForecastBacktest, ForecastRun
from app.db.session import get_engine
from app.services import cache
from app.services.regions import SIDO
from app.services.research_forecast import fixed, month_add, signed

TOKEN = "test-admin"
AUTH = {"X-Admin-Token": TOKEN}
BACKTEST_MONTHS = ("2021-01", "2021-02", "2021-03")


def make_run(decision="2026-11", sha="a", horizons=(3, 6), quick=False) -> dict:
    """model.run 이 올리는 본문과 같은 모양: 17개 시도 × 기간, 세종 6개월만 보류, 백테스트 3개 결정월."""
    base = month_add(decision, -1)
    regions = []
    for region in SIDO:
        entries = []
        for h in horizons:
            published = not (region == "세종" and h == 6)
            stats = {"n": len(BACKTEST_MONTHS), "mae": 0.3, "baseline_mae": 0.6, "ar_mae": 0.4, "skill": 0.5,
                     "skill_vs_ar": 0.25, "coverage80": 0.8, "coverage_n": 2}
            entry = {"h": h, "target_period": month_add(base, h), "published": published,
                     "reason": None if published else "백테스트 기간에 6개월 오차가 직전 값 유지보다 작지 않았습니다.",
                     "change_pct": None, "lo_pct": None, "hi_pct": None, "point": None, "lo": None, "hi": None,
                     "p_up": None, "p_down": None, "alert": None, "backtest": stats}
            if published:
                entry.update({"change_pct": 1.2, "lo_pct": 0.8, "hi_pct": 1.6, "point": 101.2, "lo": 100.8, "hi": 101.6,
                              "p_up": 0.6 if region == "서울" else 0.2, "p_down": 0.01, "alert": "up" if region == "서울" else "mid",
                              "models": {"e1": 1.1, "trend": 1.3, "ar": 0.9, "rf": 1.0, "et": 1.1, "xgb": 1.2}})
            entries.append(entry)
        regions.append({"region": region, "now": 100.0, "horizons": entries})
    pooled = {"from": BACKTEST_MONTHS[0], "to": BACKTEST_MONTHS[-1], "n": len(BACKTEST_MONTHS) * len(SIDO),
              "mae": {"baseline": 0.6, "ar": 0.4, "trend": 0.35, "e1": 0.32, "e2": 0.3}, "skill": 0.5, "skill_vs_ar": 0.25,
              "events": {e: {"base_rate": 0.1, "events": 5, "pr_auc_e1": 0.7, "brier_e1": 0.07, "pr_auc_ar": 0.6, "brier_ar": 0.08}
                         for e in ("up", "down")}}
    summary = {str(h): {"target_period": month_add(base, h), "published": 16 if h == 6 else 17,
                        "withheld": ["세종"] if h == 6 else [], "up": ["서울"], "down": [], "backtest": pooled,
                        "alert_record": {e: {"flagged": 2, "happened": 3, "right": 1} for e in ("up", "down")},
                        "train": {"rows": 816, "from": "2022-09", "to": month_add(decision, -h), "fallback": {"up": False, "down": False}}}
               for h in horizons}
    result = {
        "schema": "khmi-research-forecast/1", "model_version": "dfmba10-e2-w4", "generated_at": "2026-12-07T01:00:00+00:00",
        "source": {"input": "indicators/bundle?set=all", "bundle_generated": "2026-12-07T00:30:00+00:00", "repo": "realestate",
                   "commit": "6d4d502" + "0" * 33, "input_sha256": (sha * 64)[:64], "quick": quick},
        "target": "V001", "label": "아파트 월세통합가격지수", "decision_month": decision, "base_period": base,
        "horizons": list(horizons),
        "model": {"name": "E2", "spec": "…", "window_years": 4, "n_features": 47, "features": ["V002_매매가격지수_100·로그Δ3"],
                  "policy_features": False, "baseline": "직전 값 유지(변화 0)", "event_threshold_pct": {"up": 1.0, "down": -1.0},
                  "research": "노경수, DFMBA final-model-v4 10차 (ee2d0be)"},
        "rules": {"publish": "…", "band": "…", "alert": "…"},
        "carried_features": [{"feature": "V064_KOSPI_종가_100·로그Δ3", "months": 1}],
        "missing_features": [], "regions": regions, "summary": summary, "notes": ["연구 모형의 결과이며 확정된 전망이 아닙니다."],
    }
    backtests = [{"t": t, "region": region, "h": h, "y": 0.5, "zero": 0.0, "trend": 0.45, "ar": 0.4, "rf": 0.41, "et": 0.42,
                  "xgb": 0.43, "e1": 0.42, "e2": 0.44, "p_up": 0.2, "p_up_ar": 0.25, "p_down": 0.01, "p_down_ar": 0.02,
                  "y_up": 0, "y_down": 0}
                 for h in horizons for t in BACKTEST_MONTHS for region in SIDO]
    return {"result": result, "backtests": backtests}


@pytest.fixture
def client(local_database, monkeypatch):
    from app.main import app
    monkeypatch.setenv("POLICY_ADMIN_TOKEN", TOKEN)
    cache.clear()
    with TestClient(app) as test_client:
        yield test_client
    cache.clear()


def upload(client, body, **kw):
    """NaN 을 그대로 보내려고 직접 직렬화한다(httpx 의 json= 은 NaN 을 거절한다). model.run 도 json.dumps 기본값으로 보낸다."""
    headers = {"Content-Type": "application/json", **kw.pop("headers", AUTH)}
    return client.post("/ai/forecast/research/runs", content=json.dumps(body, ensure_ascii=False).encode(), headers=headers, **kw)


def counts():
    with Session(get_engine()) as session:
        runs = session.execute(select(ForecastRun.id, ForecastRun.status, ForecastRun.decision_month).order_by(ForecastRun.id)).all()
        rows = session.scalar(select(func.count()).select_from(ForecastBacktest))
    return [(status, month) for _, status, month in runs], rows


def test_upload_then_read(client):
    assert client.get("/ai/forecast/research").status_code == 503
    assert client.get("/ai/forecast/research/meta").json() == {"active": False, "run_id": None, "model_version": None,
                                                               "decision_month": None, "base_period": None, "input_sha256": None,
                                                               "code_commit": None, "created_at": None}
    body = make_run()
    assert client.post("/ai/forecast/research/runs", json=body).status_code == 401
    assert client.post("/ai/forecast/research/runs", json=body, headers={"X-Admin-Token": "wrong"}).status_code == 401

    saved = client.post("/ai/forecast/research/runs", json=body, headers=AUTH)
    assert saved.status_code == 201 and saved.headers["cache-control"] == "no-store"
    assert saved.json() == {"status": "created", "run_id": 1, "decision_month": "2026-11", "input_sha256": "a" * 64,
                            "backtest_rows": 2 * 3 * 17, "removed_runs": 0}

    got = client.get("/api/ai/forecast/research")
    assert got.status_code == 200 and "max-age" in got.headers["cache-control"]
    data = got.json()
    assert data["schema"] == "khmi-research-forecast/1" and data["decision_month"] == "2026-11" and data["horizons"] == [3, 6]
    assert [r["region"] for r in data["regions"]] == SIDO
    assert data["summary"]["6"]["withheld"] == ["세종"] and data["summary"]["3"]["backtest"]["from"] == "2021-01"
    sejong = next(r for r in data["regions"] if r["region"] == "세종")["horizons"][1]
    assert sejong["published"] is False and sejong["change_pct"] is None and sejong["reason"]
    one = client.get("/ai/forecast/research", params={"region": "서울"}).json()
    assert [r["region"] for r in one["regions"]] == ["서울"] and one["regions"][0]["horizons"][0]["alert"] == "up"
    assert client.get("/ai/forecast/research", params={"region": "서울시"}).status_code == 404

    bt = client.get("/ai/forecast/research/backtest", params={"region": "서울", "h": 3}).json()
    assert bt["decision_month"] == "2026-11" and [r["t"] for r in bt["rows"]] == list(BACKTEST_MONTHS)
    assert bt["rows"][0] == {"t": "2021-01", "region": "서울", "h": 3, "y": 0.5, "e2": 0.44, "ar": 0.4, "trend": 0.45,
                             "p_up": 0.2, "p_down": 0.01, "y_up": 0, "y_down": 0}
    assert len(client.get("/ai/forecast/research/backtest").json()["rows"]) == 2 * 3 * 17

    meta = client.get("/ai/forecast/research/meta")
    assert meta.headers["cache-control"] == "no-store"
    assert meta.json()["active"] is True and meta.json()["input_sha256"] == "a" * 64 and meta.json()["base_period"] == "2026-10"


def test_same_fingerprint_is_not_rewritten_and_new_run_replaces_old(client):
    assert client.post("/ai/forecast/research/runs", json=make_run(sha="a"), headers=AUTH).status_code == 201
    again = client.post("/ai/forecast/research/runs", json=make_run(sha="a"), headers=AUTH)
    assert again.status_code == 200 and again.json()["status"] == "unchanged" and again.json()["backtest_rows"] == 102
    assert counts() == ([("active", "2026-11")], 102)

    client.get("/ai/forecast/research")       # 캐시에 2026-11 을 담아 둔다 → 새로 올리면 비워져야 한다
    assert client.post("/ai/forecast/research/runs", json=make_run("2026-12", sha="b"), headers=AUTH).status_code == 201
    assert client.get("/ai/forecast/research").json()["decision_month"] == "2026-12"
    assert counts() == ([("superseded", "2026-11"), ("active", "2026-12")], 204)

    # 화면보다 이른 결정월은 막고(재현 실행을 잘못 올리는 일), force 로만 되돌린다
    older = make_run("2026-10", sha="c")
    assert client.post("/ai/forecast/research/runs", json=older, headers=AUTH).status_code == 409
    assert client.post("/ai/forecast/research/runs", params={"force": True}, json=older, headers=AUTH).status_code == 201
    assert client.get("/ai/forecast/research/meta").json()["decision_month"] == "2026-10"

    # 최근 3회만 남긴다(백테스트도 함께)
    last = client.post("/ai/forecast/research/runs", json=make_run("2027-01", sha="d"), headers=AUTH).json()
    assert last["removed_runs"] == 1
    runs, rows = counts()
    assert runs == [("superseded", "2026-12"), ("superseded", "2026-10"), ("active", "2027-01")] and rows == 3 * 102


def test_six_month_only_run_and_nan_cells(client):
    body = make_run(horizons=(6,))
    body["backtests"][0]["e2"] = float("nan")       # 모형이 비운 칸 → null 로 저장
    saved = upload(client, body)
    assert saved.status_code == 201
    rows = client.get("/ai/forecast/research/backtest", params={"h": 6}).json()["rows"]
    assert len(rows) == 51 and [r["e2"] for r in rows if r["region"] == SIDO[0]] == [None, 0.44, 0.44]


def broken(change):
    body = make_run()
    change(body)
    return body


@pytest.mark.parametrize("change, status, words", [
    (lambda b: b["result"]["source"].update(quick=True), 422, "점검용"),
    (lambda b: b["result"].update(schema="khmi-research-forecast/2"), 422, "schema"),
    (lambda b: b["result"].update(base_period="2026-09"), 422, "base_period"),
    (lambda b: b["result"]["regions"].pop(), 422, "17개 시도"),
    (lambda b: b["result"]["regions"][0]["horizons"].pop(), 422, "예측 기간"),
    (lambda b: b["result"]["regions"][0]["horizons"][0].update(target_period="2027-02"), 422, "target_period"),
    (lambda b: b["result"]["regions"][0]["horizons"][0].update(change_pct=None), 422, "변화율"),
    (lambda b: b["backtests"].pop(), 422, "6개월 백테스트가 50줄"),
    (lambda b: b["backtests"].append(copy.deepcopy(b["backtests"][0])), 422, "두 번"),
    (lambda b: b["backtests"][0].update(region="전남광주"), 422, "17개 시도가 아닙니다"),
    (lambda b: b["backtests"][0].update(t="2026-09"), 422, "아직 실제 값이 없던"),
    (lambda b: b["backtests"][0].update(y=float("nan")), 422, "y"),
    (lambda b: b["backtests"][0].update(y_up=2), 422, "y_up"),
    (lambda b: b.update(extra=1), 422, "extra"),
])
def test_rejects_results_that_do_not_add_up(client, change, status, words):
    got = upload(client, broken(change))
    assert got.status_code == status and words in got.text, got.text
    assert counts() == ([], 0)


def test_admin_token_must_be_configured(client, monkeypatch):
    monkeypatch.delenv("POLICY_ADMIN_TOKEN")
    assert client.post("/ai/forecast/research/runs", json=make_run(), headers=AUTH).status_code == 503


@pytest.mark.parametrize(("value", "digits", "expected"), [
    # 기대값은 브라우저의 (value).toFixed(digits) · Math.round(value) 결과다. 파이썬 f'{110.25:.1f}' 는 '110.2', f'{0.125:.0%}' 는 '12%'.
    (110.25, 1, "110.3"), (110.75, 1, "110.8"), (106.16, 1, "106.2"), (1.15, 1, "1.1"), (-0.25, 1, "-0.3"), (-0.04, 1, "0.0"),
    (0.125 * 100, 0, "13"), (0.785 * 100, 0, "79"),
])
def test_fixed_rounds_like_the_web_page(value, digits, expected):
    assert fixed(value, digits) == expected


def test_signed_matches_the_web_signed():
    assert [signed(value) for value in (2.25, 3.5, -0.45, -0.04, 0.01)] == ["+2.3", "+3.5", "-0.5", "0.0", "0.0"]


def with_nation(body, **patch):
    entries = copy.deepcopy(body["result"]["regions"][0]["horizons"])
    for entry in entries:
        entry.update(p_up=None, p_down=None, alert=None)
    body["result"]["nation"] = {"region": "전국", "now": 101.9, "horizons": entries, "weights": {"경기": 0.27, "서울": 0.15},
                                "weights_period": "2021-09~2026-09", **patch}
    return body


def test_nation_entry_is_kept_and_checked(client):
    saved = upload(client, with_nation(make_run()))
    assert saved.status_code == 201, saved.text
    data = client.get("/ai/forecast/research").json()
    assert data["nation"]["region"] == "전국" and data["nation"]["weights"]["경기"] == 0.27
    assert data["nation"]["horizons"][0]["alert"] is None and len(data["regions"]) == 17
    # 지역 하나를 고른 응답에도 전국은 그대로 따라온다 (홈이 시도·전국을 한 번에 받는다)
    assert client.get("/ai/forecast/research", params={"region": "서울"}).json()["nation"]["now"] == 101.9


@pytest.mark.parametrize("patch, words", [
    ({"region": "수도권"}, "nation.region"),
    ({"weights": {"수도권": 1.0}}, "nation.weights"),
    ({"horizons": []}, "예측 기간"),
])
def test_rejects_broken_nation_entry(client, patch, words):
    got = upload(client, with_nation(make_run(), **patch))
    assert got.status_code == 422 and words in got.text, got.text


def test_run_without_nation_has_no_nation_key(client):
    assert upload(client, make_run()).status_code == 201
    assert "nation" not in client.get("/ai/forecast/research").json()


# ── 동인별 기여 (/ai/forecast/research/drivers) ────────────────────────────

GROUPS = [{"id": g, "name": g} for g in ("demand", "supply", "finance", "rental", "trigger", "macro", "momentum", "region")]


def with_drivers(body: dict, regions=(*SIDO, "전국")) -> dict:
    body = copy.deepcopy(body)
    r = body["result"]
    ids = [g["id"] for g in GROUPS]

    def block(h):
        n = len(BACKTEST_MONTHS)
        past = {"t": list(BACKTEST_MONTHS), "target": [month_add(month_add(t, -1), h) for t in BACKTEST_MONTHS],
                "y": [0.5] * n, "pred": [0.44] * n, "base": [0.2] * n, "c": {g: [0.03] * n for g in ids}, "residual": [0.06] * n}
        return {"past": past, "forecast": {"t": r["decision_month"], "target": month_add(r["base_period"], h), "pred": 1.2, "base": 0.4,
                                           "c": {g: 0.1 for g in ids}}}
    r["drivers"] = {"method": "TreeSHAP", "groups": GROUPS, "regions": {x: {str(h): block(h) for h in r["horizons"]} for x in regions}}
    return body


def test_drivers_are_served_separately_and_not_in_the_main_result(client):
    assert upload(client, with_drivers(make_run())).status_code == 201
    main = client.get("/ai/forecast/research").json()
    assert "drivers" not in main and main["regions"]                       # 홈이 받는 결과는 그대로 가볍다
    got = client.get("/ai/forecast/research/drivers", params={"region": "서울"}).json()
    assert got["region"] == "서울" and got["decision_month"] == "2026-11" and [g["id"] for g in got["groups"]] == [g["id"] for g in GROUPS]
    assert sorted(got["horizons"]) == ["3", "6"] and got["horizons"]["6"]["past"]["target"][0] == "2021-06"
    assert client.get("/ai/forecast/research/drivers", params={"region": "전국"}).json()["region"] == "전국"
    assert client.get("/ai/forecast/research/drivers", params={"region": "평양"}).status_code == 404


def test_run_without_drivers_answers_404_on_the_drivers_endpoint(client):
    assert upload(client, make_run()).status_code == 201
    response = client.get("/ai/forecast/research/drivers", params={"region": "서울"})
    assert response.status_code == 404 and "다음 모형 실행" in response.json()["detail"]


@pytest.mark.parametrize("breaks,words", [
    (lambda d: d["regions"].pop("부산"), "17개 시도"),
    (lambda d: d["regions"]["서울"].pop("3"), "예측 기간"),
    (lambda d: d["regions"]["서울"]["6"]["past"]["y"].pop(), "과거 분해"),
    (lambda d: d["regions"]["서울"]["6"]["forecast"]["c"].pop("macro"), "전망 분해"),
])
def test_rejects_broken_drivers(client, breaks, words):
    body = with_drivers(make_run())
    breaks(body["result"]["drivers"])
    response = upload(client, body)
    assert response.status_code == 422 and words in response.json()["detail"]
