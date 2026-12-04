"""지역 검토 보고서 — 한 지역의 상황, 정책 현황, 주의할 점을 한 장으로 모은다 (기관 투자자의 지역 검토 초안).

- 지역 상황: market_scan 이 계산한 지표의 현재 값, 1년 변화, 17개 시도 중 순위, 평소 범위를 벗어났는지
- 정책 현황: 규제지역 상태(zones), 정책 기조와 주요 대책(policy-ledger), 최근 공식 발표(policies)
- 주의할 점: 규칙으로 고른다 — 평소 범위를 벗어난 지표, 규제지역, 예측 경보, 최근 대책의 체크포인트, 자료의 한계
- 요약: 사실 목록만 보내 LLM 이 3~4문장을 쓰고, 지역 브리핑과 같은 검사(region_brief.check)를 통과해야 나간다

숫자와 주의 항목은 모두 코드가 만든다. LLM 은 요약 문장만 쓰며, 전망과 권유는 쓰지 않는다.
"""

import hashlib
import logging
import time
from datetime import datetime, timezone

from app.services import forecast, llm, market_scan, region_brief
from app.services.content_store import get_content, read_seed
from app.services.market_scan import BY_KEY, is_signal, show_base, show_change
from app.services.regions import SIDO

logger = logging.getLogger(__name__)

CAPITAL = ("서울", "경기", "인천")
REPORT_TTL = 15 * 60
GROUPS = (
    ("price", "가격", "매매·전세·월세가 1년 동안 어떻게 움직였나", ("sale_yoy", "jeonse_yoy", "rent_yoy", "jeonse_ratio", "conversion")),
    ("balance", "수급과 거래", "찾는 사람과 내놓는 사람, 거래의 양", ("sale_supply", "jeonse_supply", "rent_supply", "sale_tx", "rent_tx", "wolse_share")),
    ("supply", "공급", "새로 들어올 물량과 팔리지 않은 물량", ("permits", "completions", "unsold")),
    ("demand", "수요와 심리", "사람의 이동과 시장의 기대", ("net_migration", "households_yoy", "sentiment")),
)
ROW_NAMES = {
    "sale_yoy": "아파트 매매가격지수", "jeonse_yoy": "아파트 전세가격지수", "rent_yoy": "월세통합가격지수", "jeonse_ratio": "아파트 전세가율",
    "conversion": "아파트 전월세전환율", "sale_supply": "아파트 매매수급동향", "jeonse_supply": "아파트 전세수급동향", "rent_supply": "아파트 월세수급동향",
    "sale_tx": "매매 실거래 건수 (3개월 평균)", "rent_tx": "전월세 실거래 건수 (3개월 평균)", "wolse_share": "전월세 거래 중 월세 비중 (3개월)",
    "permits": "아파트 인허가 (12개월 합)", "completions": "아파트 준공 (12개월 합)", "unsold": "미분양 주택",
    "net_migration": "순이동자 수 (12개월 합)", "households_yoy": "주민등록 세대수", "sentiment": "주택시장 소비심리지수",
}
_reports: dict[str, tuple[float, dict]] = {}


def _content(key: str) -> dict | None:
    """검토한 자료. DB 에 닿지 않으면 저장소에 함께 올린 파일을 읽는다."""
    try:
        return get_content(key)
    except Exception:
        return read_seed(key)


def _ym(period: str) -> str:
    year, month = period.split("-")[:2]
    return f"{year}년 {int(month)}월"


def _ymd(date: str) -> str:
    year, month, day = date.split("-")
    return f"{year}년 {int(month)}월 {int(day)}일"


# ── 지역 상황 ─────────────────────────────────────────────────────────────

def _row(key: str, cell: dict) -> dict:
    spec = BY_KEY[key]
    return {"key": key, "label": ROW_NAMES[key], "period": cell["period"],
            "now": show_base(spec, cell["base"]) if cell["base"] is not None else "–",
            "change": show_change(spec, cell["change"]) if cell["change"] is not None else "–",
            "change_label": "1년 전 대비", "rank": cell.get("rank"), "of": cell.get("of"),
            "flag": cell["record"] if is_signal(cell) else None}


def _groups(cells: dict) -> list[dict]:
    return [{"id": group_id, "title": title, "question": question, "rows": [_row(key, cells[key]) for key in keys if key in cells]}
            for group_id, title, question, keys in GROUPS]


# ── 정책 현황 ─────────────────────────────────────────────────────────────

def zone_status(region: str, zones: dict | None) -> dict:
    """그 시도의 규제지역 상태: 시군구 비중, 지금 지정된 시군구와 지정일."""
    if not zones or not zones.get("events"):
        return {"as_of": "", "share": None, "text": "규제지역 자료를 불러오지 못했습니다.", "items": [], "rules": []}
    last, legend, names = zones["events"][-1], zones.get("state_legend", {}), zones["names"]
    items = []
    for index, code in enumerate(zones["codes"]):
        name = names.get(code, "")
        if name.split(" ")[0] != region:
            continue
        reg, ltp = last["reg"][index], last["ltp"][index]
        if reg == "0" and ltp == "0":
            continue
        state = " · ".join(part for part in (legend.get("reg", {}).get(reg, {}).get("label") if reg != "0" else None,
                                             legend.get("ltp", {}).get(ltp, {}).get("label") if ltp != "0" else None) if part)
        designated = [item["date"] for item in zones.get("history", {}).get(code, []) if item["action"] == "지정"]
        items.append({"name": name.split(" ", 1)[1] if " " in name else name, "code": code, "state": state, "since": max(designated) if designated else None})
    series = zones.get("shares", {}).get("series", {}).get(region) or []
    share = series[-1] if series else None
    if share is None:
        text = "이 지역의 규제지역 비중 자료가 없습니다."
    elif share <= 0:
        text = "규제지역(조정대상지역·투기과열지구·투기지역)이 없습니다."
    elif share >= 0.999:
        text = "시군구 전체가 규제지역(조정대상지역·투기과열지구·투기지역)입니다."
    else:
        text = f"시군구의 {round(share * 100)}%가 규제지역(조정대상지역·투기과열지구·투기지역)입니다."
    return {"as_of": zones.get("as_of", ""), "share": share, "text": text, "items": items, "rules": []}


def _applies(policy: dict, region: str, share: float | None) -> str:
    """대책이 이 지역에 해당하는지. 대책의 이름·요약·핵심 내용에 적힌 범위 낱말로만 판단한다."""
    text = " ".join([policy.get("name", ""), policy.get("summary", "")] + list(policy.get("highlights") or []))
    capital, zoned = "수도권" in text, bool(policy.get("zone")) or "규제지역" in text
    if capital and region in CAPITAL:
        return "수도권을 대상으로 한 조치에 해당합니다."
    if zoned and share:
        return "이 지역의 규제지역에 해당합니다."
    if capital and zoned:
        return "수도권·규제지역을 대상으로 한 조치로, 이 지역은 직접 대상이 아닙니다."
    if capital:
        return "수도권을 대상으로 한 조치로, 이 지역은 직접 대상이 아닙니다."
    if zoned:
        return "규제지역을 대상으로 한 조치로, 이 지역에는 규제지역이 없습니다."
    return "지역을 가리지 않는 조치입니다."


def _policy_section(region: str, zone: dict) -> dict:
    ledger = _content("policy-ledger") or {}
    stance = ledger.get("stance") or {}
    policies = sorted(ledger.get("policies") or [], key=lambda item: item.get("date", ""), reverse=True)
    rows = [{"id": item["id"], "short": item.get("short", ""), "name": item.get("name", ""), "date": item.get("date", ""), "direction": item.get("direction", ""),
             "kind": item.get("kind", ""), "status": item.get("status", ""), "summary": item.get("summary", ""), "checkpoint": item.get("checkpoint", ""),
             "reading": item.get("reading", ""), "applies": _applies(item, region, zone["share"]),
             "url": (item.get("sources") or [{}])[0].get("url")} for item in policies]
    # 규제지역이 있으면, 규제지역을 다룬 시행 중인 대책의 핵심 내용을 함께 싣는다.
    if zone["share"]:
        zone["rules"] = [f"{item['short']}: {line}" for item in policies if item.get("zone") and item.get("status") == "시행" for line in (item.get("highlights") or [])][:6]
    recent = []
    try:
        from app.services.policy_briefs import merge_briefs
        briefs = merge_briefs(get_content("policies"))
    except Exception:
        briefs = read_seed("policies") or {}
    for item in sorted(briefs.get("policies") or [], key=lambda entry: entry.get("published_at", ""), reverse=True)[:5]:
        recent.append({"title": item.get("title", ""), "date": item.get("published_at", ""), "agency": item.get("agency", ""), "url": item.get("source_url", "")})
    return {"zone": zone, "stance": {"now": stance.get("now"), "label": stance.get("label", ""), "note": stance.get("summary", ""), "as_of": ledger.get("as_of", "")},
            "policies": rows, "recent": recent}


# ── 사실 목록과 주의할 점 ─────────────────────────────────────────────────

def _signed_pair(shown: str) -> list:
    """'+10.0%' → ['10.0', 1]. 문장 검사가 숫자의 부호를 대조할 때 쓴다."""
    number = shown.lstrip("+-").rstrip("%p명호건세대")
    return [number, 1 if shown.startswith("+") else -1 if shown.startswith("-") else 0]


def _facts(region: str, cells: dict, zone: dict) -> list[dict]:
    facts = []

    def add(text, signed=()):
        facts.append({"id": f"F{len(facts) + 1}", "text": text, "signed": [list(pair) for pair in signed], "compare": None})

    for key in ("rent_yoy", "jeonse_yoy", "sale_yoy"):
        cell = cells.get(key)
        if not cell or cell["change"] is None:
            continue
        shown = show_change(BY_KEY[key], cell["change"])
        rank = f"이고, {cell['of']}개 시도 가운데 {cell['rank']}위입니다" if cell.get("rank") else "입니다"
        add(f"{region} {ROW_NAMES[key]}의 1년 전 대비 변화율은 {_ym(cell['period'])} 기준 {shown}{rank}.", [_signed_pair(shown)])
    for key in ("jeonse_ratio", "conversion", "rent_supply", "sale_supply"):
        cell = cells.get(key)
        if cell and cell["base"] is not None:
            add(f"{region} {market_scan._topic(ROW_NAMES[key])} {_ym(cell['period'])} 기준 {show_base(BY_KEY[key], cell['base'])}입니다.")
    cell = cells.get("unsold")
    if cell and cell["base"] is not None and cell["change"] is not None:
        shown = show_change(BY_KEY["unsold"], cell["change"])
        add(f"{region} 미분양 주택은 {_ym(cell['period'])} 기준 {show_base(BY_KEY['unsold'], cell['base'])}이고, 1년 전 대비 변화율은 {shown}입니다.", [_signed_pair(shown)])
    for key, name in (("permits", "아파트 인허가 호수(12개월 합)"), ("completions", "아파트 준공 호수(12개월 합)"), ("sale_tx", "매매 실거래 건수(3개월 평균)")):
        cell = cells.get(key)
        if cell and cell["change"] is not None:
            shown = show_change(BY_KEY[key], cell["change"])
            add(f"{region} {name}의 1년 전 대비 변화율은 {_ym(cell['period'])} 기준 {shown}입니다.", [_signed_pair(shown)])
    cell = cells.get("net_migration")
    if cell and cell["base"] is not None:
        shown = show_base(BY_KEY["net_migration"], cell["base"])
        signed = [_signed_pair(shown)] if cell["base"] < 0 else []
        add(f"{region}의 순이동자 수(12개월 합)는 {_ym(cell['period'])} 기준 {shown}입니다.", signed)
    if zone["share"] is not None and zone["as_of"]:
        add(f"{market_scan._topic(region)} {_ymd(zone['as_of'])} 기준 {zone['text']}")
    return facts


def _cautions(region: str, cells: dict, zone: dict, policies: list[dict], prediction: dict | None, facts: list[dict]) -> list[dict]:
    items = []
    flagged = sorted((cell for cell in cells.values() if is_signal(cell)), key=lambda cell: -abs(cell["z"]))
    for cell in flagged[:4]:
        strong = abs(cell["z"]) >= market_scan.STRONG
        items.append({"level": "주의" if strong else "확인", "title": f"{cell['spec'].label}: 평소 범위 밖", "text": market_scan._sentence(cell),
                      "facts": [], "to": "/signals"})
    if prediction and prediction.get("published") and prediction.get("alert") in ("up", "down"):
        word = "급등 경계" if prediction["alert"] == "up" else "급락 경계"
        items.append({"level": "주의", "title": f"월세 예측 경보: {word}",
                      "text": f"예측 모델은 3개월 뒤 월세통합가격지수를 {prediction['point']:.1f}(80% 범위 {prediction['lo']:.1f}~{prediction['hi']:.1f})로 계산했습니다. "
                              "모델 결과이며 확정된 전망이 아닙니다.", "facts": [], "to": f"/forecast?region={region}"})
    elif prediction and not prediction.get("published"):
        items.append({"level": "확인", "title": "월세 예측을 공개하지 않는 지역", "text": prediction.get("reason") or "검증을 통과하지 못했습니다.", "facts": [], "to": "/forecast"})
    if zone["share"]:
        names = ", ".join(item["name"] for item in zone["items"][:8]) + (" 등" if len(zone["items"]) > 8 else "")
        items.append({"level": "확인", "title": "규제지역이 있는 지역",
                      "text": f"{zone['text']} 지정된 곳: {names}. 규제지역에서는 대출 한도, 전입 의무, 거래 허가 조건이 다르므로 대상지의 지정 여부를 원문으로 확인해야 합니다.",
                      "facts": [fact["id"] for fact in facts if "규제지역" in fact["text"]], "to": "/policy/zones"})
    for policy in policies[:2]:
        if policy["checkpoint"]:
            items.append({"level": "확인", "title": f"{policy['short']} ({policy['status']})", "text": f"{policy['checkpoint']} {policy['applies']}",
                          "facts": [], "to": f"/policy?id={policy['id']}"})
    items.append({"level": "확인", "title": "자료의 범위",
                  "text": "모든 숫자는 시도 단위의 평균입니다. 같은 시도 안에서도 시군구와 단지에 따라 크게 다를 수 있고, 지표마다 기준 월이 다릅니다. "
                          "대상지 수준의 검토에는 실거래와 현장 자료가 따로 필요합니다.", "facts": [], "to": "/dashboard"})
    return items


# ── 요약 문장 ─────────────────────────────────────────────────────────────

SYSTEM = (
    "너는 한국 주택시장 통계를 문장으로 옮기는 편집자다. 기관 투자자가 읽을 지역 검토 보고서의 요약을 쓴다. 다음 규칙을 지킨다.\n"
    "1. [사실]에 있는 숫자만 쓴다. 숫자를 바꾸거나 반올림하거나 새로 계산하지 않는다.\n"
    "2. 변화율은 사실에 적힌 부호(+, -)를 그대로 붙여 쓴다. 예: +2.1%, -0.4%.\n"
    "3. 원인, 전망, 매수·매도 권유, 투자 매력에 대한 평가를 쓰지 않는다. 지나간 숫자와 지금의 상태만 서술한다.\n"
    "4. 문장마다 근거로 쓴 사실 번호를 facts 에 적는다. 그 문장의 숫자는 모두 그 사실들에 있어야 한다.\n"
    "5. '~습니다' 체의 평이한 문장 3~4개를 쓴다. 한 문장은 150자 이내다.\n"
    "6. 기준 시점(예: 2026년 9월 기준)이 같은 사실끼리 한 문장에 묶고 그 시점은 문장에서 한 번만 적는다. 기준 시점이 다른 사실을 같은 문장에 넣을 때는 그 숫자 바로 앞에 그 사실의 시점을 따로 적는다. sentences 의 항목 하나에는 문장 하나만 쓴다.\n"
    "반드시 JSON으로만 답한다."
)


def _prompt(region: str, facts: list[dict]) -> list[dict]:
    lines = "\n".join(f"[{item['id']}] {item['text']}" for item in facts)
    user = (f"[지역] {region}\n\n[사실]\n{lines}\n\n[쓸 내용]\n"
            "문장 1: 매매·전세·월세 가격지수의 1년 변화와 시도 순위\n"
            "문장 2: 수급, 전세가율, 전월세전환율 가운데 눈에 띄는 것\n"
            "문장 3: 공급(인허가·준공·미분양)과 인구 이동\n"
            "문장 4: 규제지역 상태 (사실에 있을 때만)")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def rule_sentences(facts: list[dict]) -> list[dict]:
    """LLM 없이 사실을 그대로 옮긴 요약. 언제나 검사를 통과한다."""
    picked = [fact for fact in facts if any(word in fact["text"] for word in ("월세통합가격지수", "매매가격지수", "미분양", "규제지역"))][:4]
    if len(picked) < 2:
        picked = facts[:2]
    return [{"text": fact["text"], "facts": [fact["id"]]} for fact in picked]


def _summary(region: str, facts: list[dict], use_llm: bool) -> dict:
    rule = rule_sentences(facts)
    base = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if not use_llm:
        return {**base, "sentences": rule, "source": "rule", "verified": True, "attempts": 0, "model": None, "problems": [], "usage": None,
                "note": "숫자를 먼저 보여 드립니다. AI 요약은 준비되는 대로 바뀝니다."}
    digest = hashlib.sha1("\n".join(fact["text"] for fact in facts).encode()).hexdigest()[:12]
    written = region_brief.stored_or_written("report", region, digest, lambda: region_brief.write_verified(
        facts, _prompt(region, facts), rule, label=f"region report ({region})", max_tokens=900))
    return {**base, **written}


# ── 보고서 ────────────────────────────────────────────────────────────────

def report(region: str, *, use_llm: bool = True) -> dict:
    if region not in SIDO:
        raise ValueError("17개 시도 이름이 아닙니다.")
    result = market_scan.load_scan()
    cells = result["cells"].get(region) or {}
    if "rent_yoy" not in cells and "sale_yoy" not in cells:
        raise market_scan.UpstreamError("이 지역의 가격지수 자료가 없습니다.")
    key = f"{region}:{result['digest']}:{int(use_llm)}:{llm.configured()}"
    hit = _reports.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    zone = zone_status(region, _content("zones"))
    policy = _policy_section(region, zone)
    try:
        prediction = next((item for item in forecast.get_forecast()["regions"] if item["region"] == region), None)
    except Exception:
        logger.warning("보고서에 예측을 싣지 못했습니다: %s", region)
        prediction = None
    facts = _facts(region, cells, zone)
    summary = _summary(region, facts, use_llm)
    out = {
        "region": region, "period": cells.get("rent_yoy", cells.get("sale_yoy"))["period"], "summary": summary, "groups": _groups(cells), "policy": policy,
        "cautions": _cautions(region, cells, zone, policy["policies"], prediction, facts), "forecast": prediction,
        "facts": [{"id": fact["id"], "text": fact["text"]} for fact in facts], "sources": result["sources"],
        "notes": ["순위는 1년 변화(가격지수·거래량·인허가·준공·세대수) 또는 현재 수준(그 밖의 지표)이 큰 순서입니다. 크다고 좋다는 뜻은 아닙니다.",
                  "‘평소 범위 밖’은 그 지역·그 지표의 2016년 이후 값들과 견준 것입니다.",
                  "이 보고서는 공공 통계와 공식 발표를 정리한 참고 자료이며, 투자 권유나 가격 전망이 아닙니다."],
        "data_fetched_at": result["data_fetched_at"], "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # 규칙 문장으로 대신한 요약은 5분만 기억한다(모델이 돌아오면 다시 쓰게).
    _reports[key] = (time.time() + (REPORT_TTL if summary["source"] == "llm" or not use_llm else 5 * 60), out)
    return out
