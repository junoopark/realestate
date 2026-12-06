"""정책 맥락: 대책이 어느 지역에 해당하는지를 정책 원장과 규제지역 이력으로 판단한다. 저장소에 함께 올린 검토 자료를 그대로 쓴다."""

import pytest

from app.services import policy_context as pc
from app.services.content_store import read_seed
from app.services.regions import SIDO

ZONES, LEDGER = read_seed("zones"), read_seed("policy-ledger")
BY_ID = {item["id"]: item for item in LEDGER["policies"]}


def test_zone_changes_are_read_from_the_history_by_announcement_date():
    assert pc.zone_regions(BY_ID["p0630"], ZONES) == ["경기"]              # 동탄·기흥·구리
    assert pc.zone_regions(BY_ID["p1015"], ZONES) == ["서울", "경기"]      # 서울 전역·경기 12곳
    assert pc.zone_regions(BY_ID["p0921"], ZONES) == []                    # 규제지역을 바꾼 대책이 아니다
    assert pc.zone_regions(BY_ID["p0630"], None) == []                     # 이력을 못 읽으면 지어내지 않는다


@pytest.mark.parametrize("policy,region,direct,expected", [
    ("p0630", "경기", True, "이 지역의 규제지역을 바꾼 조치입니다."),
    ("p0630", "서울", False, "경기의 규제지역을 바꾼 조치로, 이 지역은 직접 대상이 아닙니다."),   # 서울에도 규제지역이 있지만 이 조치가 바꾼 곳은 경기다
    ("p0630", "부산", False, "경기의 규제지역을 바꾼 조치로, 이 지역은 직접 대상이 아닙니다."),
    ("p1015", "서울", True, "이 지역의 규제지역을 바꾼 조치입니다."),
    ("p1015", "인천", True, "수도권을 대상으로 한 조치에 해당합니다."),                           # 수도권 대출 한도
    ("p1015", "대구", False, "서울·경기의 규제지역을 바꾼 조치로, 이 지역은 직접 대상이 아닙니다."),
    ("p0627", "부산", False, "수도권·규제지역을 대상으로 한 조치로, 이 지역은 직접 대상이 아닙니다."),
    ("p0921", "제주", True, "지역을 가리지 않는 조치입니다."),
])
def test_applies_to_says_whether_the_region_is_a_direct_target(policy, region, direct, expected):
    share = pc.zone_status(region, ZONES)["share"]
    assert pc.applies_to(BY_ID[policy], region, share, ZONES) == (direct, expected)


def test_region_policy_picks_the_latest_policy_and_the_latest_rule_change():
    seoul, busan, gyeonggi = (pc.region_policy(name, ZONES, LEDGER) for name in ("서울", "부산", "경기"))
    newest = max(LEDGER["policies"], key=lambda item: item["date"])
    assert seoul["zone"]["share"] == 1.0 and busan["zone"]["share"] == 0
    assert seoul["latest"]["id"] == newest["id"] and seoul["latest"]["direct"]
    # 서울: 더 최근의 6·30 지정은 경기만 바꿨으므로, 서울에 해당하는 가장 최근 조치는 10·15 대책이다.
    assert seoul["rule"]["id"] == "p1015" and seoul["rule"]["direct"]
    assert gyeonggi["rule"]["id"] == "p0630" and gyeonggi["rule"]["direct"]
    # 부산: 이 지역에 해당하는 대출·규제 조치가 없으면 비운다 (직접 대상이 아닌 조치는 싣지 않는다).
    assert busan["rule"] is None
    for name in SIDO:
        context = pc.region_policy(name, ZONES, LEDGER)
        assert context["latest"] and (context["rule"] is None or context["rule"]["id"] != context["latest"]["id"])
    # 자료를 읽지 못하면 비운다.
    assert pc.region_policy("서울", None, None) == {"zone": None, "latest": None, "rule": None}


def test_every_region_gets_policy_facts_that_pass_the_sentence_check():
    """실제 원장의 문구로 만든 정책 사실이 문장 검사(금지 표현·길이)를 그대로 통과하는지."""
    from app.services import region_brief as rb
    for name in SIDO:
        context = {**pc.region_policy(name, ZONES, LEDGER), "as_of": LEDGER["as_of"]}
        facts, shown = rb.policy_facts(name, context)
        # 수도권 세 곳에만 그 지역에 해당하는 대출·규제 조치(P3)가 있다. 나머지는 규제지역 상태와 가장 최근 대책만 싣는다.
        wanted = ["P1", "P2", "P3"] if name in pc.CAPITAL else ["P1", "P2"]
        assert [fact["id"] for fact in facts] == wanted and len(shown) == len(wanted) - 1, name
        for fact in facts:
            assert len(fact["text"]) <= 190 and not rb.BANNED.search(fact["text"]), (name, fact["text"])
        # 요약까지 들어간다 (길이 때문에 빠지지 않는다).
        by_id = {fact["id"]: fact for fact in facts}
        assert all(context[key]["summary"] in by_id[fact_id]["text"] for key, fact_id in (("latest", "P2"), ("rule", "P3")) if fact_id in by_id)
        # 규칙 문장(모델을 부르지 못할 때)의 정책 문장도 길이 검사 안에 든다.
        line = " ".join((by_id[fact_id]["parts"] or [by_id[fact_id]["text"]])[0] for fact_id in ("P1", "P2"))
        assert len(line) <= rb.POLICY_CHARS, (name, len(line))
