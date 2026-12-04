"""시장 특이점의 AI 요약 — 가장 크게 벗어난 사실 몇 개만 보내 3문장을 쓰게 하고, 지역 브리핑과 같은 검사를 통과해야 내보낸다.

특이점 목록 자체(market_scan.signals)는 코드가 만든다. 이 요약은 그 목록을 읽기 쉽게 묶은 것이며, 원인·전망·권유는 쓰지 않는다.
"""

import time
from datetime import datetime, timezone

from app.services import llm, market_scan, region_brief

SYSTEM = (
    "너는 한국 주택시장 통계를 문장으로 옮기는 편집자다. 정책 담당자가 읽을 '이달의 시장 특이점' 요약을 쓴다. 다음 규칙을 지킨다.\n"
    "1. [사실]에 있는 숫자만 쓴다. 숫자를 바꾸거나 반올림하거나 새로 계산하지 않는다.\n"
    "2. 변화율은 사실에 적힌 부호(+, -)를 그대로 붙여 쓴다. 예: +2.1%, -0.4%.\n"
    "3. 원인, 전망, 매수·매도 권유를 쓰지 않는다. 어느 지역의 어느 지표가 평소와 다른지만 서술한다.\n"
    "4. 문장마다 근거로 쓴 사실 번호를 facts 에 적는다. 그 문장의 숫자는 모두 그 사실들에 있어야 한다.\n"
    "5. '~습니다' 체의 평이한 문장 3개를 쓴다. 한 문장은 150자 이내다. 비슷한 지표의 사실은 한 문장으로 묶는다.\n"
    "6. 기준 시점(예: 2026년 9월 기준)이 같은 사실끼리 한 문장에 묶고 그 시점은 문장에서 한 번만 적는다. 기준 시점이 다른 사실을 같은 문장에 넣을 때는 그 숫자 바로 앞에 그 사실의 시점을 따로 적는다. sentences 의 항목 하나에는 문장 하나만 쓴다.\n"
    "반드시 JSON으로만 답한다."
)
BRIEF_TTL = 6 * 60 * 60
FALLBACK_TTL = 5 * 60
_briefs: dict[str, tuple[float, dict]] = {}


# v1 은 앞의 세 사실을 한 문장씩 옮기기만 했다. v2 에서 묶어 쓸 내용을 정해 주었고, v3 에서 기준 시점 규칙을 더했다.
# v4 는 같은 시점의 사실은 묶고 시점을 한 번만 적게 했다 (모두 2026-12-03).
PROMPT_VERSION = "v4"


def _prompt(facts: list[dict]) -> list[dict]:
    lines = "\n".join(f"[{item['id']}] {item['text']}" for item in facts)
    user = (f"[사실]\n{lines}\n\n[쓸 내용]\n"
            "문장 1: 가장 크게 벗어난 사실 한두 가지 (지역, 지표, 값, 얼마나 드문지)\n"
            "문장 2: 같은 지표가 여러 지역에서 함께 벗어났으면 그 지표와 지역들을 한 문장으로 묶는다\n"
            "문장 3: 아직 쓰지 않은 사실 가운데 한두 가지\n"
            "사실에 '가장 높은 수준', '가장 낮은 수준' 같은 표현이 있으면 그대로 옮긴다.")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def rule_sentences(facts: list[dict]) -> list[dict]:
    return [{"text": fact["text"], "facts": [fact["id"]]} for fact in facts[:3]]


def signals_brief() -> dict:
    """요약 문장과 그 근거 사실. 특이점이 2개보다 적으면 요약하지 않는다(문장 없이 그 사실만 알린다)."""
    result = market_scan.load_scan()
    facts = market_scan.signal_facts(result)
    base = {"facts": [{"id": fact["id"], "text": fact["text"]} for fact in facts], "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if len(facts) < 2:
        return {**base, "sentences": [{"text": fact["text"], "facts": [fact["id"]]} for fact in facts], "source": "rule", "verified": True, "attempts": 0,
                "model": None, "problems": [], "usage": None, "note": "평소 범위를 벗어난 지표가 거의 없어 요약하지 않았습니다."}
    key = f"{result['digest']}:{llm.configured()}"
    hit = _briefs.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    written = region_brief.stored_or_written("signals", "all", result["digest"], lambda: region_brief.write_verified(
        facts, _prompt(facts), rule_sentences(facts), label="signals brief", max_tokens=900), version=PROMPT_VERSION)
    out = {**base, **written}
    _briefs[key] = (time.time() + (BRIEF_TTL if written["source"] == "llm" else FALLBACK_TTL), out)
    return out
