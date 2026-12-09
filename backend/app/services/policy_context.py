"""지역에 닿는 정책 맥락 — 규제지역 상태와, 주요 대책이 그 지역에 해당하는지. 지역 검토 보고서와 지역 브리핑이 함께 쓴다.

판단은 팀이 공식 발표를 읽고 정리한 자료(정책 원장 policy-ledger, 규제지역 이력 zones)에 적힌 것만으로 한다.
대책이 옳은지, 가격에 어떤 영향을 줬는지는 다루지 않는다.
"""

from app.services.content_store import get_content, read_seed
from app.services.regions import SIDO

CAPITAL = ("서울", "경기", "인천")
RULE_KINDS = ("tight", "ease")     # 대출·세제·청약·규제지역의 규칙을 바꾼 대책 (공급 계획과 구분한다)


def content(key: str) -> dict | None:
    """검토한 자료. DB 에 닿지 않으면 저장소에 함께 올린 파일을 읽는다."""
    try:
        return get_content(key)
    except Exception:
        return read_seed(key)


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


def zone_regions(policy: dict, zones: dict | None) -> list[str]:
    """규제지역을 바꾼 대책이 어느 시도의 시군구를 지정·해제했는지. 규제지역 이력에서 발표일이 같은 변경을 찾는다. 알 수 없으면 빈 목록."""
    if not zones or not policy.get("zone") or not policy.get("date"):
        return []
    dates = {event.get("date") for event in zones.get("events") or [] if event.get("announced") == policy["date"]}
    names = zones.get("names") or {}
    touched = {names.get(code, "").split(" ")[0] for code, items in (zones.get("history") or {}).items() if any(item.get("date") in dates for item in items)}
    return [name for name in SIDO if name in touched]


def applies_to(policy: dict, region: str, share: float | None, zones: dict | None = None) -> tuple[bool, str]:
    """대책이 이 지역에 해당하는지와 그 설명. 대책의 이름·요약·핵심 내용에 적힌 범위 낱말과, 규제지역 이력에 남은 지정·해제 지역으로만 판단한다.

    zones 를 주면 규제지역을 바꾼 대책은 실제로 바뀐 시도를 본다. 낱말만 보면 '동탄·기흥·구리 지정'이 규제지역이 있는 다른 시도에도
    해당하는 것처럼 읽히기 때문이다.
    """
    text = " ".join([policy.get("name", ""), policy.get("summary", "")] + list(policy.get("highlights") or []))
    capital, zoned = "수도권" in text, bool(policy.get("zone")) or "규제지역" in text
    changed = zone_regions(policy, zones)
    if region in changed:
        return True, "이 지역의 규제지역을 바꾼 조치입니다."
    if capital and region in CAPITAL:
        return True, "수도권을 대상으로 한 조치에 해당합니다."
    if changed:
        return False, f"{'·'.join(changed)}의 규제지역을 바꾼 조치로, 이 지역은 직접 대상이 아닙니다."
    if zoned and share:
        return True, "이 지역의 규제지역에 해당합니다."
    if capital and zoned:
        return False, "수도권·규제지역을 대상으로 한 조치로, 이 지역은 직접 대상이 아닙니다."
    if capital:
        return False, "수도권을 대상으로 한 조치로, 이 지역은 직접 대상이 아닙니다."
    if zoned:
        return False, "규제지역을 대상으로 한 조치로, 이 지역에는 규제지역이 없습니다."
    return True, "지역을 가리지 않는 조치입니다."


def applies(policy: dict, region: str, share: float | None, zones: dict | None = None) -> str:
    return applies_to(policy, region, share, zones)[1]


def national_policy(ledger: dict | None) -> dict:
    """전국의 정책 맥락: 규제지역 상태는 없고(지역마다 다르다), 가장 최근의 주요 대책과 대출·규제 조치만.
    '이 지역에 해당하는'이라는 말을 붙이지 않게 direct 는 False 로 둔다."""
    rows = [{"id": item["id"], "short": item.get("short") or item["name"], "name": item["name"], "date": item["date"], "kind": item.get("kind", ""),
             "status": item.get("status", ""), "summary": item.get("summary", ""), "direct": False, "applies": ""}
            for item in sorted((ledger or {}).get("policies") or [], key=lambda entry: entry.get("date", ""), reverse=True)
            if item.get("id") and item.get("date") and item.get("name")]
    latest = rows[0] if rows else None
    rule = next((row for row in rows if row["kind"] in RULE_KINDS and row is not latest), None)
    return {"zone": None, "latest": latest, "rule": rule}


def region_policy(region: str, zones: dict | None, ledger: dict | None) -> dict:
    """한 지역의 정책 맥락: 규제지역 상태, 가장 최근의 주요 대책, 가장 최근의 대출·규제 조치.

    latest: 이 지역에 해당하는 대책 가운데 가장 최근 것. rule: 규칙을 바꾼 대책(강화·완화) 가운데 이 지역에 해당하는 가장 최근 것.
    해당하는 것이 없으면 비운다 — '이 지역은 직접 대상이 아니다'라는 말은 그 지역을 보는 사람에게 쓸모가 적고 문장만 늘린다.
    latest 와 같아도 비운다.
    """
    zone = zone_status(region, zones)
    rows = []
    for item in sorted((ledger or {}).get("policies") or [], key=lambda entry: entry.get("date", ""), reverse=True):
        if not item.get("id") or not item.get("date") or not item.get("name"):
            continue
        direct, text = applies_to(item, region, zone["share"], zones)
        rows.append({"id": item["id"], "short": item.get("short") or item["name"], "name": item["name"], "date": item["date"], "kind": item.get("kind", ""),
                     "status": item.get("status", ""), "summary": item.get("summary", ""), "direct": direct, "applies": text})
    latest = next((row for row in rows if row["direct"]), None)
    rules = [row for row in rows if row["kind"] in RULE_KINDS]
    rule = next((row for row in rules if row["direct"]), None)
    if rule and latest and rule["id"] == latest["id"]:
        rule = None
    return {"zone": zone if zone["share"] is not None and zone["as_of"] else None, "latest": latest, "rule": rule}
