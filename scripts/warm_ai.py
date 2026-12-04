"""AI 문장을 미리 만들어 두고, 검증 통과율과 걸린 시간을 잰다.

서버의 AI 주소를 차례로 불러 검증을 통과한 문장이 DB(ai_outputs)에 보관되게 한다. 한 번 돌려 두면 그 뒤에는 같은 자료에
모델을 다시 부르지 않으므로, 발표나 시연 전에 실행해 두면 모델의 요청 한도나 응답 지연에 시연이 걸리지 않는다.
결과 표는 docs/ai-log.md 의 '재 본 것'에 옮겨 적는다.

    python scripts/warm_ai.py                          # 로컬 서버 (http://127.0.0.1:8000)
    python scripts/warm_ai.py https://www.khmi.kr/api  # 운영 서버
    python scripts/warm_ai.py --only report            # 지역 검토 보고서만 (brief · report · policy · signals 중에서)

모델의 분당 요청 한도에 걸리지 않게 호출 사이에 쉰다(--pause 초, 기본 4초). 규칙 문장으로 대신된 항목은 마지막에 따로 알린다.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SIDO = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]


def get(base: str, path: str, **params) -> tuple[dict | None, float, str | None]:
    url = base.rstrip("/") + path + ("?" + urllib.parse.urlencode(params) if params else "")
    started = time.monotonic()
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "KHMI-AI/0.1 (warm-up)"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read().decode("utf-8")), time.monotonic() - started, None
    except urllib.error.HTTPError as error:
        return None, time.monotonic() - started, f"HTTP {error.code}"
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        return None, time.monotonic() - started, type(error).__name__


def jobs(base: str, only: set[str]):
    if "signals" in only:
        yield "signals", "시장 특이점 요약", "/ai/signals/brief", {}, lambda body: body
    if "policy" in only:
        ledger, _, error = get(base, "/policies/ledger")
        for policy in (ledger or {}).get("policies", []):
            yield "policy", policy["short"], "/ai/policy/brief", {"id": policy["id"]}, lambda body: body
        if error:
            print(f"정책 원장을 받지 못했습니다 ({error})", file=sys.stderr)
    if "report" in only:
        for region in SIDO:
            yield "report", region, "/ai/region/report", {"region": region}, lambda body: body["summary"]
    if "brief" in only:
        for region in SIDO:
            for months in (1, 3, 6, 12, 24):
                yield "brief", f"{region} {months}개월", "/ai/region/brief", {"region": region, "months": months}, lambda body: body


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8000")
    parser.add_argument("--only", action="append", choices=["brief", "report", "policy", "signals"])
    parser.add_argument("--pause", type=float, default=4.0, help="호출 사이에 쉬는 초")
    args = parser.parse_args()
    only = set(args.only or ["signals", "policy", "report"])
    rows = []
    for kind, name, path, params, pick in jobs(args.base, only):
        body, seconds, error = get(args.base, path, **params)
        written = pick(body) if body else {}
        usage = written.get("usage") or {}
        rows.append({"kind": kind, "name": name, "source": written.get("source", error or "?"), "attempts": written.get("attempts"), "seconds": round(seconds, 2),
                     "model_seconds": usage.get("seconds"), "tokens": (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0),
                     "problems": written.get("problems") or []})
        row = rows[-1]
        print(f"{kind:8} {name:12} {row['source']:5} 시도 {row['attempts']} · 응답 {row['seconds']}초 · 모델 {row['model_seconds']}초 · 토큰 {row['tokens']}"
              + (f" · {row['problems'][0][:80]}" if row["problems"] else ""), flush=True)
        # 모델을 실제로 부른 경우에만 쉰다 (보관된 문장을 돌려받았으면 바로 다음으로).
        if usage or written.get("source") == "rule":
            time.sleep(args.pause)
    print()
    for kind in sorted({row["kind"] for row in rows}):
        part = [row for row in rows if row["kind"] == kind]
        llm = [row for row in part if row["source"] == "llm"]
        first = [row for row in llm if row["attempts"] == 1]
        timed = sorted(row["model_seconds"] for row in llm if row["model_seconds"])
        print(f"{kind}: {len(part)}건 가운데 AI 문장 {len(llm)}건 (첫 시도 통과 {len(first)}건, 다시 써서 통과 {len(llm) - len(first)}건), 규칙 문장 {len(part) - len(llm)}건"
              + (f" · 모델 응답 중앙값 {timed[len(timed) // 2]}초" if timed else ""))
    failed = [row for row in rows if row["source"] != "llm"]
    for row in failed:
        print(f"  규칙 문장: {row['kind']} {row['name']} — {'; '.join(row['problems'])[:200] or row['source']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
