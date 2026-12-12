"""색인 — 검토한 자료 → 청크 → 임베딩 → rag_chunks. 내용이나 모델이 바뀐 청크만 다시 임베딩한다.

서버가 켜질 때는 색인하지 않는다(켜질 때마다 임베딩 API 를 부르지 않기 위해). 정책 수집(POST /policies/refresh, 6시간마다)이
끝날 때 함께 실행되고, CLI(scripts/sync_rag.py) 나 관리자 주소(POST /ai/rag/sync)로도 실행한다. 묶음 하나를 저장할 때마다 DB 에 남으므로, 중간에 멈춰도 다시 실행하면 이어서 한다.
"""

import time

from sqlalchemy.exc import SQLAlchemyError

from app.services import llm, rag_corpus, rag_store
from app.services.content_store import get_content
from app.services.policy_briefs import merge_briefs

BATCH = 32   # 임베딩 요청 한 번에 보내는 청크 수
WAIT = 20    # 요청 한도에 걸렸을 때 다시 시도하기 전에 기다리는 초. 한도는 분 단위로 풀린다.


def policies() -> dict:
    """주요 정책 = 검토한 자료 + 자동 수집한 공식 발표의 원문 발췌. 화면 '주요 정책 정리'와 같은 목록을 색인한다.
    (2026-12-08: 검토한 8건만 색인해서, 화면에 보이는 자동 수집 발표를 물으면 챗봇이 찾지 못했다.)"""
    reviewed = get_content("policies") or {}
    try:
        return merge_briefs(reviewed)
    except SQLAlchemyError:
        return reviewed


def sync(embed=None, *, patience: int = 0, sleep=time.sleep) -> dict:
    """patience: 요청 한도에 걸렸을 때 묶음마다 기다렸다 다시 시도하는 횟수. 0 이면 기다리지 않고 남은 수를 돌려준다.

    2026-11-29: 134개 청크를 32개씩 연달아 보내자 두 번째 묶음에서 한도(RateLimitError)에 걸렸다. 그래서 CLI 는 기다리며 이어 가고,
    HTTP 로 부르는 관리자 주소는 기다리지 않고 status="partial" 을 돌려준다(다시 부르면 이어서 한다).
    """
    embed = embed or llm.embed
    rag_store.ensure_schema()
    chunks = rag_corpus.build_chunks(policies(), get_content("policy-history"), get_content("knowledge"), get_content("policy-ledger"),
                                     get_content("zones"))
    model = llm.embed_model()
    stored = rag_store.existing()
    stale = set(stored) - {chunk["id"] for chunk in chunks}
    rag_store.delete(stale)
    changed = [chunk for chunk in chunks if stored.get(chunk["id"]) != (chunk["content_hash"], model)]
    embedded = 0
    for start in range(0, len(changed), BATCH):
        batch = changed[start:start + BATCH]
        vectors = None
        for attempt in range(patience + 1):
            try:
                vectors = embed([chunk["text"] for chunk in batch], "document", [chunk["title"] for chunk in batch])
                break
            except llm.LLMError as exc:
                if not exc.rate_limited:
                    raise
                if attempt < patience:
                    sleep(WAIT)
        if vectors is None:
            break
        rag_store.upsert(batch, vectors, model)
        embedded += len(batch)
    pending = len(changed) - embedded
    return {"status": "partial" if pending else "ok", "embedded": embedded, "pending": pending, "unchanged": len(chunks) - len(changed),
            "deleted": len(stale), "embedding_model": model, **rag_store.status()}
