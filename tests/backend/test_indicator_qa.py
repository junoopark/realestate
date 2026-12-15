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


# ── 특정 시점·순위 질문 (2026-12-13) ─────────────────────────────────────────

from datetime import datetime, timezone

TODAY = datetime(2026, 12, 13, tzinfo=timezone.utc)


@pytest.mark.parametrize("question, expected", [
    ("2026년 3월 서울 미분양은?", ["2026-03"]),
    ("26년 3월 서울 미분양", ["2026-03"]),
    ("2026.3 기준금리", ["2026-03"]),
    ("작년 12월 기준금리는?", ["2025-12"]),
    ("올해 3월 인구", ["2026-03"]),
    ("3월 부산 인구", ["?-03"]),
    ("2025년 4분기 GRDP", ["2025Q4"]),
    ("2025년 상반기 착공", ["2025H1"]),
    ("2025년 서울 미분양", ["2025"]),
    ("기준금리 2025년 1월과 2026년 11월 비교", ["2025-01", "2026-11"]),
    ("작년보다 얼마나 올랐어?", []),                 # '작년'만 있으면 기간(12개월)으로 본다
    ("8·13 대책 이후 서울 매매가격", []),            # 대책 이름은 시점이 아니다
    ("10.15 대책 대출 한도", []),
    ("8월 13일 발표 이후 매매가격", []),            # 날짜(일)까지 있으면 대책 발표일로 보고 건너뛴다
    ("최근 6개월 변화", []),
])
def test_asked_periods(question, expected):
    assert indicator_qa.asked_periods(question, TODAY) == expected


def monthly(values, start=(2025, 1), name="전국", **extra):
    year, month = start
    periods = []
    for _ in values:
        periods.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return {"var": "V043", "label": "한국은행 기준금리", "unit": "연%", "freq": "M", "scope": "nation", "periods": periods,
            "series": {name: values}, "source_name": "한국은행 ECOS", "source_url": None, **extra}


def test_value_at_an_asked_month_with_its_change_to_now():
    rate = monthly([3.0, 2.75, 2.75] + [2.5] * 15 + [2.75, 3.0, 3.0, 3.0, 3.25])   # 2025-01 … 2026-11
    lines = indicator_qa.facts_for("V043", rate, "전국", None, ["2025-12"])
    assert lines[0] == "한국은행 기준금리: 2025년 12월 기준 2.50%"
    assert lines[-1] == "  최신 2026년 11월 3.25% → 2025년 12월보다 차이 +0.75%p"


def test_two_asked_months_are_compared():
    rate = monthly([3.0, 2.75, 2.75] + [2.5] * 15 + [2.75, 3.0, 3.0, 3.0, 3.25])
    lines = indicator_qa.facts_for("V043", rate, "전국", None, ["2025-01", "2026-11"])
    assert "  2025년 1월 → 2026년 11월: 차이 +0.25%p" in lines


def test_month_without_year_is_the_latest_such_month_and_missing_months_are_explained():
    rate = monthly([2.5] * 23)   # 2025-01 … 2026-11
    assert indicator_qa.facts_for("V043", rate, "전국", None, ["?-12"])[0] == "한국은행 기준금리: 2025년 12월 기준 2.50%"
    assert indicator_qa.facts_for("V043", rate, "전국", None, ["?-03"])[0] == "한국은행 기준금리: 2026년 3월 기준 2.50%"
    future = indicator_qa.facts_for("V043", rate, "전국", None, ["2027-03"])
    assert future[0] == "한국은행 기준금리: 2027년 3월 값은 아직 발표되지 않았습니다(최신 2026년 11월)."
    assert "최신값은 2026년 11월 기준 2.50%" in future[1]
    past = indicator_qa.facts_for("V043", rate, "전국", None, ["2019-03"])
    assert "수집 범위(2025년 1월부터) 밖" in past[0]


def test_a_year_on_monthly_data_uses_its_last_month_and_a_month_on_quarterly_data_uses_its_quarter():
    rate = monthly([2.5] * 23)
    assert indicator_qa.facts_for("V043", rate, "전국", None, ["2025"])[0] == "한국은행 기준금리: 2025년 12월 기준 2.50%"
    quarterly = {**rate, "freq": "Q", "periods": ["2025Q1", "2025Q2", "2025Q3", "2025Q4"], "series": {"전국": [1.0, 2.0, 3.0, 4.0]}}
    assert indicator_qa.facts_for("V043", quarterly, "전국", None, ["2025-05"])[0] == "한국은행 기준금리: 2025년 2분기 기준 2.00%"


def test_older_months_widen_the_requested_range():
    assert indicator_qa.start_year([], TODAY) == 2020
    assert indicator_qa.start_year(["2018-03"], TODAY) == 2017
    assert indicator_qa.start_year(["2010"], TODAY) == 2016            # 자료는 2016년부터


def sido(var, label, unit, rows, periods=("2026-09", "2026-10")):
    return {"var": var, "label": label, "unit": unit, "freq": "M", "scope": "sido", "periods": list(periods),
            "series": rows, "source_name": "KOSIS", "source_url": None}


def test_ranking_questions_list_all_seventeen_regions():
    rows = {name: [1000.0 + i, 2000.0 + i] for i, name in enumerate(SIDO)}
    people = sido("V009", "주민등록인구", "명", rows)
    lines = indicator_qa.facts_for("V009", people, "전국", None, rank_all=True)
    assert lines[0] == "주민등록인구: 2026년 10월 기준 17개 시도 순위(높은 순)"
    assert lines[1].startswith(f"  1위 {SIDO[-1]} 2,016명, 2위 {SIDO[-2]} 2,015명") and lines[1].endswith(f"17위 {SIDO[0]} 2,000명")
    assert any(line.startswith("17개 시도 합계") for line in lines)


def test_price_indexes_are_ranked_by_change_not_level():
    rows = {name: [100.0] * 12 + [100.0 + i] for i, name in enumerate(SIDO)}
    index = sido("V002", "아파트 매매가격지수", "", rows, periods=[f"2025-{m:02d}" for m in range(10, 13)] + [f"2026-{m:02d}" for m in range(1, 11)])
    lines = indicator_qa.facts_for("V002", index, "전국", None, rank_all=True)
    assert lines[0].startswith("아파트 매매가격지수의 1년 전(2025년 10월) 대비 변화율: 2026년 10월 기준")
    assert lines[1].startswith(f"  1위 {SIDO[-1]} +16.0%")


@pytest.mark.parametrize("question, ranked", [
    ("광역시도별 인구 순위", True), ("미분양 많은 곳은?", True), ("어디가 전세가율이 제일 높아?", True),
    ("인구 얼마야?", False), ("서울 인구 순위", False),
])
def test_lookup_ranks_only_when_no_region_is_named(monkeypatch, question, ranked):
    rows = {name: [1000.0 + i, 2000.0 + i] for i, name in enumerate(SIDO)}
    data = {"V009": sido("V009", "주민등록인구", "명", rows), "V038": sido("V038", "미분양주택", "호", rows),
            "V003": sido("V003", "아파트 전세가율", "%", rows)}
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: {i: data[i] for i in ids if i in data})
    region = "서울" if question.startswith("서울") else None
    text = indicator_qa.lookup(question, region)[0]["text"]
    assert ("17개 시도 순위(높은 순)" in text) is ranked


def test_ranking_questions_keep_regional_price_series(monkeypatch):
    asked = []
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: asked.append(ids) or {})
    indicator_qa.lookup("시도별 아파트 매매가격 상승률 순위", None)
    indicator_qa.lookup("아파트 매매가격 얼마나 올랐어?", None)
    assert asked == [["V002"], ["V002.N"]]



# ── 변화 순위·비교·시군구·지난달·이어지는 질문 (2026-12-13) ───────────────────

YEAR = [f"2025-{m:02d}" for m in range(10, 13)] + [f"2026-{m:02d}" for m in range(1, 11)]   # 2025-10 … 2026-10 (13달)

@pytest.mark.parametrize("question, expected", [
    ("전셋값 많이 오른 곳", ["V026"]), ("월셋값", ["V001"]), ("대출 금리 추이", ["V056", "V057"]), ("모기지 금리", ["V056", "V057"]),
    ("가계부채 얼마나 늘었어?", ["V069.1", "V069.2"]), ("매수심리 어때?", ["V031"]), ("주택 공급량 순위", ["V021", "V022", "V023"]),
    ("공공임대 공급 많은 지역", ["V076.4"]), ("민간임대 공급", ["V076.5"]), ("20대 인구 많은 곳", ["V011.1"]), ("30대 인구", ["V011.2"]),
    ("1인당 GRDP 순위", ["V015.2"]), ("수출 추이", ["V070"]),
])
def test_more_ways_of_naming_indicators(question, expected):
    assert indicator_qa.specs_for(question) == expected


@pytest.mark.parametrize("question, months", [("서울 인구 지난달 대비", 1), ("전월 대비 기준금리", 1), ("전월세 거래량", None), ("전 분기 대비 GRDP", 3)])
def test_one_month_and_quarter_windows(question, months):
    assert indicator_qa.months_of(question) == months


def test_change_questions_rank_by_change_and_falling_questions_rank_the_biggest_drop_first():
    rows = {name: [100.0 + i] * 12 + [100.0 + 2 * i] for i, name in enumerate(SIDO)}      # 뒤쪽 시도일수록 많이 늘었다
    counts = {**sido("V038", "미분양주택", "호", rows), "periods": YEAR}
    up = indicator_qa.facts_for("V038", counts, "전국", None, rank_all=True, by_change=True)
    assert "1년 전(2025년 10월) 대비 변화율" in up[0] and "(많이 늘어난 순)" in up[0] and up[1].startswith(f"  1위 {SIDO[-1]} +")
    down = indicator_qa.facts_for("V038", counts, "전국", None, rank_all=True, by_change=True, falling=True)
    assert "(많이 줄어든 순)" in down[0] and down[1].startswith(f"  1위 {SIDO[0]} 0.0%")
    rates = {**sido("V003", "아파트 전세가율", "%", {name: [50.0] * 12 + [50.5] for name in SIDO}), "periods": YEAR}
    assert "+0.50%p" in indicator_qa.facts_for("V003", rates, "전국", None, rank_all=True, by_change=True)[1]


def test_lookup_reads_change_and_falling_words(monkeypatch):
    rows = {name: [100.0 + i] * 12 + [100.0 + 2 * i] for i, name in enumerate(SIDO)}
    data = {"V009": {**sido("V009", "주민등록인구", "명", rows), "periods": YEAR}}
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: {i: data[i] for i in ids if i in data})
    assert "(많이 줄어든 순)" in indicator_qa.lookup("인구 감소 지역", None)[0]["text"]
    assert "(많이 늘어난 순)" in indicator_qa.lookup("인구 증가율 높은 곳", None)[0]["text"]
    assert "(높은 순)" in indicator_qa.lookup("인구 많은 곳", None)[0]["text"]


def test_two_regions_are_compared(monkeypatch):
    rows = {name: [100.0, 200.0 + i] for i, name in enumerate(SIDO)}
    data = {"V038": {**sido("V038", "미분양주택", "호", rows), "periods": ["2025-10", "2026-10"]}}
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: data)
    text = indicator_qa.lookup("서울과 부산 미분양 비교", "서울", [("서울", "서울"), ("부산", "부산")])[0]["text"]
    seoul, busan = 200 + SIDO.index("서울"), 200 + SIDO.index("부산")
    assert f"서울 미분양주택: 2026년 10월 기준 {seoul}호" in text and f"부산 미분양주택: 2026년 10월 기준 {busan}호" in text
    assert f"부산 − 서울 = +{busan - seoul}호" in text


def test_districts_are_answered_with_their_province_and_say_so(monkeypatch):
    rows = {name: [100.0, 200.0] for name in SIDO}
    data = {"V038": {**sido("V038", "미분양주택", "호", rows), "periods": ["2025-10", "2026-10"]}}
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: data)
    text = indicator_qa.lookup("강남구 미분양", "서울", [("서울", "강남구")])[0]["text"]
    first, second = text.split("\n")[:2]
    assert first == "강남구의 미분양주택현황 값은 따로 수집하지 않습니다(시도 단위로만 수집). 아래는 강남구가 속한 서울 전체 값입니다."
    assert second.startswith("서울 미분양주택")


def test_follow_up_takes_missing_indicator_place_and_time_from_the_previous_question(monkeypatch):
    rows = {name: [float(i)] * 13 for i, name in enumerate(SIDO)}
    data = {"V038": {**sido("V038", "미분양주택", "호", rows), "periods": [f"2025-{m:02d}" for m in range(10, 13)] + [f"2026-{m:02d}" for m in range(1, 11)]}}
    monkeypatch.setattr(indicator_qa, "load", lambda ids, first_year=None: data)
    text = indicator_qa.lookup("그럼 부산은?", "부산", [("부산", "부산")], previous="2026년 3월 서울 미분양은?",
                               previous_places=[("서울", "서울")])[0]["text"]
    assert text.startswith("부산 미분양주택: 2026년 3월 기준")
    other = indicator_qa.lookup("작년 12월은?", None, [], previous="서울 미분양은?", previous_places=[("서울", "서울")])[0]["text"]
    assert other.startswith("서울 미분양주택: 2025년 12월 기준")
    ranked = indicator_qa.lookup("순위는?", None, [], previous="미분양 얼마야?", previous_places=[])[0]["text"]
    assert "17개 시도 순위" in ranked


def test_district_particle():
    assert indicator_qa._ga("강남구") == "가" and indicator_qa._ga("동탄") == "이"


@pytest.mark.parametrize("question, expected", [
    ("1주택자 양도소득세 비과세 요건 알려줘", []),            # '양도소득세'의 '소득'은 소득 지표가 아니다
    ("서울 가계소득은?", ["V074"]),
    ("서울 주택 수요는 어때?", ["V012", "V010", "V031"]),     # 수요 = 순이동·세대수·매수심리
    ("부산 수요 동향", ["V012", "V010", "V031"]),
    ("투기 수요 억제 대책이 뭐야?", []),                      # 정책 문장 속 '수요'는 지표가 아니다
    ("금리 전망은 어때?", ["V043"]),                           # 종류 없는 '금리'는 기준금리
    ("주담대 금리 추이", ["V056"]),
    ("CD금리 얼마야?", ["V044"]),
    ("요즘 금리 어때?", ["V043"]),
    ("공공재개발 이차보전 금리 지원 내용은?", []),   # 정책 문장 속 '금리'는 지표 질문이 아니다
])
def test_tax_concept_and_bare_rate_words_2026_12_15(question, expected):
    assert indicator_qa.specs_for(question) == expected


@pytest.mark.parametrize("question, expected", [
    ("투기적 주택 수요 억제 대책 알려줘", []),               # '주택 수요' 뒤에 상태를 묻는 말이 없으면 지표가 아니다
    ("서울 주택 수요는 어때?", ["V012", "V010", "V031"]),
    ("미국 금리 전망은?", []),                              # 해외 금리는 국내 기준금리가 아니다
    ("연준 기준금리 얼마야?", []),
    ("기준금리 얼마야?", ["V043"]),
])
def test_demand_and_foreign_words_2026_12_15_evening(question, expected):
    assert indicator_qa.specs_for(question) == expected
