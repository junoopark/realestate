"""LLM 호출 한 곳 — OpenAI 호환 주소로 Gemini 를 부른다 (수업 4주차 실습과 같은 방식).

키와 모델은 환경변수로만 받는다: LLM_BASE_URL · LLM_API_KEY · LLM_MODEL · LLM_REASONING.
키는 서버에만 두고 화면(JS)에는 넣지 않는다. 설정이 없으면 configured() 가 False 이고,
부르는 쪽은 규칙으로 만든 문장으로 대신한다.
"""

import json
import logging
import os
import time
from functools import lru_cache

from openai import InternalServerError, OpenAI, OpenAIError, RateLimitError
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 20.0
SERVER_ERROR_PAUSE = 0.8   # 모델 서버의 일시 오류(5xx) 뒤 한 번 다시 부르기 전에 쉬는 초


class LLMError(Exception):
    """모델 호출 실패 또는 응답이 스키마에 맞지 않음. 메시지에 키·주소를 담지 않는다.

    retry=True 는 다시 요청하면 나아질 수 있는 실패(형식 오류·잘림)다. 연결 실패·시간 초과는 False 로 두어
    사용자를 두 번 기다리게 하지 않는다. rate_limited=True 는 요청 한도에 걸린 것으로, 잠시 기다리면 풀린다.
    모델 서버의 일시 오류(5xx)는 이 예외가 되기 전에 _create 가 한 번 다시 부른다.
    """

    def __init__(self, message: str, *, retry: bool = False, rate_limited: bool = False):
        super().__init__(message)
        self.retry = retry
        self.rate_limited = rate_limited


def _reason(exc: OpenAIError) -> str:
    """모델 서버가 돌려준 거절 사유(오류 종류·상태 코드·응답 본문). 키·주소는 들어 있지 않다.

    화면에는 오류 종류만 보이므로, 운영 서버에서 왜 거절됐는지는 이 로그로 확인한다
    (2026-12-05 운영 서버에서만 BadRequestError 가 나 원인을 보려고 추가).
    """
    status = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    detail = json.dumps(body, ensure_ascii=False) if body is not None else str(exc)
    return f"{type(exc).__name__} status={status} {detail[:500]}"


def configured() -> bool:
    return all(os.getenv(name, "").strip() for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"))


def model_name() -> str:
    return os.getenv("LLM_MODEL", "").strip()


EMBED_DIM = 768  # DB 의 vector(768) 열과 같아야 한다. 기본 3,072차원 대신 768차원을 요청한다 (수업 5주차와 같은 값).


def embed_model() -> str:
    return os.getenv("LLM_EMBED_MODEL", "").strip() or "gemini-embedding-2"


def embed(texts: list[str], kind: str, titles: list[str] | None = None) -> list[list[float]]:
    """텍스트마다 벡터 하나. kind 는 'query'(질문) 또는 'document'(색인할 청크)."""
    if not configured():
        raise LLMError("LLM 이 설정되지 않았습니다.")
    # Gemini Embedding 의 접두어 형식: 입력이 질문인지 문서인지 알려 준다.
    if kind == "query":
        inputs = [f"task: search result | query: {text}" for text in texts]
    else:
        inputs = [f"title: {title} | text: {text}" for title, text in zip(titles or ["none"] * len(texts), texts)]
    try:
        response = _client().embeddings.create(model=embed_model(), input=inputs, dimensions=EMBED_DIM)
    except OpenAIError as exc:
        logger.warning("embedding call failed: %s", _reason(exc))
        raise LLMError(f"임베딩 호출 실패 ({type(exc).__name__})", rate_limited=isinstance(exc, RateLimitError)) from exc
    # 결과는 입력 순서대로 온다. Gemini 의 호환 주소는 첫 항목의 index 를 비워 보내므로(None) index 로 정렬하지 않는다.
    # 2026-11-29 에 묶음 요청과 낱개 요청의 벡터가 순서대로 같은 것을 확인했다.
    vectors = [item.embedding for item in response.data]
    if len(vectors) != len(texts) or any(len(vector) != EMBED_DIM for vector in vectors):
        raise LLMError("임베딩 응답의 개수나 차원이 요청과 다릅니다.")
    return vectors


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    # max_retries=0: 실패를 숨기지 않는다. 다시 부를지는 부르는 쪽이 정한다.
    return OpenAI(base_url=os.environ["LLM_BASE_URL"].strip(), api_key=os.environ["LLM_API_KEY"].strip(),
                  timeout=TIMEOUT_SECONDS, max_retries=0)


def _create(**request):
    """문장 작성 요청 한 번. 모델 서버의 일시 오류(5xx)면 잠깐 쉬고 한 번만 다시 부른다.

    2026-12-03 에 지역 브리핑 51건 가운데 3건, 보고서 요약 17건 가운데 1건이 InternalServerError 로 실패했다. 브리핑 3건은 0.6~2.0초 만에
    실패로 돌아왔다. 기다린 시간이 짧으므로 한 번 더 부르는 편이 규칙 문장으로 대신하는 것보다 낫다. 요청 한도(429)·시간 초과·연결 실패는
    다시 불러도 바로 나아지지 않거나 사용자를 오래 기다리게 하므로 다시 부르지 않는다.
    """
    try:
        return _client().chat.completions.create(**request)
    except InternalServerError:
        logger.warning("model server error (5xx); retrying once")
        time.sleep(SERVER_ERROR_PAUSE)
        return _client().chat.completions.create(**request)


def ask_json(messages: list[dict], schema: type[BaseModel], *, max_tokens: int = 700, temperature: float = 0.2):
    """결과 스키마를 요청에 넣어 보내고, 받은 JSON 을 같은 스키마로 검사한다. (결과 객체, 사용 기록)을 돌려준다."""
    if not configured():
        raise LLMError("LLM 이 설정되지 않았습니다.")
    effort = os.getenv("LLM_REASONING", "").strip()
    started = time.monotonic()
    try:
        response = _create(
            model=model_name(), temperature=temperature, max_tokens=max_tokens,
            response_format={"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()}},
            messages=messages,
            **({"reasoning_effort": effort} if effort else {}),
        )
    except OpenAIError as exc:
        logger.warning("chat call failed: %s", _reason(exc))
        raise LLMError(f"모델 호출 실패 ({type(exc).__name__})", rate_limited=isinstance(exc, RateLimitError)) from exc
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
