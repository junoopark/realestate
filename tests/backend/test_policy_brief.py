"""정책 브리핑: 원장의 항목만 근거로 쓰고, 숫자를 대조한 뒤 내보낸다. 네트워크와 실제 LLM 은 쓰지 않는다."""

import pytest
from fastapi.testclient import TestClient

from app.services import llm, policy_brief as pb, region_brief as rb
from app.services.ask import ADVICE_OUT
from app.services.content_store import read_seed

LEDGER = read_seed("policy-ledger")
P1015 = next(item for item in LEDGER["policies"] if item["id"] == "p1015")


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("LLM must not be called here"))
    pb._briefs.clear()


def fake_llm(monkeypatch, *replies):
    calls, queue = [], list(replies)
    def ask_json(messages, schema, **kwargs):
        calls.append(messages)
        return schema.model_validate({"sentences": queue.pop(0)}), {"model": "fake-model", "seconds": 1.0, "prompt_tokens": 200, "completion_tokens": 60, "raw": "{}"}
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "ask_json", ask_json)
    return calls


def test_facts_are_the_ledger_fields():
    facts = pb.policy_facts(P1015)
    texts = [fact["text"] for fact in facts]
    assert facts[0]["id"] == "P1" and "10·15 주택시장 안정화 대책" in texts[0] and "2025-10-15" in texts[0] and "상태: 시행" in texts[0]
    assert texts[1] == "요약: " + P1015["summary"]
    assert [text for text in texts if text.startswith("핵심 내용: ")] == ["핵심 내용: " + line for line in P1015["highlights"]]
    assert texts[-1] == "읽을 때 유의: " + P1015["reading"] and len(facts) == 5 + len(P1015["highlights"])


@pytest.mark.parametrize("policy", LEDGER["policies"], ids=lambda item: item["id"])
def test_rule_sentences_pass_the_check_for_every_policy(policy):
    facts = pb.policy_facts(policy)
    rule = pb.rule_sentences(facts)
    assert len(rule) == 3 and rule[0]["text"] == policy["summary"]
    problems = rb.check([rb.BriefSentence(**sentence) for sentence in rule], facts, ADVICE_OUT)
    assert [problem for problem in problems if "200자" not in problem] == []    # 원장의 문장이 길어도 숫자·근거 검사는 통과한다


def test_without_a_model_the_ledger_sentences_are_shown(local_database):
    out = pb.brief("p1015")
    assert out["source"] == "rule" and out["attempts"] == 0 and out["id"] == "p1015" and set(out["facts"][0]) == {"id", "text"}
    assert [sentence["text"] for sentence in out["sentences"]] == [P1015["summary"], P1015["change"], P1015["reading"]]
    with pytest.raises(pb.NotFound):
        pb.brief("p9999")


def test_numbers_are_checked_against_the_ledger(local_database, monkeypatch):
    good = [{"text": "서울 전역과 경기 12개 지역의 규제를 강화하고 고가주택 대출 한도를 낮췄습니다.", "facts": ["P2"]},
            {"text": "2023년에 축소했던 규제지역을 다시 넓혔습니다.", "facts": ["P6"]},
            {"text": "토지거래허가구역은 2025년 10월 20일부터 효력이 생겼습니다.", "facts": ["P7"]}]
    wrong = [{**good[0], "text": "서울 전역과 경기 15개 지역의 규제를 강화했습니다."}, *good[1:]]
    calls = fake_llm(monkeypatch, wrong, good)
    out = pb.brief("p1015")
    assert out["source"] == "llm" and out["attempts"] == 2 and "15" in calls[1][-1]["content"]
    assert "[P2] 요약: " in calls[0][1]["content"] and "가격이 어떻게 될지는 쓰지 않는다" in calls[0][0]["content"]
    assert pb.brief("p1015") is out and len(calls) == 2


def test_policy_words_are_allowed_but_advice_is_not(local_database, monkeypatch):
    facts = pb.policy_facts(next(item for item in LEDGER["policies"] if item["id"] == "p0627"))
    gap = next(fact for fact in facts if "갭투자" in fact["text"])
    ok = [rb.BriefSentence(text="갭투자 자금 관리를 위해 전세대출을 제한했습니다.", facts=[gap["id"]]), rb.BriefSentence(text="수도권이 대상입니다.", facts=["P2"])]
    assert rb.check(ok, facts, ADVICE_OUT) == []                               # 정책 원문의 '투자'는 막지 않는다
    assert "투자" in rb.check(ok, facts)[0]                                    # 통계 문장용 규칙이었다면 걸린다
    advice = [rb.BriefSentence(text="지금 매수를 추천합니다.", facts=["P2"]), ok[1]]
    assert "권유" in rb.check(advice, facts, ADVICE_OUT)[0]


def test_an_iso_date_in_the_ledger_matches_the_same_date_written_in_korean():
    # 원장의 발표일은 '2026-09-21' 이고 문장은 '2026년 9월 21일' 이라고 쓴다. '09' 와 '9' 는 같은 숫자다 (2026-12-03 실제 사례).
    facts = pb.policy_facts(next(item for item in LEDGER["policies"] if item["id"] == "p0921"))
    assert "2026-09-21" in facts[0]["text"]
    sentences = [rb.BriefSentence(text="국토교통부는 2026년 9월 21일에 주거안정플랜을 발표했습니다.", facts=["P1"]),
                 rb.BriefSentence(text="2030년까지 공적주택 119만 호를 공급합니다.", facts=["P2"])]
    assert rb.check(sentences, facts, ADVICE_OUT, periods=False) == []
    wrong = [rb.BriefSentence(text="국토교통부는 2026년 9월 12일에 주거안정플랜을 발표했습니다.", facts=["P1"]), sentences[1]]
    assert "없는 숫자(12)" in rb.check(wrong, facts, ADVICE_OUT, periods=False)[0]


def test_policy_dates_are_not_treated_as_reference_months():
    # 6·30 대책: 한 사실에 효력일과 종료일이 함께 있다. 종료일을 옮기지 않았다고 틀린 문장은 아니다 (2026-12-03 실제 사례).
    facts = pb.policy_facts(next(item for item in LEDGER["policies"] if item["id"] == "p0630"))
    until = next(fact for fact in facts if "2027년 12월 31일" in fact["text"])
    since = next(fact for fact in facts if fact["text"].startswith("시행 시점"))
    sentences = [rb.BriefSentence(text="규제지역은 2026년 7월 1일, 토지거래허가구역은 7월 5일부터 효력이 생겼습니다.", facts=[until["id"], since["id"]]),
                 rb.BriefSentence(text="화성시 전체가 아니라 동탄구만 해당합니다.", facts=["P8"])]
    assert rb.check(sentences, facts, ADVICE_OUT, periods=False) == []         # 정책 브리핑이 쓰는 설정
    assert "기준 시점(2027년 12월)" in rb.check(sentences, facts, ADVICE_OUT)[0]  # 통계 문장용 검사였다면 떨어진다


def test_endpoint(local_database):
    from app.main import app
    with TestClient(app) as client:
        reply = client.get("/api/ai/policy/brief", params={"id": "p0921"})
        assert reply.status_code == 200 and reply.json()["source"] == "rule" and reply.json()["name"] == "주거안정플랜"
        assert reply.headers["cache-control"] == "no-store"                        # 원장 문장으로 대신한 응답은 보관하지 않는다
        ledger = client.get("/api/policies/ledger")
        assert ledger.status_code == 200 and "stale-if-error" in ledger.headers["cdn-cache-control"]
        assert client.get("/ai/policy/brief", params={"id": "p9999"}).status_code == 404
        assert client.get("/ai/policy/brief", params={"id": "../etc"}).status_code == 422
        assert "/ai/policy/brief" in client.get("/api/openapi.json").json()["paths"]
