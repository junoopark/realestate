"""지역 브리핑: 숫자 계산, AI 문장 검사, 다시 요청과 규칙 문장 대체. 네트워크와 실제 LLM 은 쓰지 않는다."""

import pytest
from fastapi.testclient import TestClient

from app.services import cache, llm, region_brief as rb
from app.services.regions import SIDO

MONTHS = 30  # 2024-07 ~ 2026-12
PERIODS = [f"{2024 + (6 + m) // 12}-{(6 + m) % 12 + 1:02d}" for m in range(MONTHS)]


def line(end, step):
    """마지막 값이 end 이고 매달 step 씩 움직인 30개월 계열."""
    return [round(end - step * (MONTHS - 1 - t), 6) for t in range(MONTHS)]


def metric(var, seoul, others=lambda k: line(100.0, 0.0), **patch):
    series = {name: others(k) for k, name in enumerate(SIDO)}
    series["서울"] = seoul
    series.update(patch)
    return {"var": var, "label": var, "scope": "sido", "periods": PERIODS, "series": series, "source": "R-ONE X",
            "source_name": "한국부동산원", "source_url": "https://example.org", "fetched_at": "2026-11-29T00:00:00+00:00"}


def metrics():
    return {
        "V001": metric("V001", line(104.0, 1.0), lambda k: line(100.0, 0.01 * k)),      # 서울이 가장 많이 오름
        "V026": metric("V026", line(100.0, -0.2)),                                       # 전세 하락
        "V002": metric("V002", line(100.0, 0.0)),                                        # 매매 보합
        "V005": metric("V005", line(105.2, 0.3)),
        "V032": metric("V032", line(98.0, -0.1)),
        "V003": metric("V003", line(54.3, 0.1)),
        "V004": metric("V004", line(5.25, 0.01)),
        "V038": metric("V038", line(1234.0, 19.5), lambda k: line(500.0 + k, 0.0),
                       광주=line(900.0, 0.0)[:-3] + [None, None, None]),                  # 광주는 3개월 늦게 공표
    }


class S:  # 검사 대상 문장
    def __init__(self, text, *facts):
        self.text, self.facts = text, list(facts)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    # backend/.env 에 실제 키가 있어도 테스트가 모델·네트워크를 부르지 않게 막는다.
    monkeypatch.setattr(llm, "configured", lambda: False)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("LLM must not be called here"))
    monkeypatch.setattr(rb, "fetch_metrics", lambda: pytest.fail("network must not be used"))
    monkeypatch.setattr(rb, "load_metrics", metrics)
    rb._briefs.clear()
    cache.clear("ai:")


def fake_llm(monkeypatch, *replies):
    """replies 를 차례로 돌려주는 가짜 모델. 예외 객체는 raise 한다."""
    calls, queue = [], list(replies)
    def ask_json(messages, schema, **kwargs):
        calls.append(messages)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return schema.model_validate({"sentences": reply}), {"model": "fake-model", "seconds": 1.5, "prompt_tokens": 100,
                                                             "completion_tokens": 40, "raw": "{}"}
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "ask_json", ask_json)
    return calls


GOOD = [{"text": "서울의 월세통합가격지수는 2026년 12월 기준 104.0이고, 최근 3개월 변화율은 +3.0%입니다.", "facts": ["F1", "F2"]},
        {"text": "아파트 전세가격지수는 최근 3개월 동안 -0.6% 움직였습니다.", "facts": ["F4"]},
        {"text": "아파트 월세수급동향 지수는 105.2로 1년 전 101.6보다 높습니다.", "facts": ["F6"]}]
BAD = [{"text": "서울의 월세통합가격지수는 104.0이고 최근 3개월 동안 3.5% 올랐습니다.", "facts": ["F1", "F2"]},
       {"text": "아파트 전세가격지수는 최근 3개월 동안 -0.6% 움직였습니다.", "facts": ["F4"]}]


def test_facts_are_computed_from_the_series():
    facts = rb.region_facts("서울", 3, metrics())
    head = facts["headline"]
    assert facts["period"] == "2026-12" and head["now"] == "104.0"
    assert head["change"] == "+3.0%" and head["word"] == "큰 폭 상승" and head["direction"] == 1   # 104 / 101 - 1
    assert (head["rank"], head["of"]) == (1, 17) and head["monthly"] == "+0.99%"
    rows = {row["key"]: row for row in facts["rows"]}
    assert rows["rent"]["change"] == "+13.0%" and rows["rent"]["rank"] == 1                       # 104 / 92 - 1
    assert rows["jeonse"]["change"] == "-2.3%" and rows["sale"]["change"] == "0.0%"
    assert rows["rent_supply"]["now"] == "105.2" and rows["rent_supply"]["change"] == "+3.6"
    assert rows["conversion"]["now"] == "5.25%" and rows["conversion"]["change"] == "+0.12%p"
    assert rows["unsold"]["now"] == "1,234호" and rows["unsold"]["change"] == "+23.4%"
    assert rows["unsold"]["of"] == 16                                                             # 광주는 그 달 값이 없다
    texts = {item["id"]: item["text"] for item in facts["facts"]}
    assert set(texts) == {f"F{n}" for n in range(1, 11)}
    assert "+3.0%" in texts["F2"] and "17개 시도 가운데 1위" in texts["F2"]
    assert "-0.6%" in texts["F4"] and "0.0%" in texts["F5"]
    assert texts["F6"] == "아파트 월세수급동향 지수는 2026년 12월 기준 105.2이고, 1년 전 값은 101.6입니다."
    assert texts["F8"].startswith("아파트 전세가율은 ")
    assert texts["F10"] == "미분양 주택은 2026년 12월 기준 1,234호이고, 1년 전 값은 1,000호입니다."
    # 늦게 공표되는 지역은 그 지역의 최신 월로 계산하고 기준 월을 따로 적는다.
    late = {row["key"]: row for row in rb.region_facts("광주", 3, metrics())["rows"]}
    assert late["unsold"]["period"] == "2026-09" and late["unsold"]["of"] == 17
    assert rb.region_facts("서울", 3, metrics())["digest"] == facts["digest"] != rb.region_facts("서울", 6, metrics())["digest"]


def test_every_window_is_read_on_the_same_monthly_scale():
    """기간이 1~24개월로 달라도 낱말은 월평균 변화율로 정한다. 화면에 적는 월평균(소수 둘째 자리)과 낱말이 어긋나지 않는다."""
    from app.services.trend import trend_word
    assert rb.WINDOWS == (1, 3, 6, 12, 24)
    cases = [(0.8, "큰 폭 상승"), (0.79, "상승"), (0.3, "상승"), (0.29, "완만한 상승"), (0.08, "완만한 상승"), (0.07, "보합"), (0.0, "보합"),
             (-0.07, "보합"), (-0.08, "완만한 하락"), (-0.29, "완만한 하락"), (-0.3, "하락"), (-0.79, "하락"), (-0.8, "큰 폭 하락")]
    for monthly, word in cases:
        assert trend_word(monthly, 1) == word, monthly
        assert trend_word(monthly * 24, 24) == word, monthly      # 같은 월평균이면 기간이 길어도 같은 낱말
    assert trend_word(0.9, 3) == "상승" and trend_word(0.9, 12) == "보합"
    # 서울은 매달 1.0 씩 올랐다: 1개월 104/103, 24개월 104/80
    one, long = rb.region_facts("서울", 1, metrics())["headline"], rb.region_facts("서울", 24, metrics())["headline"]
    assert one["change"] == "+1.0%" and one["monthly"] == "+0.97%" and one["word"] == "큰 폭 상승"
    assert long["change"] == "+30.0%" and long["monthly"] == "+1.25%" and long["word"] == "큰 폭 상승"
    flat = rb.region_facts("부산", 24, metrics())["headline"]       # 부산은 매달 0.01 씩: 24개월에 +0.2%
    assert flat["change"] == "+0.2%" and flat["word"] == "보합"
    for months in rb.WINDOWS:
        facts = rb.region_facts("서울", months, metrics())
        assert facts["window_months"] == months and f"최근 {months}개월 변화율" in facts["facts"][1]["text"]
        assert rb.check([S(item["text"], *item["facts"]) for item in rb.rule_sentences(facts)], facts["facts"]) == []
    with pytest.raises(ValueError, match="1·3·6·12·24개월"):
        rb.region_facts("서울", 5, metrics())


def test_missing_base_indicator_is_reported_not_invented():
    data = metrics()
    data["V001"]["series"]["제주"] = [None] * MONTHS
    with pytest.raises(rb.NoData):
        rb.region_facts("제주", 3, data)
    with pytest.raises(ValueError):
        rb.region_facts("수도권", 3, data)


@pytest.mark.parametrize("region,months", [("서울", 3), ("서울", 12), ("부산", 6), ("광주", 3)])
def test_rule_sentences_always_pass_the_check(region, months):
    facts = rb.region_facts(region, months, metrics())
    sentences = [rb.BriefSentence(**item) for item in rb.rule_sentences(facts)]
    assert rb.check(sentences, facts["facts"]) == []


@pytest.mark.parametrize("text,cited,expected", [
    ("최근 3개월 변화율은 +3.0%이고 17개 시도 가운데 1위입니다.", ["F2"], None),
    ("전세가격지수는 0.6% 하락했습니다.", ["F4"], None),                                # 부호 대신 하락 표현
    ("매매가격지수 변화율은 0.0%입니다.", ["F5"], None),
    ("월세수급동향 지수는 1년 전 101.6보다 높은 105.2입니다.", ["F6"], None),
    ("최근 3개월 변화율은 +3.5%입니다.", ["F2"], "없는 숫자"),                          # 지어낸 숫자
    ("최근 3개월 변화율은 +3.0%이고 지수는 104.0입니다.", ["F2"], "없는 숫자"),          # 근거로 적지 않은 사실의 숫자
    ("전세가격지수 변화율은 +0.6%입니다.", ["F4"], "부호"),
    ("전세가격지수는 0.6% 상승했습니다.", ["F4"], "부호와 맞지"),
    ("전세가격지수 변화율은 0.6%입니다.", ["F4"], "음수"),                              # 읽으면 +0.6% 로 보인다
    ("월세통합가격지수는 +3.0% 하락했습니다.", ["F2"], "부호와 맞지"),
    ("월세수급동향 지수는 105.2로 1년 전 101.6보다 낮습니다.", ["F6"], "반대"),
    ("미분양 주택은 1년 전 1,000호에서 1,234호로 줄었습니다.", ["F10"], "반대"),
    ("변화율은 +3.0%로, 앞으로도 오를 전망입니다.", ["F2"], "전망"),
    ("변화율은 +3.0%입니다. 지금 매수를 권합니다.", ["F2"], "매수"),
    ("변화율은 +3.0%이고 매매수급동향도 함께 봅니다.", ["F2"], None),                    # 지표 이름 속의 '매수'는 권유가 아니다
    ("변화율은 +3.0%입니다.", ["F99"], "번호"),
    ("변화율은 +3.0%입니다.", [], "번호"),
])
def test_check_catches_wrong_numbers_signs_comparisons_and_advice(text, cited, expected):
    facts = rb.region_facts("서울", 3, metrics())["facts"]
    problems = rb.check([S(text, *cited), S("서울의 월세통합가격지수는 2026년 12월 기준 104.0입니다.", "F1")], facts)
    if expected is None:
        assert problems == []
    else:
        assert len(problems) == 1 and expected in problems[0]


@pytest.mark.parametrize("text,expected", [
    # 광주의 미분양은 2026년 9월, 전세가율은 2026년 12월 기준이다. 한 시점으로 묶으면 전세가율이 9월 값으로 읽힌다.
    ("미분양 주택은 2026년 9월 기준 900호이고 아파트 전세가율은 100.0%입니다.", "F8의 기준 시점(2026년 12월)"),
    ("2026년 12월 기준 아파트 전세가율은 100.0%이고 미분양 주택은 900호입니다.", "F10의 기준 시점(2026년 9월)"),
    ("미분양 주택은 2026년 9월 기준 900호이고 아파트 전세가율은 2026년 12월 기준 100.0%입니다.", None),
    ("아파트 전세가율은 2026년 12월 기준 100.0%이고, 9월 미분양 주택은 900호입니다.", None),    # 연도는 한 번만 적어도 된다
    ("미분양 주택은 900호이고 아파트 전세가율은 100.0%입니다.", None),                          # 시점을 적지 않으면 묶은 것이 아니다
])
def test_check_catches_one_date_covering_facts_from_different_months(text, expected):
    facts = rb.region_facts("광주", 3, metrics())["facts"]
    problems = rb.check([S(text, "F10", "F8"), S("광주의 월세통합가격지수는 2026년 12월 기준 100.0입니다.", "F1")], facts)
    if expected is None:
        assert problems == []
    else:
        assert len(problems) == 1 and expected in problems[0]


def test_numbers_ignore_commas_and_leading_zeros_but_keep_decimals():
    assert rb._numbers("2026-09-21, 1,088호, 0.6%, 100.00") == {"2026", "9", "21", "1088", "0.6", "100.00"}


def test_periods_ignore_spans_and_bare_years():
    assert rb._periods("2017년 이후 가장 높은 수준이고 최근 3개월 동안, 1년 전 값은") == set()
    assert rb._periods("2026년 7월 5일 기준, 2026년 10월 기준") == {(2026, 7), (2026, 10)}


def test_check_limits_sentence_count():
    facts = rb.region_facts("서울", 3, metrics())["facts"]
    one = S("서울의 월세통합가격지수는 2026년 12월 기준 104.0입니다.", "F1")
    assert "2~4개" in rb.check([one], facts)[0]
    assert "2~4개" in rb.check([one] * 5, facts)[0]


def test_verified_llm_sentences_are_returned_and_reused(monkeypatch):
    calls = fake_llm(monkeypatch, GOOD)
    result = rb.region_brief("서울", 3)
    assert result["source"] == "llm" and result["verified"] and result["attempts"] == 1 and result["model"] == "fake-model"
    assert [s["text"] for s in result["sentences"]] == [s["text"] for s in GOOD]
    assert result["usage"] == {"seconds": 1.5, "prompt_tokens": 100, "completion_tokens": 40}
    # 모델에는 사실 목록만 보낸다.
    assert "[F2] 월세통합가격지수의 최근 3개월 변화율은 +3.0%" in calls[0][1]["content"]
    assert rb.region_brief("서울", 3) is result and len(calls) == 1           # 같은 자료에는 다시 부르지 않는다
    again = fake_llm(monkeypatch, BAD, BAD)
    rb.region_brief("서울", 6)
    assert len(again) == 2                                                    # 기간이 다르면 다른 사실 → 새로 부른다


def test_rejected_draft_is_sent_back_once_with_the_problems(monkeypatch):
    calls = fake_llm(monkeypatch, BAD, GOOD)
    result = rb.region_brief("서울", 3)
    assert result["source"] == "llm" and result["attempts"] == 2 and result["usage"]["prompt_tokens"] == 200
    retry = calls[1][-1]["content"]
    assert "3.5" in retry and "다시 써라" in retry


def test_two_rejections_fall_back_to_rule_sentences(monkeypatch):
    calls = fake_llm(monkeypatch, BAD, BAD)
    result = rb.region_brief("서울", 3)
    assert result["source"] == "rule" and result["verified"] and result["attempts"] == 2 and len(calls) == 2
    assert result["model"] is None and "3.5" in result["problems"][0] and "규칙" in result["note"]
    assert "3.5" not in " ".join(s["text"] for s in result["sentences"])
    facts = rb.region_facts("서울", 3)["facts"]
    assert rb.check([rb.BriefSentence(**s) for s in result["sentences"]], facts) == []
    # 규칙 문장은 5분만 기억한다: 그 안에는 모델을 다시 부르지 않는다.
    assert rb.region_brief("서울", 3) is result and len(calls) == 2


def test_model_failure_is_not_retried_but_format_failure_is(monkeypatch):
    calls = fake_llm(monkeypatch, llm.LLMError("모델 호출 실패 (APITimeoutError)"))
    result = rb.region_brief("서울", 3)
    assert result["source"] == "rule" and result["attempts"] == 1 and len(calls) == 1
    assert "APITimeoutError" in result["problems"][0] and "부를 수 없어" in result["note"]
    rb._briefs.clear()
    calls = fake_llm(monkeypatch, llm.LLMError("스키마에 맞지 않습니다.", retry=True), GOOD)
    assert rb.region_brief("서울", 3)["source"] == "llm" and len(calls) == 2


def test_without_a_key_the_service_still_answers():
    result = rb.region_brief("서울", 3)   # isolated(): configured() == False, ask_json 을 부르면 실패
    assert result["source"] == "rule" and result["attempts"] == 0 and "설정" in result["note"]


def test_endpoints(local_database, monkeypatch):
    from app.main import app
    fake_llm(monkeypatch, GOOD)
    with TestClient(app) as client:
        facts = client.get("/api/ai/region/facts", params={"region": "서울", "months": 3})
        assert facts.status_code == 200
        body = facts.json()
        assert body["headline"]["change"] == "+3.0%" and len(body["rows"]) == 8 and body["sources"][0]["var"] == "V001"
        assert set(body["facts"][0]) == {"id", "text"} and "digest" not in body      # 검사용 속성은 내보내지 않는다
        brief = client.get("/ai/region/brief", params={"region": "서울"})
        assert brief.status_code == 200 and brief.json()["source"] == "llm" and brief.json()["sentences"][0]["facts"] == ["F1", "F2"]
        assert client.get("/ai/region/facts", params={"region": "수도권"}).status_code == 404
        assert client.get("/ai/region/facts", params={"region": "서울", "months": 5}).status_code == 422
        assert client.get("/ai/region/facts", params={"region": "서울", "months": 24}).json()["headline"]["change"] == "+30.0%"
        def down():
            raise rb.UpstreamError("지표 API 에서 자료를 받지 못했습니다.")
        monkeypatch.setattr(rb, "load_metrics", down)
        failed = client.get("/ai/region/facts", params={"region": "부산"})
        assert failed.status_code == 503 and "khmi" not in failed.text.lower()
        spec = client.get("/api/openapi.json").json()
        assert "/ai/region/facts" in spec["paths"] and "/ai/region/brief" in spec["paths"]
