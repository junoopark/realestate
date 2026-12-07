"""지역 검토 보고서와 AI 문장 보관: 지역 상황 · 정책 현황 · 주의할 점 · 요약의 검사. 네트워크와 실제 LLM 은 쓰지 않는다."""

import pytest
from fastapi.testclient import TestClient

from app.services import ai_store, cache, llm, market_scan as ms, region_brief as rb, region_report as rr, research_forecast
from app.services.content_store import read_seed
from test_market_scan import panel

# 연구 모형 결과(khmi-research-forecast/1)의 지역 항목 모양. 서울은 3개월 급등 경보, 6개월은 보통. 세종은 두 기간 모두 비공개.
BACKTEST = {"n": 68, "mae": 0.16, "baseline_mae": 0.35, "coverage80": 0.83, "coverage_n": 54}
REASON = "백테스트 E2 오차가 직전 값 유지보다 작지 않습니다."
PREDICTION = {"region": "서울", "now": 103.9, "horizons": [
    {"h": 3, "target_period": "2027-01", "published": True, "change_pct": 2.0, "lo_pct": 1.7, "hi_pct": 2.8, "point": 106.0, "lo": 105.7, "hi": 106.8,
     "p_up": 0.78, "p_down": 0.0, "alert": "up", "backtest": BACKTEST},
    {"h": 6, "target_period": "2027-04", "published": True, "change_pct": 3.5, "lo_pct": 2.0, "hi_pct": 5.0, "point": 107.5, "lo": 106.0, "hi": 109.1,
     "p_up": 0.45, "p_down": 0.0, "alert": "mid", "backtest": BACKTEST}]}
WITHHELD = {"region": "세종", "now": 101.5, "horizons": [{"h": h, "target_period": period, "published": False, "reason": REASON, "backtest": BACKTEST}
                                                     for h, period in ((3, "2027-01"), (6, "2027-04"))]}
RESEARCH = {"base_period": "2026-10", "model": {"event_threshold_pct": {"up": 1.0, "down": -1.0}}, "regions": [PREDICTION, WITHHELD]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("LLM must not be called here"))
    result = ms.scan(panel())
    monkeypatch.setattr(ms, "load_scan", lambda: result)
    monkeypatch.setattr(research_forecast, "active_result", lambda: RESEARCH)
    rr._reports.clear()
    cache.clear("ai:")


def fake_llm(monkeypatch, *replies):
    calls, queue = [], list(replies)
    def ask_json(messages, schema, **kwargs):
        calls.append(messages)
        return schema.model_validate({"sentences": queue.pop(0)}), {"model": "fake-model", "seconds": 1.2, "prompt_tokens": 300, "completion_tokens": 80, "raw": "{}"}
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "model_name", lambda: "fake-model")
    monkeypatch.setattr(llm, "ask_json", ask_json)
    return calls


def good(report):
    """사실을 그대로 옮긴 3문장 (검사를 통과한다)."""
    return [{"text": fact["text"], "facts": [fact["id"]]} for fact in report["facts"][:3]]


def test_zone_status_reads_the_reviewed_zone_history():
    zones = read_seed("zones")
    seoul, sejong, gyeonggi = (rr.zone_status(name, zones) for name in ("서울", "세종", "경기"))
    assert seoul["share"] == 1.0 and len(seoul["items"]) == 25 and seoul["text"].startswith("시군구 전체가 규제지역")
    assert all(item["since"] and "투기과열지구" in item["state"] for item in seoul["items"])
    assert sejong["share"] == 0 and sejong["items"] == [] and "없습니다" in sejong["text"]
    assert 0 < gyeonggi["share"] < 1 and "%가 규제지역" in gyeonggi["text"] and any(item["name"] == "과천시" for item in gyeonggi["items"])
    assert seoul["as_of"] == zones["as_of"]
    assert rr.zone_status("서울", None)["share"] is None                      # 자료를 못 읽으면 지어내지 않는다


@pytest.mark.parametrize("policy,region,share,expected", [
    ({"name": "6·27 가계부채 관리 강화 방안", "summary": "수도권·규제지역의 주택구입용 주담대 한도"}, "서울", 1.0, "수도권을 대상으로 한 조치에 해당"),
    ({"name": "6·27 가계부채 관리 강화 방안", "summary": "수도권·규제지역의 주택구입용 주담대 한도"}, "부산", 0.0, "이 지역은 직접 대상이 아닙니다"),
    ({"name": "9·7 주택공급 확대방안", "summary": "수도권 135만 호 착공"}, "세종", 0.0, "수도권을 대상으로 한 조치로"),
    ({"name": "규제지역 추가 지정", "summary": "동탄·기흥·구리", "zone": True}, "부산", 0.0, "이 지역에는 규제지역이 없습니다"),
    ({"name": "규제지역 추가 지정", "summary": "동탄·기흥·구리", "zone": True}, "대구", 0.2, "이 지역의 규제지역에 해당"),
    ({"name": "주거안정플랜", "summary": "공적주택 119만 호", "highlights": ["보편형 공공임대"]}, "제주", 0.0, "지역을 가리지 않는 조치"),
])
def test_applies_reads_only_the_scope_words_in_the_policy(policy, region, share, expected):
    assert expected in rr._applies(policy, region, share)


def test_report_sections(local_database):
    report = rr.report("서울", use_llm=False)
    assert report["region"] == "서울" and report["period"] == "2026-10"
    assert [group["id"] for group in report["groups"]] == ["price", "balance", "supply", "demand"]
    price = {row["key"]: row for row in report["groups"][0]["rows"]}
    assert price["rent_yoy"]["label"] == "월세통합가격지수" and price["rent_yoy"]["change"] == "+10.0%" and price["rent_yoy"]["rank"] == 1
    assert price["rent_yoy"]["flag"] == "2017년 이후 가장 높은 수준" and price["sale_yoy"]["flag"] is None
    assert price["jeonse_ratio"]["now"].endswith("%") and price["jeonse_ratio"]["change"].endswith("%p")
    assert sum(len(group["rows"]) for group in report["groups"]) == len(ms.SPECS)
    policy = report["policy"]
    assert policy["zone"]["share"] == 1.0 and policy["zone"]["rules"] and policy["stance"]["now"] == 130
    assert [item["date"] for item in policy["policies"]] == sorted((item["date"] for item in policy["policies"]), reverse=True)
    assert all(item["applies"] and item["url"].startswith("http") for item in policy["policies"]) and len(policy["recent"]) == 5
    assert report["forecast"]["horizons"][0]["alert"] == "up" and set(report["facts"][0]) == {"id", "text"}


def test_cautions_come_from_rules(local_database):
    seoul = {item["title"]: item for item in rr.report("서울", use_llm=False)["cautions"]}
    assert seoul["월세지수 1년 변화: 평소 범위 밖"]["level"] == "주의" and "+10.0%" in seoul["월세지수 1년 변화: 평소 범위 밖"]["text"]
    alert = seoul["월세 예측 경보: 3개월 급등 경보"]["text"]                       # 6개월은 보통이라 항목에 넣지 않는다
    assert "3개월 뒤(2027년 1월)" in alert and "1% 이상 오를 확률은 78%입니다" in alert and "예측 106.0, 80% 범위 105.7~106.8" in alert
    assert seoul["규제지역이 있는 지역"]["facts"] and seoul["규제지역이 있는 지역"]["to"] == "/policy/zones"
    assert "시도 단위의 평균" in seoul["자료의 범위"]["text"]
    sejong = {item["title"]: item for item in rr.report("세종", use_llm=False)["cautions"]}
    assert "규제지역이 있는 지역" not in sejong and sejong["월세 예측을 공개하지 않는 지역"]["text"] == "예측 정확도가 충분하지 않아 이 지역의 월세 예측을 공개하지 않습니다."


@pytest.mark.parametrize("error", [research_forecast.NoRun(), RuntimeError("DB")])
def test_forecast_failure_does_not_break_the_report(local_database, monkeypatch, error):
    def down():
        raise error
    monkeypatch.setattr(research_forecast, "active_result", down)
    report = rr.report("부산", use_llm=False)
    assert report["forecast"] is None and not any("예측" in item["title"] for item in report["cautions"])


def test_prediction_cautions_merge_alerts_of_both_horizons():
    both = {**PREDICTION, "horizons": [{**entry, "alert": "up", "p_up": 0.6} for entry in PREDICTION["horizons"]]}
    [item] = rr._prediction_cautions("서울", both, {"up": 1.0, "down": -1.0})
    assert item["title"] == "월세 예측 경보: 3개월 급등 경보 · 6개월 급등 경보" and item["to"] == "/forecast?region=서울"
    assert "6개월 뒤(2027년 4월)" in item["text"] and item["text"].endswith("예측은 확정된 전망이 아닙니다.")
    down = {**PREDICTION, "horizons": [{**PREDICTION["horizons"][0], "alert": "down", "p_up": 0.0, "p_down": 0.55}]}
    assert "1% 이상 내릴 확률은 55%입니다" in rr._prediction_cautions("서울", down, {"up": 1.0, "down": -1.0})[0]["text"]
    # 숫자는 보고서 화면의 예측 참고 절(toFixed · Math.round)과 같게 반올림한다: 110.25 → 110.3, 0.125 → 13%.
    tie = {**PREDICTION, "horizons": [{**PREDICTION["horizons"][1], "alert": "up", "p_up": 0.125, "hi": 110.25}]}
    tied = rr._prediction_cautions("서울", tie, {"up": 1.0, "down": -1.0})[0]["text"]
    assert "확률은 13%입니다" in tied and "80% 범위 106.0~110.3" in tied
    quiet = {**PREDICTION, "horizons": [{**entry, "alert": "mid"} for entry in PREDICTION["horizons"]]}
    assert rr._prediction_cautions("서울", quiet, {}) == [] and rr._prediction_cautions("서울", None, {}) == []


@pytest.mark.parametrize("region", ["서울", "세종", "경기", "광주", "제주"])
def test_rule_summary_always_passes_the_check(local_database, region):
    report = rr.report(region, use_llm=False)
    assert report["summary"]["source"] == "rule" and 2 <= len(report["summary"]["sentences"]) <= 4
    zone = rr.zone_status(region, read_seed("zones"))
    facts = rr._facts(region, ms.load_scan()["cells"][region], zone)
    assert rb.check([rb.BriefSentence(**sentence) for sentence in rr.rule_sentences(facts)], facts) == []


def test_summary_is_checked_before_it_is_shown(local_database, monkeypatch):
    base = rr.report("서울", use_llm=False)
    wrong = [{"text": "서울 월세통합가격지수의 1년 전 대비 변화율은 +12.0%입니다.", "facts": ["F1"]}, *good(base)[1:]]
    calls = fake_llm(monkeypatch, wrong, good(base))
    report = rr.report("서울")
    assert report["summary"]["source"] == "llm" and report["summary"]["attempts"] == 2 and "12.0" in calls[1][-1]["content"]
    assert "[F1] 서울 월세통합가격지수" in calls[0][1]["content"] and "투자 매력에 대한 평가를 쓰지 않는다" in calls[0][0]["content"]
    assert rr.report("서울") is report and len(calls) == 2                    # 같은 자료에는 다시 부르지 않는다
    rr._reports.clear()
    fake_llm(monkeypatch, wrong, wrong)
    fallback = rr.report("서울")
    assert fallback["summary"]["source"] == "rule" and "12.0" not in " ".join(s["text"] for s in fallback["summary"]["sentences"])


def test_outlook_words_are_rejected(local_database, monkeypatch):
    base = rr.report("서울", use_llm=False)
    outlook = [{"text": base["facts"][0]["text"] + " 앞으로도 오를 전망입니다.", "facts": ["F1"]}, *good(base)[1:]]
    fake_llm(monkeypatch, outlook, outlook)
    report = rr.report("서울")
    assert report["summary"]["source"] == "rule" and "전망" in report["summary"]["problems"][0]


def test_verified_sentences_survive_a_restart(local_database, monkeypatch):
    monkeypatch.setattr(ai_store, "ENABLED", True)
    base = rr.report("서울", use_llm=False)
    calls = fake_llm(monkeypatch, good(base))
    first = rr.report("서울")
    assert first["summary"]["source"] == "llm" and len(calls) == 1
    rr._reports.clear()                                                         # 서버가 재시작된 것처럼 메모리를 비운다
    again = rr.report("서울")
    assert again["summary"]["sentences"] == first["summary"]["sentences"] and len(calls) == 1
    # 규칙 문장으로 대신한 결과는 보관하지 않는다: 모델이 돌아오면 다시 쓴다.
    wrong = [{"text": "부산 월세통합가격지수의 1년 전 대비 변화율은 +99.9%입니다.", "facts": ["F1"]}, {"text": "부산은 좋습니다.", "facts": ["F2"]}]
    fake_llm(monkeypatch, wrong, wrong)
    assert rr.report("부산")["summary"]["source"] == "rule"
    rr._reports.clear()
    busan = rr.report("부산", use_llm=False)
    retry = fake_llm(monkeypatch, good(busan))
    assert rr.report("부산")["summary"]["source"] == "llm" and len(retry) == 1


def test_store_fails_soft_and_replaces_old_rows(local_database, monkeypatch):
    monkeypatch.setattr(ai_store, "ENABLED", True)
    ai_store.put("brief:서울:3:aaa:m:v1", "brief:서울:3", {"n": 1})
    ai_store.put("brief:서울:3:bbb:m:v1", "brief:서울:3", {"n": 2})
    assert ai_store.get("brief:서울:3:aaa:m:v1") is None and ai_store.get("brief:서울:3:bbb:m:v1") == {"n": 2}
    monkeypatch.setenv("DATABASE_URL", "sqlite:///Z:/no/such/folder/x.db")
    from app.db.session import get_engine
    get_engine.cache_clear()
    assert ai_store.get("brief:서울:3:bbb:m:v1") is None                        # DB 에 닿지 않아도 예외를 내지 않는다
    ai_store.put("k", "s", {"n": 3})


def test_endpoint(local_database, monkeypatch):
    from app.main import app
    with TestClient(app) as client:
        quick = client.get("/api/ai/region/report", params={"region": "세종", "summary": "rule"})
        assert quick.status_code == 200
        body = quick.json()
        assert body["summary"]["source"] == "rule" and body["policy"]["zone"]["share"] == 0 and len(body["groups"]) == 4 and "digest" not in body
        assert "stale-if-error" in quick.headers["cdn-cache-control"]              # 사실만 담은 응답은 보관해도 된다
        fallback = client.get("/ai/region/report", params={"region": "세종"})      # 모델이 없어 규칙 문장으로 대신한 요약
        assert fallback.json()["summary"]["source"] == "rule" and fallback.headers["cache-control"] == "no-store"
        assert client.get("/ai/region/report", params={"region": "수도권"}).status_code == 404
        assert client.get("/ai/region/report", params={"region": "서울", "summary": "fast"}).status_code == 422
        def down():
            raise ms.UpstreamError("지표 API 에서 자료를 받지 못했습니다.")
        monkeypatch.setattr(ms, "load_scan", down)
        assert client.get("/ai/region/report", params={"region": "부산", "summary": "rule"}).status_code == 503
