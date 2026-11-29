"""pgvector 가 있는 실제 PostgreSQL 에서 챗봇의 색인과 검색을 확인한다. 주소를 주지 않으면 건너뛴다.

로컬에 시험용 DB 를 띄우고(한 줄):

    docker run -d --name khmi-pgvector -e POSTGRES_PASSWORD=khmi-local -e POSTGRES_DB=khmi -p 127.0.0.1:54329:5432 pgvector/pgvector:pg17 -c ssl=on -c ssl_cert_file=/etc/ssl/certs/ssl-cert-snakeoil.pem -c ssl_key_file=/etc/ssl/private/ssl-cert-snakeoil.key

환경변수를 주고 실행한다:

    TEST_PGVECTOR_URL=postgresql+psycopg://postgres:khmi-local@127.0.0.1:54329/khmi python -m pytest tests/backend/test_rag_pgvector.py

서버는 PostgreSQL 에 TLS 로만 접속하므로(db/session.py 의 sslmode=require) 컨테이너도 ssl=on 으로 띄운다.
이 테스트는 rag_chunks 테이블을 지우고 다시 만든다. 그래서 내 컴퓨터(127.0.0.1·localhost)의 DB 가 아니면 실행하지 않는다.
"""

import os
import re
import zlib

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.db.session import get_engine
from app.services import ask, llm, rag_index, rag_store
from app.services.content_store import initialize_storage

URL = os.getenv("TEST_PGVECTOR_URL", "").strip()
pytestmark = pytest.mark.skipif(not URL, reason="TEST_PGVECTOR_URL 을 주면 실제 PostgreSQL + pgvector 에서 확인한다")


def fake_embed(texts, kind, titles=None):
    vectors = []
    for item in texts:
        letters = re.sub(r"\s+", "", item)
        vector = [0.0] * llm.EMBED_DIM
        for pair in zip(letters, letters[1:]):
            vector[zlib.crc32("".join(pair).encode()) % llm.EMBED_DIM] += 1.0
        vectors.append(vector)
    return vectors


@pytest.fixture
def postgres(monkeypatch):
    assert make_url(URL).host in ("127.0.0.1", "localhost"), "테이블을 지우는 테스트다. 내 컴퓨터의 시험용 DB 에서만 실행한다."
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setattr(llm, "embed", fake_embed)
    get_engine.cache_clear()
    rag_store._modes.clear()
    rag_store._loaded.clear()
    initialize_storage()
    with get_engine().begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS rag_chunks"))
    yield get_engine()
    with get_engine().begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS rag_chunks"))
    get_engine().dispose()
    get_engine.cache_clear()
    rag_store._modes.clear()


def test_index_and_search_with_the_pgvector_operator(postgres):
    assert rag_store.ensure_schema() == "pgvector"
    with postgres.connect() as connection:
        assert connection.execute(text("SELECT udt_name FROM information_schema.columns WHERE table_name = 'rag_chunks' AND column_name = 'embedding'")).scalar() == "vector"
        assert connection.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname = 'rag_chunks'")).scalar() is True
    first = rag_index.sync()
    assert first["status"] == "ok" and first["mode"] == "pgvector" and first["embedded"] == first["chunks"] > 100
    again = rag_index.sync(lambda *a, **k: pytest.fail("unchanged chunks must not be embedded again"))
    assert again["embedded"] == 0 and again["unchanged"] == first["chunks"]
    model = llm.embed_model()
    assert rag_store.version(model).startswith(f"{first['chunks']}:")

    question = "공공재개발 이주비·사업비 이차보전 확대 내용은?"
    query = fake_embed([question], "query")[0]
    hits = rag_store.search(query, 5, model)
    assert hits[0]["title"] == "공공재개발 이주비·사업비 이차보전 확대" and [hit["score"] for hit in hits] == sorted((hit["score"] for hit in hits), reverse=True)

    # SQL 의 <=> 로 구한 순위·점수가 numpy 로 계산한 코사인 유사도와 같다.
    with postgres.connect() as connection:
        rows = connection.execute(text("SELECT id, text, title FROM rag_chunks")).all()
    matrix = np.asarray(fake_embed([row[1] for row in rows], "document"), dtype="float32")
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    scores = matrix @ (np.asarray(query, dtype="float32") / np.linalg.norm(query))
    expected = [rows[index][0] for index in np.argsort(scores)[::-1][:5]]
    assert [hit["id"] for hit in hits] == expected
    assert max(abs(hit["score"] - float(scores[[row[0] for row in rows].index(hit["id"])])) for hit in hits) < 1e-4

    named = rag_store.containing(query, ["8·13"], model)
    assert named and all("8·13" in hit["title"] + hit["text"] for hit in named)
    assert ask.retrieve(query, ["8·13"], model)[0]["boost"] in (0.0, ask.TITLE_BOOST, ask.TEXT_BOOST)
    assert rag_store.search(query, 5, "model-without-index") == []


def test_upsert_and_delete(postgres):
    rag_index.sync()
    model = llm.embed_model()
    total = rag_store.status()["chunks"]
    chunk_id, (content_hash, _) = next(iter(rag_store.existing().items()))
    rag_store.upsert([{"id": chunk_id, "doc_id": "d", "kind": "term", "title": "제목을 바꿨습니다", "text": "본문", "content_hash": content_hash}],
                     fake_embed(["본문"], "document"), model)
    with postgres.connect() as connection:
        assert connection.execute(text("SELECT title FROM rag_chunks WHERE id = :id"), {"id": chunk_id}).scalar() == "제목을 바꿨습니다"
    assert rag_store.status()["chunks"] == total                       # 같은 ID 는 새 행을 만들지 않고 고친다
    rag_store.delete([chunk_id])
    assert rag_store.status()["chunks"] == total - 1 and chunk_id not in rag_store.existing()
    assert rag_index.sync()["embedded"] == 1                           # 다시 색인하면 빠진 청크만 채운다
