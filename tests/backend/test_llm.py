"""LLM 호출부(app/services/llm.py). 실제 모델은 부르지 않고 가짜 클라이언트로 실패 대응만 본다."""

import httpx
import pytest
from openai import APITimeoutError, InternalServerError, RateLimitError
from pydantic import BaseModel

from app.services import llm


class Draft(BaseModel):
    text: str


def _status_error(kind, status):
    request = httpx.Request("POST", "https://example.invalid/chat/completions")
    return kind("upstream", response=httpx.Response(status, request=request), body=None)


class _Message:
    def __init__(self, content):
        self.content = content


class _Choice:
    def __init__(self, content, finish_reason="stop"):
        self.message = _Message(content)
        self.finish_reason = finish_reason


class _Response:
    model = "fake-model"
    usage = None

    def __init__(self, content, finish_reason="stop"):
        self.choices = [_Choice(content, finish_reason)]


class FakeClient:
    """outcomes 를 순서대로 돌려주거나(응답) 던진다(예외). 부른 횟수를 센다."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **request):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def client(monkeypatch):
    def use(outcomes):
        fake = FakeClient(outcomes)
        monkeypatch.setattr(llm, "configured", lambda: True)
        monkeypatch.setattr(llm, "model_name", lambda: "fake-model")
        monkeypatch.setattr(llm, "_client", lambda: fake)
        monkeypatch.setattr(llm, "SERVER_ERROR_PAUSE", 0)
        return fake
    return use


MESSAGES = [{"role": "user", "content": "한 문장"}]


def test_a_server_error_is_retried_once_and_the_second_answer_is_used(client):
    fake = client([_status_error(InternalServerError, 500), _Response('{"text": "좋습니다"}')])
    parsed, usage = llm.ask_json(MESSAGES, Draft)
    assert parsed.text == "좋습니다" and fake.calls == 2 and usage["model"] == "fake-model"


def test_two_server_errors_in_a_row_become_one_plain_failure(client):
    fake = client([_status_error(InternalServerError, 500), _status_error(InternalServerError, 503)])
    with pytest.raises(llm.LLMError) as caught:
        llm.ask_json(MESSAGES, Draft)
    # 두 번까지만 부른다. 부르는 쪽이 또 다시 부르지 않게 retry 는 False 다(규칙 문장으로 넘어간다).
    assert fake.calls == 2 and caught.value.retry is False and caught.value.rate_limited is False
    assert "example.invalid" not in str(caught.value)          # 주소나 키를 메시지에 담지 않는다


def test_rate_limits_and_timeouts_are_not_retried(client):
    fake = client([_status_error(RateLimitError, 429)])
    with pytest.raises(llm.LLMError) as caught:
        llm.ask_json(MESSAGES, Draft)
    assert fake.calls == 1 and caught.value.rate_limited is True

    fake = client([APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))])
    with pytest.raises(llm.LLMError) as caught:
        llm.ask_json(MESSAGES, Draft)
    assert fake.calls == 1 and caught.value.retry is False    # 20초를 두 번 기다리게 하지 않는다


def test_cut_off_or_malformed_answers_ask_the_caller_to_retry(client):
    client([_Response('{"text": "잘린', finish_reason="length")])
    with pytest.raises(llm.LLMError) as caught:
        llm.ask_json(MESSAGES, Draft)
    assert caught.value.retry is True

    client([_Response('{"other": 1}')])
    with pytest.raises(llm.LLMError) as caught:
        llm.ask_json(MESSAGES, Draft)
    assert caught.value.retry is True


def test_without_settings_the_model_is_never_called(monkeypatch):
    monkeypatch.setattr(llm, "configured", lambda: False)
    monkeypatch.setattr(llm, "_client", lambda: pytest.fail("설정이 없으면 클라이언트를 만들지 않는다"))
    with pytest.raises(llm.LLMError):
        llm.ask_json(MESSAGES, Draft)
