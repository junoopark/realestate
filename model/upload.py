"""연구 모형 결과를 서비스 API 에 올리기 — model.run 이 쓴 폴더(forecast.json · backtest_h{h}.csv)를 POST /ai/forecast/research/runs 로.

  python -m model.upload model-output --api https://… [--force]

관리자 토큰은 명령줄이 아니라 환경변수 POLICY_ADMIN_TOKEN 으로만 받는다(로그에 남지 않게).
DB 에 직접 쓰지 않는다: DATABASE_URL 은 저장소 비밀값에 두지 않는다는 원칙(docs/연구모형-이식-설계.md 3절).
"""

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import requests

HEADERS = {"User-Agent": "KHMI-model/0.1"}
BACKTEST_COLUMNS = ["t", "region", "h", "y", "e2", "e1", "ar", "trend", "p_up", "p_down", "y_up", "y_down"]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


class UploadError(Exception):
    """올리지 못했다(주소·토큰·서버 응답)."""


def api_base(url: str) -> str:
    """HTTPS API 주소(로컬 점검만 http://localhost 허용). 계정 정보·쿼리가 든 주소는 받지 않는다."""
    base = (url or "").strip().rstrip("/")
    parts = urlsplit(base)
    local = parts.scheme == "http" and parts.hostname in LOCAL_HOSTS
    if not (parts.scheme == "https" or local) or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise UploadError("API 주소는 계정 정보·쿼리 없는 https 주소여야 합니다.")
    return base


def admin_token() -> str:
    token = os.environ.get("POLICY_ADMIN_TOKEN", "").strip()
    if not token:
        raise UploadError("환경변수 POLICY_ADMIN_TOKEN 이 없습니다.")
    return token


def wake(base: str, tries: int = 6, wait: float = 15) -> None:
    """Render 무료 플랜은 잠들어 있을 수 있다 — /health 로 먼저 깨운다(최대 약 90초)."""
    for attempt in range(tries):
        try:
            if requests.get(f"{base}/health", timeout=30, headers=HEADERS).status_code == 200:
                return
        except requests.RequestException:
            pass
        if attempt < tries - 1:
            time.sleep(wait)


def remote_meta(base: str) -> dict | None:
    """화면에 내는 실행의 지문(GET /ai/forecast/research/meta). 서버에 아직 이 API 가 없거나 읽지 못하면 None."""
    try:
        response = requests.get(f"{base}/ai/forecast/research/meta", timeout=60, headers=HEADERS)
        if response.status_code != 200:
            return None
        return response.json()
    except (requests.RequestException, ValueError):
        return None


def _clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def backtest_rows(frames: dict[int, pd.DataFrame]) -> list[dict]:
    """{h: 백테스트 표} → 올릴 줄. 서버가 저장하는 열만, 소수 6자리(서버 열은 REAL)."""
    rows = []
    for h, frame in sorted(frames.items()):
        table = frame.assign(h=h)[BACKTEST_COLUMNS]
        for record in table.to_dict("records"):
            row = {k: _clean(round(v, 6) if isinstance(v, float) else v) for k, v in record.items()}
            row.update(t=str(row["t"]), h=int(h), y_up=int(row["y_up"]), y_down=int(row["y_down"]))
            rows.append(row)
    return rows


def body_from_dir(out: str | os.PathLike) -> dict:
    out = Path(out)
    with open(out / "forecast.json", encoding="utf-8") as fh:
        result = json.load(fh)
    frames = {h: pd.read_csv(out / f"backtest_h{h}.csv", encoding="utf-8-sig", dtype={"t": str}) for h in result["horizons"]}
    return {"result": result, "backtests": backtest_rows(frames)}


def post(base: str, token: str, body: dict, *, force: bool = False, tries: int = 3) -> dict:
    """POST /ai/forecast/research/runs. 연결 오류·5xx 는 잠깐 쉬고 다시 시도한다. 4xx(검사 실패·인증)는 바로 UploadError."""
    data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    headers = {**HEADERS, "Content-Type": "application/json", "X-Admin-Token": token}
    last = ""
    for attempt in range(tries):
        try:
            response = requests.post(f"{base}/ai/forecast/research/runs", data=data, headers=headers,
                                     params={"force": "true"} if force else None, timeout=180, allow_redirects=False)
        except requests.RequestException as exc:
            last = type(exc).__name__
        else:
            if response.status_code in (200, 201):
                return response.json()
            detail = _detail(response)
            if response.status_code < 500:
                raise UploadError(f"HTTP {response.status_code}: {detail}")
            last = f"HTTP {response.status_code}: {detail}"
        if attempt < tries - 1:
            time.sleep(20)
    raise UploadError(f"결과를 올리지 못했습니다({last}).")


def _detail(response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return response.text[:300]
    if isinstance(detail, list):        # pydantic 검사 오류: 위치와 문장만
        return "; ".join(f"{'.'.join(map(str, d.get('loc', [])))}: {d.get('msg')}" for d in detail[:5])
    return str(detail)[:300]


def upload_dir(out: str | os.PathLike, base: str, *, force: bool = False) -> dict:
    base, token = api_base(base), admin_token()
    body = body_from_dir(out)
    if body["result"].get("source", {}).get("quick"):
        raise UploadError("점검용(--quick) 결과는 올리지 않습니다.")
    wake(base)
    return post(base, token, body, force=force)


def main():
    ap = argparse.ArgumentParser(description="연구 모형 결과를 서비스 API 에 올리기 (토큰: 환경변수 POLICY_ADMIN_TOKEN)")
    ap.add_argument("out", nargs="?", default="model-output", help="model.run 의 결과 폴더")
    ap.add_argument("--api", default=os.environ.get("POLICY_API_BASE_URL", ""), help="API 주소. 비우면 환경변수 POLICY_API_BASE_URL")
    ap.add_argument("--force", action="store_true", help="화면보다 이른 결정월도 올리기(되돌릴 때만)")
    args = ap.parse_args()
    try:
        saved = upload_dir(args.out, args.api, force=args.force)
    except UploadError as exc:
        print(f"올리기 실패: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"올림: {saved['status']} run {saved['run_id']} 결정월 {saved['decision_month']} 백테스트 {saved['backtest_rows']}줄"
          f" (지운 옛 실행 {saved.get('removed_runs', 0)})")


if __name__ == "__main__":
    main()
