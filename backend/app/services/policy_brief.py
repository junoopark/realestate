"""정책 브리핑 — 대책 하나를 세 문장으로 옮긴다. 근거는 팀이 공식 발표를 읽고 정리한 정책 원장(policy-ledger)뿐이다.

원장의 항목(요약, 핵심 내용, 앞선 정책과 달라진 점, 시행 시점, 읽을 때 유의)을 번호 붙은 사실로 보내고,
LLM 이 쓴 문장의 숫자가 그 사실에 있는지 검사한 뒤 내보낸다. 통과하지 못하면 원장의 문장을 그대로 보여 준다.
정책이 옳은지, 효과가 있었는지, 가격이 어떻게 될지는 쓰지 않는다.
"""

import hashlib
import time
from datetime import datetime, timezone

from app.services import llm, region_brief
from app.services.ask import ADVICE_OUT
from app.services.content_store import get_content, read_seed

BRIEF_TTL = 6 * 60 * 60
FALLBACK_TTL = 5 * 60
_briefs: dict[str, tuple[float, dict]] = {}

SYSTEM = (
    "너는 한국 주택 정책 발표를 읽기 쉽게 옮기는 편집자다. 다음 규칙을 지킨다.\n"
    "1. [사실]에 있는 내용만 쓴다. 숫자·날짜·금액은 사실에 적힌 그대로 쓰고, 바꾸거나 새로 계산하지 않는다.\n"
    "2. 발표·계획·시행을 사실에 적힌 대로 구분한다. 계획을 이미 시행된 것처럼 쓰지 않는다.\n"
    "3. 정책이 옳은지, 효과가 있었는지, 가격이 어떻게 될지는 쓰지 않는다. 사라·팔라는 권유도 쓰지 않는다.\n"
    "4. 문장마다 근거로 쓴 사실 번호를 facts 에 적는다. 그 문장의 숫자는 모두 그 사실들에 있어야 한다.\n"
    "5. '~습니다' 체의 평이한 문장 3개를 쓴다. 한 문장은 150자 이내다.\n"
    "6. 날짜가 서로 다른 사실을 한 문장에 쓸 때는 내용마다 그 날짜를 적는다. 한 날짜로 묶어 쓰지 않는다.\n"
    "반드시 JSON으로만 답한다."
)


class NotFound(Exception):
    """원장에 없는 대책."""


def _ledger() -> dict:
    try:
        return get_content("policy-ledger") or {}
    except Exception:
        return read_seed("policy-ledger") or {}


def policy_facts(policy: dict) -> list[dict]:
    """원장의 항목을 번호 붙은 사실로. 문장 검사가 숫자를 이 글과 대조한다."""
    facts = []

    def add(label, text):
        if text:
            facts.append({"id": f"P{len(facts) + 1}", "text": f"{label}: {text}", "signed": [], "compare": None})

    add("발표", f"{policy.get('name')} ({policy.get('agency')}, {policy.get('date')} 발표, 상태: {policy.get('status')})")
    add("요약", policy.get("summary"))
    for line in policy.get("highlights") or []:
        add("핵심 내용", line)
    add("앞선 정책과 달라진 점", policy.get("change"))
    add("시행 시점", policy.get("timing"))
    add("읽을 때 유의", policy.get("reading"))
    return facts


def _pick(facts: list[dict], label: str) -> dict | None:
    return next((fact for fact in facts if fact["text"].startswith(label + ":")), None)


def rule_sentences(facts: list[dict]) -> list[dict]:
    """LLM 없이 원장의 문장을 그대로 옮긴 세 문장: 요약, 달라진 점, 유의점."""
    picked = [fact for fact in (_pick(facts, "요약"), _pick(facts, "앞선 정책과 달라진 점"), _pick(facts, "읽을 때 유의")) if fact]
    return [{"text": fact["text"].split(": ", 1)[1], "facts": [fact["id"]]} for fact in picked]


def _prompt(policy: dict, facts: list[dict]) -> list[dict]:
    lines = "\n".join(f"[{item['id']}] {item['text']}" for item in facts)
    user = (f"[대책] {policy.get('name')}\n\n[사실]\n{lines}\n\n[쓸 내용]\n"
            "문장 1: 무엇을 발표했나 (요약과 핵심 내용)\n문장 2: 앞선 정책과 무엇이 달라졌나\n문장 3: 언제부터인지와 읽을 때 확인할 점")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def brief(policy_id: str) -> dict:
    ledger = _ledger()
    policy = next((item for item in ledger.get("policies") or [] if item.get("id") == policy_id), None)
    if not policy:
        raise NotFound("원장에 없는 대책입니다.")
    facts = policy_facts(policy)
    digest = hashlib.sha1("\n".join(fact["text"] for fact in facts).encode()).hexdigest()[:12]
    key = f"{policy_id}:{digest}:{llm.configured()}"
    hit = _briefs.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    written = region_brief.stored_or_written("policy", policy_id, digest, lambda: region_brief.write_verified(
        facts, _prompt(policy, facts), rule_sentences(facts), label=f"policy brief ({policy_id})", banned_words=ADVICE_OUT, periods=False))
    out = {"id": policy_id, "name": policy.get("name", ""), "facts": [{"id": fact["id"], "text": fact["text"]} for fact in facts],
           "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **written}
    _briefs[key] = (time.time() + (BRIEF_TTL if written["source"] == "llm" else FALLBACK_TTL), out)
    return out
