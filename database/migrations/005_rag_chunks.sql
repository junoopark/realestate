-- AI 챗봇(RAG)의 검색 테이블. 앱이 시작할 때 같은 테이블을 자동으로 준비한다(backend/app/services/rag_store.py 의 ensure_schema).
-- 이 파일은 Supabase SQL Editor 에서 직접 준비하거나 구조를 확인할 때 쓴다.
--
-- 1) pgvector 확장. Supabase 는 extensions 스키마에 설치한다. 대시보드의 Database > Extensions 에서 vector 를 켜도 된다.
--    앱은 시작할 때 CREATE EXTENSION IF NOT EXISTS vector 를 시도하고, 권한이 없어 실패하면 embedding 을 TEXT 로 만들어
--    서버가 코사인 유사도를 계산한다(GET /ai/rag/status 의 mode 가 "python"). 확장을 나중에 켰다면 이 테이블을 지우고
--    서버를 다시 시작한 뒤 색인(POST /ai/rag/sync 또는 scripts/sync_rag.py)을 다시 실행한다.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- 2) 청크 테이블. 임베딩은 gemini-embedding-2 의 768차원이다(기본 3,072차원 대신 768차원을 요청한다).
CREATE TABLE IF NOT EXISTS rag_chunks (
    id TEXT PRIMARY KEY,                    -- 예: policy:molit-20261001-...#summary · history:housing-20251015 · term:ltv
    doc_id TEXT NOT NULL,                   -- 청크가 속한 문서
    kind TEXT NOT NULL,                     -- policy · history · era · term · guide
    title TEXT NOT NULL,
    agency TEXT,
    published_at TEXT,                      -- 발표일(또는 시행일) 'YYYY-MM-DD'
    source_url TEXT,                        -- 공식 원문 주소
    source_name TEXT,
    text TEXT NOT NULL,                     -- 모델에 근거로 보내는 글
    content_hash TEXT NOT NULL,             -- 내용이 바뀐 청크만 다시 임베딩하기 위한 값
    embedding_model TEXT NOT NULL,
    embedding extensions.vector(768) NOT NULL,
    updated_at TEXT NOT NULL
);

-- 3) 화면은 FastAPI 만 거친다. Supabase 의 익명 REST 로는 읽지 못하게 한다(다른 테이블과 같은 규칙).
ALTER TABLE rag_chunks ENABLE ROW LEVEL SECURITY;

-- 검색은 코사인 거리 연산자 <=> 로 한다 (1 - 거리 = 유사도):
--   SELECT id, title, 1 - (embedding <=> '[0.01, -0.02, …]'::extensions.vector) AS score
--   FROM rag_chunks WHERE embedding_model = 'gemini-embedding-2'
--   ORDER BY embedding <=> '[0.01, -0.02, …]'::extensions.vector LIMIT 5;
-- 위 문장은 search_path 에 extensions 가 들어 있는 접속(Supabase SQL Editor)에서 그대로 실행된다.
-- search_path 에 없으면 '<=>' 를 찾지 못하므로, 서버 코드는 연산자에도 스키마를 붙인다:
--   embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector)
-- 청크가 수백 개라 인덱스 없이 전부 비교해도 충분히 빠르다(로컬 PostgreSQL 에서 검색 한 번에 약 6ms).
-- 수만 개로 늘면 HNSW 인덱스를 만든다:
--   CREATE INDEX IF NOT EXISTS ix_rag_chunks_embedding ON rag_chunks USING hnsw (embedding extensions.vector_cosine_ops);
