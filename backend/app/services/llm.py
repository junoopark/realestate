"""LLM 호출 한 곳 — OpenAI 호환 주소로 Gemini 를 부른다 (수업 4주차 실습과 같은 방식).

키와 모델은 환경변수로만 받는다: LLM_BASE_URL · LLM_API_KEY · LLM_MODEL · LLM_REASONING.
키는 서버에만 두고 화면(JS)에는 넣지 않는다. 설정이 없으면 configured() 가 False 이고,
부르는 쪽은 규칙으로 만든 문장으로 대신한다.
"""

import os
import time
from functools import lru_cache

from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

TIMEOUT_SECONDS = 20.0


class LLMError(Exception):
    """모델 호출 실패 또는 응답이 스키마에 맞지 않음. 메시지에 키·주소를 담지 않는다.

    retry=True 는 다시 요청하면 나아질 수 있는 실패(형식 오류·잘림)다. 연결 실패·시간 초과는 False 로 두어
    사용자를 두 번 기다리게 하지 않는다.
    """

    def __init__(self, message: str, *, retry: bool = False):
        super().__init__(message)
        self.retry = retry


def configured() -> bool:
    return all(os.getenv(name, "").strip() for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))


def model_name() -> str:
    return os.getenv("LLM_MODEL", "").strip()


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    # max_retries=0: 실패를 숨기지 않는다. 다시 부를지는 부르는 쪽이 정한다.
    return OpenAI(base_url=os.environ["LLM_BASE_URL"].strip(), api_key=os.environ["LLM_API_KEY"].strip(),
                  timeout=TIMEOUT_SECONDS, max_retries=0)


def ask_json(messages: list[dict], schema: type[BaseModel], *, max_tokens: int = 700, temperature: float = 0.2):
    """결과 스키마를 요청에 넣어 보내고, 받은 JSON 을 같은 스키마로 검사한다. (결과 객체, 사용 기록)을 돌려준다."""
    if not configured():
        raise LLMError("LLM 이 설정되지 않았습니다.")
    effort = os.getenv("LLM_REASONING", "").strip()
    started = time.monotonic()
    try:
        response = _client().chat.completions.create(
            model=model_name(), temperature=temperature, max_tokens=max_tokens,
            response_format={"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}},
            messages=messages,
            **({"reasoning_effort": effort} if effort else {}),
        )
    except OpenAIError as exc:
        raise LLMError(f"모델 호출 실패 ({type(exc).__name__})") from exc
    choice = response.choices[0]
    content = choice.message.content or ""
    if choice.finish_reason == "length" or not content.strip():
        raise LLMError("모델 응답이 비었거나 출력 상한에서 잘렸습니다.", retry=True)
    try:
        parsed = schema.model_validate_json(content)
    except ValidationError as exc:
        raise LLMError("모델 응답이 JSON 문법 또는 결과 스키마에 맞지 않습니다.", retry=True) from exc
    usage = response.usage
    return parsed, {
        "model": response.model, "seconds": round(time.monotonic() - started, 2),
        "prompt_tokens": getattr(usage, "prompt_tokens", None), "completion_tokens": getattr(usage, "completion_tokens", None),
        "raw": content,
    }
