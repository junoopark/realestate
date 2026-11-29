"""RAG 청크 저장소 — 청크와 임베딩을 DB 에 두고, 질문 벡터와 가까운 청크를 찾는다.

검색 방식은 두 가지이고 mode() 가 지금 어느 쪽인지 알려 준다.
- "pgvector": PostgreSQL 에 pgvector 확장이 있을 때. embedding 열이 vector(768) 이고, SQL 의 코사인 거리 연산자 <=> 로 찾는다
  (수업 5주차와 같은 방식).
- "python": 로컬 SQLite, 또는 pgvector 를 켤 수 없는 PostgreSQL. embedding 을 글자로 저장하고 numpy 로 코사인 유사도를 계산한다.
  청크가 수백 개일 때는 이 방식도 충분히 빠르다.
답변 코드는 방식을 몰라도 된다: search() 는 두 경우 모두 같은 모양(유사도가 높은 순)으로 돌려준다.
"""

import json
import logging

import numpy as np
from sqlalchemy import text

from app.db.session import get_engine
from app.services.content_store import utc_now
from app.services.llm import EMBED_DIM

logger = logging.getLogger(__name__)

FIELDS = ("id", "doc_id", "kind", "title", "agency", "published_at", "source_url", "source_name", "text")
DDL = """
CREATE TABLE IF NOT EXISTS rag_chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    agency TEXT,
    published_at TEXT,
    source_url TEXT,
    source_name TEXT,
    text TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding {embedding} NOT NULL,
    updated_at TEXT NOT NULL
)"""
_modes: dict[int, tuple[str, str | None]] = {}       # 엔진별 (검색 방식, pgvector 가 설치된 스키마)
_loaded: dict[tuple, tuple[list[dict], np.ndarray]] = {}  # python 방식: (엔진, 모델, 판) → 청크와 정규화한 행렬


def _vector_schema(connection) -> str | None:
    """pgvector 가 설치된 스키마. Supabase 는 extensions 스키마에 설치한다. 없으면 None."""
    return connection.execute(text(
        "SELECT n.nspname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace WHERE t.typname = 'vector'")).scalar()


def _vector_type(schema: str) -> str:
    return f'"{schema}".vector'


def _distance(schema: str) -> str:
    """임베딩 열과 질문 벡터의 코사인 거리. 타입과 연산자에 스키마를 붙인다.

    스키마 없이 `embedding <=> …` 라고 쓰면, 확장이 extensions 스키마에 있고 접속의 search_path 에 그 스키마가 없을 때
    'operator does not exist' 오류가 난다 (2026-11-29, 로컬 PostgreSQL 에 Supabase 와 같은 구성을 만들어 확인).
    """
    return f'embedding OPERATOR("{schema}".<=>) CAST(:query AS {_vector_type(schema)})'


def ensure_schema() -> str:
    """테이블을 준비하고 검색 방식을 돌려준다. 서버 시작 때와 색인 전에 부른다."""
    engine = get_engine()
    _modes.pop(id(engine), None)
    if engine.dialect.name != "postgresql":
        with engine.begin() as connection:
            connection.execute(text(DDL.format(embedding="TEXT")))
        return mode()
    with engine.connect() as connection:
        schema = _vector_schema(connection)
    if schema is None:
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                schema = _vector_schema(connection)
        except Exception:
            # 확장이 없거나 만들 권한이 없는 DB: 글자로 저장하고 파이썬으로 계산한다. 기능은 같고 SQL 검색만 쓰지 못한다.
            logger.warning("pgvector 확장을 켤 수 없어 임베딩을 글자로 저장합니다.")
    with engine.begin() as connection:
        connection.execute(text(DDL.format(embedding=f"{_vector_type(schema)}({EMBED_DIM})" if schema else "TEXT")))
        # 화면은 FastAPI 만 거친다. Supabase 의 익명 REST 로는 이 테이블을 읽지 못하게 한다(다른 테이블과 같은 규칙).
        connection.execute(text("ALTER TABLE rag_chunks ENABLE ROW LEVEL SECURITY"))
    return mode()


def _mode() -> tuple[str, str | None]:
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        return "python", None
    if id(engine) not in _modes:
        with engine.connect() as connection:
            stored = connection.execute(text(
                "SELECT udt_name FROM information_schema.columns WHERE table_name = 'rag_chunks' AND column_name = 'embedding'")).scalar()
            _modes[id(engine)] = ("pgvector", _vector_schema(connection)) if stored == "vector" else ("python", None)
    return _modes[id(engine)]


def mode() -> str:
    return _mode()[0]


def _literal(vector) -> str:
    """[0.012,-0.034,…] — pgvector 의 입력 형식이자 JSON 배열이다."""
    return "[" + ",".join(f"{float(value):.7g}" for value in vector) + "]"


def existing() -> dict[str, tuple[str, str]]:
    """청크 ID → (내용 해시, 임베딩 모델). 바뀐 청크만 다시 임베딩하기 위한 비교 기준."""
    with get_engine().connect() as connection:
        rows = connection.execute(text("SELECT id, content_hash, embedding_model FROM rag_chunks")).all()
    return {row[0]: (row[1], row[2]) for row in rows}


def upsert(chunks: list[dict], vectors: list[list[float]], model: str) -> None:
    if not chunks:
        return
    kind, schema = _mode()
    value = f"CAST(:embedding AS {_vector_type(schema)})" if kind == "pgvector" else ":embedding"
    columns = FIELDS + ("content_hash", "embedding_model")
    statement = text(
        f"INSERT INTO rag_chunks ({', '.join(columns)}, embedding, updated_at) "
        f"VALUES ({', '.join(':' + name for name in columns)}, {value}, :updated_at) "
        f"ON CONFLICT (id) DO UPDATE SET {', '.join(f'{name} = excluded.{name}' for name in columns[1:])}, "
        "embedding = excluded.embedding, updated_at = excluded.updated_at")
    now = utc_now()
    rows = [{**{name: chunk.get(name) for name in FIELDS}, "content_hash": chunk["content_hash"], "embedding_model": model,
             "embedding": _literal(vector_values), "updated_at": now} for chunk, vector_values in zip(chunks, vectors)]
    with get_engine().begin() as connection:
        connection.execute(statement, rows)


def delete(ids) -> None:
    ids = list(ids)
    if not ids:
        return
    with get_engine().begin() as connection:
        connection.execute(text("DELETE FROM rag_chunks WHERE id = :id"), [{"id": chunk_id} for chunk_id in ids])


def status() -> dict:
    with get_engine().connect() as connection:
        rows = connection.execute(text("SELECT kind, embedding_model, COUNT(*), MAX(updated_at) FROM rag_chunks GROUP BY kind, embedding_model")).all()
    updated = [row[3] for row in rows if row[3]]
    return {"mode": mode(), "chunks": sum(row[2] for row in rows), "by_kind": {row[0]: row[2] for row in rows},
            "embedding_models": sorted({row[1] for row in rows}), "updated_at": max(updated) if updated else None}


def version(model: str) -> str:
    """색인이 바뀌면 달라지는 값. 저장해 둔 답과 메모리에 올린 행렬을 언제 버릴지 정한다."""
    with get_engine().connect() as connection:
        row = connection.execute(text("SELECT COUNT(*), MAX(updated_at) FROM rag_chunks WHERE embedding_model = :model"), {"model": model}).one()
    return f"{row[0]}:{row[1]}"


def _matrix(model: str) -> tuple[list[dict], np.ndarray]:
    key = (id(get_engine()), model, version(model))
    if key not in _loaded:
        with get_engine().connect() as connection:
            rows = connection.execute(text(f"SELECT {', '.join(FIELDS)}, embedding FROM rag_chunks WHERE embedding_model = :model"),
                                      {"model": model}).mappings().all()
        chunks = [{name: row[name] for name in FIELDS} for row in rows]
        _loaded.clear()  # 색인 한 판만 메모리에 둔다
        if not rows:     # 아직 색인하지 않았거나 그 모델로 만든 임베딩이 없다
            _loaded[key] = ([], np.zeros((0, 0), dtype="float32"))
            return _loaded[key]
        matrix = np.asarray([json.loads(row["embedding"]) for row in rows], dtype="float32")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        _loaded[key] = (chunks, matrix / np.where(norms == 0, 1, norms))
    return _loaded[key]


def search(query: list[float], top_k: int, model: str) -> list[dict]:
    """질문 벡터와 가까운 청크를 유사도(1 = 같은 방향)가 높은 순으로 돌려준다."""
    kind, schema = _mode()
    if kind == "pgvector":
        distance = _distance(schema)   # embedding <=> 질문 벡터 (코사인 거리 = 1 - 유사도)
        statement = text(
            f"SELECT {', '.join(FIELDS)}, 1 - ({distance}) AS score FROM rag_chunks "
            f"WHERE embedding_model = :model ORDER BY {distance} LIMIT :top_k")
        with get_engine().connect() as connection:
            rows = connection.execute(statement, {"query": _literal(query), "model": model, "top_k": top_k}).mappings().all()
        return [{**{name: row[name] for name in FIELDS}, "score": float(row["score"])} for row in rows]
    chunks, matrix = _matrix(model)
    if not chunks:
        return []
    direction = np.asarray(query, dtype="float32")
    scores = matrix @ (direction / (np.linalg.norm(direction) or 1.0))
    return [{**chunks[index], "score": float(scores[index])} for index in np.argsort(scores)[::-1][:top_k]]


def containing(query: list[float], terms: list[str], model: str, limit: int = 12) -> list[dict]:
    """낱말이 제목이나 본문에 그대로 들어 있는 청크와 그 유사도. 벡터 검색이 헷갈리는 정확한 이름(8·13 과 9·13)을 보완한다.

    terms 는 부르는 쪽이 숫자·영문자·가운뎃점으로만 만든다(LIKE 의 %, _ 가 들어올 수 없다).
    """
    terms = [term for term in terms if term][:4]
    if not terms:
        return []
    kind, schema = _mode()
    if kind == "pgvector":
        distance = _distance(schema)
        where = " OR ".join(f"title LIKE :term{index} OR text LIKE :term{index}" for index in range(len(terms)))
        statement = text(
            f"SELECT {', '.join(FIELDS)}, 1 - ({distance}) AS score FROM rag_chunks "
            f"WHERE embedding_model = :model AND ({where}) ORDER BY {distance} LIMIT :limit")
        values = {"query": _literal(query), "model": model, "limit": limit, **{f"term{index}": f"%{term}%" for index, term in enumerate(terms)}}
        with get_engine().connect() as connection:
            rows = connection.execute(statement, values).mappings().all()
        return [{**{name: row[name] for name in FIELDS}, "score": float(row["score"])} for row in rows]
    chunks, matrix = _matrix(model)
    if not chunks:
        return []
    direction = np.asarray(query, dtype="float32")
    scores = matrix @ (direction / (np.linalg.norm(direction) or 1.0))
    picked = [index for index, chunk in enumerate(chunks) if any(term in chunk["title"] or term in chunk["text"] for term in terms)]
    picked.sort(key=lambda index: -scores[index])
    return [{**chunks[index], "score": float(scores[index])} for index in picked[:limit]]
