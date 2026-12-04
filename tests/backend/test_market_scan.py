"""시장 훑어보기(지역 비교 표 · 시장 특이점): 변환, 드문 정도, 순위, 문장. 네트워크와 LLM 은 쓰지 않는다."""

import math

import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from app.services import cache, llm, market_scan as ms, region_brief as rb, scan_brief
from app.services.regions import SIDO

MONTHS = 130  # 2016-01 ~ 2026-10
PERIODS = [f"{2016 + m // 12}-{m % 12 + 1:02d}" for m in range(MONTHS)]


def wave(base, amp, k, step=0.0):
    """지역마다 조금씩 다른 잔물결. 흩어진 정도가 0 이 되지 않게 한다."""
    return [round(base + step * t + amp * math.sin(0.35 * t + k), 4) for t in range(MONTHS)]


def growth(rates):
    """월 변화율(%) 목록 → 지수. 첫 값은 100."""
    values, level = [], 100.0
    for rate in rates:
        level *= 1 + rate / 100
        values.append(round(level, 4))
    return values


def metric(var, label, series, scope="sido", **extra):
    return {"var": var, "label": label, "scope": scope, "periods": PERIODS, "series": series, "source": "TEST", "source_name": "시험 자료",
            "source_url": "https://example.org", "fetched_at": "2026-12-01T00:00:00+00:00", **extra}


def sido(make):
    return {name: make(k) for k, name in enumerate(SIDO)}


def panel():
    steady = lambda k: growth([0.15 + 0.03 * math.sin(0.5 * t + k) for t in range(MONTHS)])
    rent = sido(steady)
    rent["서울"] = growth([0.15 + 0.03 * math.sin(0.5 * t) for t in range(MONTHS - 12)] + [0.8] * 12)   # 마지막 1년에 급등
    unsold = sido(lambda k: wave(800 + 40 * k, 60, k))
    unsold["광주"] = unsold["광주"][:-3] + [None, None, None]                                           # 3개월 늦게 공표
    unsold["경기"] = unsold["경기"][:-3] + [2500.0, 2600.0, 2700.0]                                     # 최근 석 달에 크게 늘었다
    sale_tx = sido(lambda k: wave(1000 + 10 * k, 80, k))
    sale_tx["서울"] = sale_tx["서울"][:-2] + [1.0, 1.0]                                                 # 잠정 구간의 값: 계산에 쓰이면 안 된다
    return {"metrics": [
        metric("V001", "월세통합가격지수(구지수연결)", rent),
        metric("V026", "아파트 전세가격지수", sido(steady)),
        metric("V002", "아파트 매매가격지수", sido(lambda k: growth([0.1 + 0.02 * math.cos(0.4 * t + k) for t in range(MONTHS)]))),
        metric("V003", "아파트 전세가율", sido(lambda k: wave(60 + k, 1.5, k))),
        metric("V004", "아파트 전월세전환율", sido(lambda k: wave(5 + 0.05 * k, 0.1, k))),
        metric("V005", "아파트 월세수급동향", sido(lambda k: wave(100, 3, k))),
        metric("V032", "아파트 전세수급동향", sido(lambda k: wave(100, 3, k + 1))),
        metric("V031", "아파트 매매수급동향", sido(lambda k: wave(95, 3, k + 2))),
        metric("V007", "국토부실거래 아파트매매(해제제외)", sale_tx, provisional_from="2026-09"),
        metric("V006", "국토부실거래 아파트전월세 월세(보증부포함)", sido(lambda k: [400.0] * MONTHS), provisional_from="2026-09"),
        metric("V006", "국토부실거래 아파트전월세 전세", sido(lambda k: [600.0] * MONTHS), provisional_from="2026-09"),
        metric("V006", "국토부실거래 아파트전월세 전체", sido(lambda k: [1000.0] * MONTHS), provisional_from="2026-09"),
        metric("V038", "미분양주택", unsold),
        metric("V021", "주택건설 아파트인허가", sido(lambda k: wave(500, 50, k))),
        metric("V023", "주택건설 아파트준공", sido(lambda k: wave(500, 50, k + 3))),
        metric("V012", "인구이동 순이동자수", sido(lambda k: wave(-100 + 20 * k, 30, k))),
        metric("V010", "주민등록세대수", sido(lambda k: growth([0.05 + 0.01 * math.sin(0.3 * t + k) for t in range(MONTHS)]))),
        metric("V037", "주택시장 소비심리지수", sido(lambda k: wave(100, 5, k))),
        metric("V043", "한국은행 기준금리", {"전국": wave(2.5, 0.5, 0)}, scope="nation"),
        metric("V056", "예금은행대출금리 주택담보(신규)", {"전국": wave(4.0, 0.4, 1)}, scope="nation"),
        metric("V057", "예금은행대출금리 전세자금(신규)", {"전국": wave(3.8, 0.4, 2)}, scope="nation"),
        metric("V069", "예금취급기관 가계대출(전체)", {"전국": growth([0.5] * MONTHS)}, scope="nation"),
        metric("V069", "예금취급기관 가계대출(주택관련)", {"전국": growth([0.4] * MONTHS)}, scope="nation"),
        metric("V048", "소비자물가지수 총지수", {"전국": growth([0.2] * MONTHS)}, scope="nation"),
    ]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("LLM must not be called here"))
    monkeypatch.setattr(ms, "fetch_panel", lambda: pytest.fail("network must not be used"))
    monkeypatch.setattr(ms, "load_panel", panel)
    cache.clear("ai:")
    scan_brief._briefs.clear()


@pytest.fixture
def result():
    return ms.scan(panel())


def test_values_are_computed_from_the_series(result):
    seoul = result["cells"]["서울"]
    rent = panel()["metrics"][0]["series"]["서울"]
    assert seoul["rent_yoy"]["period"] == "2026-10" and seoul["rent_yoy"]["value"] == pytest.approx((rent[-1] / rent[-13] - 1) * 100)
    assert seoul["rent_yoy"]["display"] == "+10.0%" and seoul["rent_yoy"]["base"] == pytest.approx(rent[-1])
    assert seoul["jeonse_ratio"]["display"].endswith("%") and seoul["conversion"]["display"].count(".") == 1 and len(seoul["conversion"]["display"].split(".")[1]) == 3  # '5.xx%'
    assert seoul["wolse_share"]["value"] == pytest.approx(40.0) and seoul["wolse_share"]["display"] == "40.0%"      # 400 ÷ 1,000
    assert seoul["rent_tx"]["value"] == pytest.approx(0.0) and seoul["rent_tx"]["display"] == "0.0%"
    migration = panel()["metrics"][15]["series"]["서울"]
    assert seoul["net_migration"]["base"] == pytest.approx(sum(migration[-12:])) and seoul["net_migration"]["display"].endswith("명")
    assert result["period"] == "2026-10" and len(result["digest"]) == 12
    assert {source["var"] for source in result["sources"]} >= {"V001", "V006", "V043"}


def test_provisional_months_are_left_out(result):
    cell = result["cells"]["서울"]["sale_tx"]
    assert cell["period"] == "2026-08"                       # 2026-09 부터는 잠정값
    assert cell["base"] > 500                                # 잠정 구간의 1.0 이 평균에 들어가지 않았다
    assert result["cells"]["서울"]["wolse_share"]["period"] == "2026-08"


def test_late_regions_use_their_own_month_and_are_not_ranked_alone(result):
    late, on_time = result["cells"]["광주"]["unsold"], result["cells"]["서울"]["unsold"]
    assert late["period"] == "2026-07" and late["rank"] is None and late["of"] is None
    assert on_time["period"] == "2026-10" and on_time["of"] == 16 and 1 <= on_time["rank"] <= 16


def test_a_jump_is_flagged_and_a_quiet_series_is_not(result):
    seoul, busan = result["cells"]["서울"]["rent_yoy"], result["cells"]["부산"]["rent_yoy"]
    assert ms.is_signal(seoul) and seoul["z"] > ms.STRONG and seoul["percentile"] == 100
    assert seoul["record"] == "2017년 이후 가장 높은 수준" and seoul["rank"] == 1
    assert not ms.is_signal(busan) and busan["record"] is None and abs(busan["z"]) < ms.THRESHOLD


@pytest.mark.parametrize("z,percentile,expected", [
    (9.0, 71, False),      # 흩어진 정도가 아주 작아 배수만 큰 경우 (세종 미분양 43호)
    (9.0, 99, True), (2.1, 95, True), (2.1, 94, False), (1.9, 100, False),
    (-3.0, 3, True), (-3.0, 40, False), (None, 100, False), (3.0, None, False),
])
def test_signal_needs_both_distance_and_rarity(z, percentile, expected):
    assert ms.is_signal({"z": z, "percentile": percentile}) is expected


def test_spread_floor_tames_unusually_calm_regions():
    history = np.array([1.0 + 0.001 * (t % 3) for t in range(60)])
    assert ms.robust_z(history, 1.5) > 100                   # 하한이 없으면 작은 움직임이 터무니없이 커진다
    assert ms.robust_z(history, 1.5, floor=0.25) == pytest.approx(2.0, abs=0.05)
    assert ms.robust_z(np.array([1.0] * 10), 2.0) is None    # 지난 값이 3년치보다 적다
    assert ms.robust_z(np.array([1.0] * 60), 2.0) is None    # 전혀 움직이지 않은 계열


def test_record_wording():
    periods = [f"{2017 + m // 12}-{m % 12 + 1:02d}" for m in range(60)]
    rising = np.array([float(t) for t in range(60)])
    assert ms._record(rising, 59, periods, True, 100) == "2017년 이후 가장 높은 수준"
    assert ms._record(-rising, 59, periods, False, 0) == "2017년 이후 가장 낮은 수준"
    hump = np.array([10.0 if t == 20 else 0.1 * t for t in range(60)])
    assert ms._record(hump, 59, periods, True, 98) == "3년 3개월 만에 가장 높은 수준"         # 20번째 달 뒤로 39개월
    recent = np.array([10.0 if t == 55 else 0.1 * t for t in range(60)])
    assert ms._record(recent, 59, periods, True, 97) == "2017년 이후 지난 값의 97%보다 높은 수준"


@pytest.mark.parametrize("shown,expected", [("120.3", "120.3으로"), ("7.20%", "7.20%로"), ("13,750명", "13,750명으로"), ("43호", "43호로"),
                                            ("101.1", "101.1로"), ("96", "96으로"), ("-0.18%p", "-0.18%p로"), ("166,038세대", "166,038세대로")])
def test_particle_follows_the_last_sound(shown, expected):
    assert ms._ro(shown) == expected


def test_regions_table(result):
    table = ms.regions_table(result)
    assert [row["region"] for row in table["rows"]] == SIDO and len(table["columns"]) == len(ms.SPECS)
    keys = {column["key"] for column in table["columns"]}
    assert all(set(view["columns"]) <= keys and view["reading"] for view in table["views"]) and [view["id"] for view in table["views"]] == ["rent", "live", "supply"]
    seoul = table["rows"][0]
    assert seoul["display"]["rent_yoy"] == "+10.0%" and seoul["ranks"]["rent_yoy"] == 1 and seoul["periods"]["sale_tx"] == "2026-08"
    kinds = {column["key"]: column["kind"] for column in table["columns"]}
    assert kinds["rent_yoy"] == "pct" and kinds["jeonse_ratio"] == "share" and kinds["unsold"] == "count" and kinds["rent_supply"] == "level"
    late = next(row for row in table["rows"] if row["region"] == "광주")
    assert late["ranks"]["unsold"] is None and late["display"]["unsold"].endswith("호")


def test_signals(result):
    out = ms.signals(result)
    assert out["threshold"] == ms.THRESHOLD and out["regions"] == SIDO and len(out["indicators"]) == len(ms.SPECS)
    assert set(out["matrix"]) == set(SIDO) and set(out["matrix"]["서울"]) == {spec.key for spec in ms.SPECS}
    top = out["signals"][0]
    assert top["id"] == "서울:rent_yoy" and top["level"] == "strong" and top["direction"] == 1 and len(top["history"]["values"]) == ms.SPARK_MONTHS
    assert top["sentence"] == "서울 월세통합가격지수의 1년 전 대비 변화율은 2026년 10월 기준 +10.0%로, 2017년 이후 가장 높은 수준입니다. 17개 시도 가운데 1위입니다."
    assert out["counts"]["total"] == len(out["signals"]) >= 1 and out["counts"]["by_region"]["서울"] >= 1
    assert all(abs(item["z"]) >= ms.THRESHOLD for item in out["signals"]) and out["national"] == []
    assert len(out["method"]) == 5 and "판단이 아닙니다" in out["method"][3]
    # 같은 규칙을 지난 24개월에 적용한 건수. 잔잔한 시험 자료라 지난 달들에는 거의 표시되지 않는다.
    assert out["baseline"]["months"] == 24 and 0 <= out["baseline"]["low"] <= out["baseline"]["mean"] <= out["baseline"]["high"] < out["counts"]["total"] + 17


def test_flag_history_uses_only_earlier_values():
    base = ms.flag_history(panel())
    changed = panel()
    for metric in changed["metrics"]:                       # 가장 최근 달의 값을 모두 바꿔도 지난 달들의 판정은 그대로다
        for values in metric["series"].values():
            if values[-1] is not None:
                values[-1] = values[-1] * 5
    assert ms.flag_history(changed) == base and base["months"] == 24


def test_signal_facts_pass_the_sentence_check(result):
    facts = ms.signal_facts(result)
    assert facts and facts[0]["id"] == "S1" and facts[0]["signed"] == [["10.0", 1]]
    regions = [fact["text"].split(" ")[0] for fact in facts]
    assert all(regions.count(name) <= 2 for name in regions)              # 한 지역이 독차지하지 않는다
    if len(facts) >= 2:
        assert rb.check([rb.BriefSentence(**sentence) for sentence in scan_brief.rule_sentences(facts)[:4]], facts) == []


def test_upstream_failure_is_reported(monkeypatch):
    monkeypatch.undo()
    def down(*args, **kwargs):
        raise requests.ConnectionError("no route")
    monkeypatch.setattr(requests, "get", down)
    with pytest.raises(ms.UpstreamError):
        ms.fetch_panel()


def test_fetch_keeps_only_the_series_it_reads(monkeypatch):
    monkeypatch.undo()
    class Reply:
        def raise_for_status(self): pass
        def json(self):
            return {"metrics": [{"var": "V001", "scope": "sido"}, {"var": "V001", "scope": "gu"}, {"var": "V999", "scope": "sido"}, {"var": "V043", "scope": "nation"}]}
    seen = {}
    def get(url, params=None, **kwargs):
        seen.update(url=url, params=params)
        return Reply()
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setenv("INDICATOR_API_BASE", "https://indicators.example/api/")
    assert [(m["var"], m["scope"]) for m in ms.fetch_panel()["metrics"]] == [("V001", "sido"), ("V043", "nation")]
    assert seen == {"url": "https://indicators.example/api/indicators/bundle", "params": {"set": "all"}}


def test_brief_without_a_model_uses_the_facts_as_they_are(result, monkeypatch):
    monkeypatch.setattr(ms, "load_scan", lambda: result)
    out = scan_brief.signals_brief()
    assert out["source"] == "rule" and out["verified"] and out["facts"][0]["id"] == "S1"
    assert set(out["facts"][0]) == {"id", "text"}                          # 검사용 속성은 내보내지 않는다
    assert out["sentences"][0]["text"] == out["facts"][0]["text"]


def test_brief_is_not_written_when_almost_nothing_is_unusual(result, monkeypatch):
    one = ms.signal_facts(result)[:1]
    monkeypatch.setattr(ms, "load_scan", lambda: result)
    monkeypatch.setattr(ms, "signal_facts", lambda scan: one)
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("특이점이 2개보다 적으면 모델을 부르지 않는다"))
    out = scan_brief.signals_brief()
    assert out["source"] == "rule" and out["attempts"] == 0 and "거의 없어" in out["note"]
    assert [sentence["text"] for sentence in out["sentences"]] == [fact["text"] for fact in one]


def test_brief_is_checked_and_reused(result, monkeypatch):
    monkeypatch.setattr(ms, "load_scan", lambda: result)
    facts = ms.signal_facts(result)
    if len(facts) < 2:
        pytest.skip("요약할 특이점이 2개보다 적다")
    calls = []
    good = [{"text": "서울 월세통합가격지수의 1년 전 대비 변화율은 +10.0%로 17개 시도 가운데 1위입니다.", "facts": ["S1"]},
            {"text": facts[1]["text"], "facts": ["S2"]}]
    bad = [{"text": "서울 월세통합가격지수의 1년 전 대비 변화율은 +12.5%입니다.", "facts": ["S1"]}, {"text": facts[1]["text"], "facts": ["S2"]}]
    replies = [bad, good]
    def ask_json(messages, schema, **kwargs):
        calls.append(messages)
        return schema.model_validate({"sentences": replies[len(calls) - 1]}), {"model": "fake-model", "seconds": 1.0, "prompt_tokens": 50, "completion_tokens": 20, "raw": "{}"}
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "ask_json", ask_json)
    out = scan_brief.signals_brief()
    assert out["source"] == "llm" and out["attempts"] == 2 and "12.5" in calls[1][-1]["content"]
    assert "[S1] 서울 월세통합가격지수" in calls[0][1]["content"]              # 모델에는 사실 목록만 보낸다
    assert scan_brief.signals_brief() is out and len(calls) == 2              # 같은 자료에는 다시 부르지 않는다


def test_endpoints(local_database, result, monkeypatch):
    from app.main import app
    monkeypatch.setattr(ms, "load_scan", lambda: result)
    with TestClient(app) as client:
        table = client.get("/api/ai/regions/table")
        assert table.status_code == 200 and len(table.json()["rows"]) == 17 and "digest" not in table.json()
        signals = client.get("/ai/signals")
        assert signals.status_code == 200 and signals.json()["signals"][0]["region"] == "서울"
        brief = client.get("/ai/signals/brief")
        assert brief.status_code == 200 and brief.json()["source"] == "rule"
        # 코드가 계산한 응답은 CDN 이 보관하고(서버에 닿지 않으면 보관본으로 답한다), 규칙 문장으로 대신한 요약은 보관하지 않는다.
        assert "stale-if-error" in table.headers["cdn-cache-control"] and signals.headers["cache-control"] == "public, max-age=60"
        assert brief.headers["cache-control"] == "no-store" and brief.headers["cdn-cache-control"] == "no-store"
        def down():
            raise ms.UpstreamError("지표 API 에서 자료를 받지 못했습니다.")
        monkeypatch.setattr(ms, "load_scan", down)
        failed = client.get("/ai/signals")
        assert failed.status_code == 503 and "khmi" not in failed.text.lower()
        assert client.get("/ai/regions/table").status_code == 503
        spec = client.get("/api/openapi.json").json()
        assert {"/ai/regions/table", "/ai/signals", "/ai/signals/brief", "/ai/region/report"} <= set(spec["paths"])
