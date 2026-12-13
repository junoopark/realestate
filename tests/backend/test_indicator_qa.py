"""챗봇의 지표 질문(indicator_qa): 질문 속 지표·지역·기간을 읽고, 값과 변화는 코드가 계산한다 (2026-12-12)."""

import pytest

from app.services import ask, indicator_qa
from app.services.regions import SIDO


@pytest.mark.parametrize("question, expected", [
    ("기준금리 지금 몇 %야?", ["V043"]),
    ("주택담보대출 금리 추이 알려줘", ["V056"]),
    ("주담대 금리랑 전세자금대출 금리 비교", ["V056", "V057"]),
    ("서울 순이동 인구 얼마야?", ["V012"]),
    ("서울 인구 얼마나 돼?", ["V009"]),
    ("서울 월세 거래량은 얼마야?", ["V006.2"]),
    ("경기 미분양 얼마나 돼?", ["V038"]),
    ("서울 전세가율 얼마야?", ["V003"]),
    ("전국 아파트 매매가격 최근 3개월 변화는?", ["V002"]),
    ("부산 아파트 매매가격 1년 동안 얼마나 올랐어?", ["V002"]),
    ("가계대출 얼마나 늘었어?", ["V069.1", "V069.2"]),
    ("8·13 대책 내용이 뭐야?", []),
    ("전세 계약할 때 확인할 것은?", []),
])
def test_questions_are_routed_to_indicators(question, expected):
    assert indicator_qa.specs_for(question) == expected


@pytest.mark.parametrize("question, months", [
    ("최근 6개월 변화", 6), ("1년 동안 얼마나", 12), ("2년간", 24), ("작년보다", 12), ("2026년 10월 서울 전세가율", None), ("지금 얼마야", None),
])
def test_period_words(question, months):
    assert indicator_qa.months_of(question) == months


def metric(var="V043", label="한국은행 기준금리", unit="연%", freq="M", series=None, periods=None):
    periods = periods or [f"2025-{m:02d}" for m in range(1, 13)] + [f"2026-{m:02d}" for m in range(1, 12)]
    return {"var": var, "label": label, "unit": unit, "freq": freq, "scope": "nation", "periods": periods,
            "series": series or {"전국": [3.0] * 12 + [2.75] * 8 + [2.5] * 3}, "source": "ECOS",
            "source_name": "한국은행 ECOS", "source_url": "https://ecos.bok.or.kr"}


def test_nation_rate_facts_are_computed_with_period_and_change():
    lines = indicator_qa.facts_for("V043", metric(), "전국", None)
    assert lines[0] == "한국은행 기준금리: 2026년 11월 기준 2.50%"
    assert "2026년 8월(3개월 전) 2.75% → 차이 -0.25%p" in lines[1]
    assert "2025년 11월(1년 전) 3.00% → 차이 -0.50%p" in lines[2]


def test_sido_counts_without_region_are_summed_and_regions_ranked():
    periods = ["2026-09", "2026-10"]
    series = {name: [100.0 + i, 110.0 + i] for i, name in enumerate(SIDO)}
    trades = {**metric("V007", "아파트 매매 실거래 신고건수(해제 제외)", "건", series=series, periods=periods), "scope": "sido"}
    total = indicator_qa.facts_for("V007", trades, "전국", None)
    assert total[0] == f"17개 시도 합계 아파트 매매 실거래 신고건수(해제 제외): 2026년 10월 기준 {sum(110 + i for i in range(17)):,}건"
    seoul = indicator_qa.facts_for("V007", trades, "서울", 1)
    assert seoul[0] == "서울 아파트 매매 실거래 신고건수(해제 제외): 2026년 10월 기준 110건"
    assert "2026년 9월(1개월 전) 100건 → 차이 +10건, 변화율 +10.0%" in seoul[1] and "17개 시도 가운데 17위" in seoul[-1]


def test_net_migration_is_ranked_not_summed_and_has_no_rate_on_negatives():
    """순이동은 시도끼리 주고받아 합이 0 근처 → 합계 대신 순위. 음수끼리의 변화율은 뜻이 없어 차이만 보인다."""
    series = {name: [0.0, 0.0] for name in SIDO} | {"서울": [-6108.0, -5560.0], "경기": [5106.0, 3560.0]}
    moves = {**metric("V012", "인구이동 순이동자수", "명", series=series, periods=["2026-07", "2026-10"]), "scope": "sido", "freq": "M"}
    nation = indicator_qa.facts_for("V012", moves, "전국", None)
    assert "17개 시도 가운데" in nation[0] and nation[1].startswith("  가장 높은 곳: 경기 3,560명")
    moves["periods"] = ["2026-09", "2026-10"]
    seoul = indicator_qa.facts_for("V012", moves, "서울", 1)
    assert seoul[1] == "  2026년 9월(1개월 전) -6,108명 → 차이 +548명"


def test_price_index_levels_are_not_ranked():
    series = {name: [100.0, 100.0 + i / 10] for i, name in enumerate(SIDO)}
    index = {**metric("V002", "아파트 매매가격지수", "", series=series, periods=["2026-09", "2026-10"]), "scope": "sido"}
    assert not any("위" in line for line in indicator_qa.facts_for("V002", index, "부산", 1))


def test_rates_without_region_show_highest_and_lowest_sido():
    series = {name: [50.0 + i] for i, name in enumerate(SIDO)}
    rate = metric("V003", "아파트 전세가율", "%", series=series, periods=["2026-10"])
    rate["scope"] = "sido"
    lines = indicator_qa.facts_for("V003", rate, "전국", None)
    assert "전국 값은 수집하지 않음" in lines[0] and lines[1].startswith("  가장 높은 곳: 제주 66.00%")


def test_index_base_is_kept_out_of_the_value():
    cpi = metric("V048", "소비자물가지수 총지수", "2020=100", series={"전국": [110.0] * 22 + [116.4]})
    assert indicator_qa.facts_for("V048", cpi, "전국", None)[0] == "소비자물가지수 총지수 (2020=100): 2026년 11월 기준 116.4"


def test_lookup_builds_sources_and_says_when_only_nation_values_exist(monkeypatch):
    monkeypatch.setattr(indicator_qa, "load", lambda ids: {"V056": metric("V056", "예금은행 대출금리 주택담보(신규)")})
    sources = indicator_qa.lookup("서울 주담대 금리 얼마야?", "서울")
    assert len(sources) == 1 and sources[0]["kind"] == "indicator" and sources[0]["link"] == "/dashboard"
    assert "전국 값만 수집" in sources[0]["text"] and "2.50%" in sources[0]["text"]


def test_lookup_uses_the_national_price_series(monkeypatch):
    asked = []
    monkeypatch.setattr(indicator_qa, "load", lambda ids: asked.append(ids) or {})
    assert indicator_qa.lookup("전국 아파트 매매가격 최근 3개월 변화는?", None) == []
    assert asked == [["V002.N"]]


def test_numbers_from_computed_facts_pass_the_answer_check():
    lines = indicator_qa.facts_for("V043", metric(), "전국", 12)
    source = [{"n": 1, "title": "한국은행 기준금리", "excerpt": "\n".join(lines)}]
    ok = ask.check_answer([type("S", (), {"text": "기준금리는 2026년 11월 기준 2.50%로, 1년 전 3.00%보다 0.50%p 낮습니다.", "sources": [1]})()], source)
    assert ok == []


def test_load_picks_panel_series_like_the_live_bundle(monkeypatch):
    """실제 /indicators/bundle 은 화면 패널 계열을 준다: 변수 ID는 V069·V006처럼 앞부분만, 이름은 패널 이름, 구 단위 계열도 섞여 온다."""
    months = ["2026-08", "2026-09"]
    live = [
        {**metric("V069", "예금취급기관 가계대출(전체)", "십억원", series={"전국": [1350000.0, 1358536.3]}, periods=months), "column": "V069_가계대출(전체)"},
        {**metric("V069", "예금취급기관 가계대출(주택관련)", "십억원", series={"전국": [930000.0, 938048.6]}, periods=months), "column": "V069_가계대출(주택관련)"},
        {**metric("V006", "국토부실거래 아파트전월세 월세(보증부포함)", "건", series={"강남구": [1, 2]}, periods=months), "scope": "gu", "column": "V006_월세(보증부포함)"},
        {**metric("V006", "국토부실거래 아파트전월세 월세(보증부포함)", "건", series={"서울": [7000.0, 7596.0]}, periods=months), "scope": "sido", "column": "V006_월세(보증부포함)"},
        {**metric("V006", "국토부실거래 아파트전월세 전세", "건", series={"서울": [5000.0, 5100.0]}, periods=months), "scope": "sido", "column": "V006_전세"},
    ]
    monkeypatch.setattr(indicator_qa, "_fetch", lambda ids: live)
    monkeypatch.setattr(indicator_qa.cache, "get_or_set", lambda key, ttl, build: build())
    got = indicator_qa.load(["V069.1", "V069.2", "V006.2"])
    assert got["V069.1"]["series"]["전국"][-1] == pytest.approx(1358.5363) and got["V069.1"]["unit"] == "조원"
    assert got["V069.2"]["series"]["전국"][-1] == pytest.approx(938.0486)
    assert got["V006.2"]["scope"] == "sido" and got["V006.2"]["series"]["서울"][-1] == 7596.0
    assert got["V006.2"]["label"] == "아파트 전월세 실거래 신고건수(월세, 보증부 포함)"
    assert indicator_qa.facts_for("V069.1", got["V069.1"], "전국", None)[0] == "예금취급기관 가계대출(전체): 2026년 9월 기준 1,358.5조원"
