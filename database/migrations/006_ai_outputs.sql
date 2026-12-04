-- 검증을 통과한 AI 문장의 보관 테이블. 앱이 시작할 때 같은 ORM 테이블과 RLS 를 자동으로 준비한다(backend/app/services/content_store.py 의 initialize_storage).
-- 이 파일은 Supabase SQL Editor 에서 직접 준비하거나 구조를 확인할 때 쓴다.
--
-- 무엇을 넣는가: 지역 브리핑 · 지역 검토 보고서 요약 · 정책 브리핑 · 시장 특이점 요약 가운데 '검증을 통과한 AI 문장'만 넣는다.
--   규칙으로 만든 대체 문장은 넣지 않는다(다음 요청에서 모델을 다시 시도하도록).
-- 무엇을 넣지 않는가: 사용자의 질문, 로그인 정보, 접속 정보. 챗봇(/ai/ask)의 답은 여기에 보관하지 않는다.
--
-- key   = '종류:대상:자료 지문:모델:프롬프트 판'   예) report:세종:4f54df3a63ac:gemini-3.5-flash-lite:v3 (지문은 12자)
-- scope = '종류:대상'                              예) report:세종
-- 자료(지표·원장)가 바뀌면 지문이 달라져 새 줄을 쓰고, 같은 scope 의 옛 줄은 지운다. 그래서 줄 수는 '종류 × 대상' 수를 넘지 않는다.
CREATE TABLE IF NOT EXISTS ai_outputs (
    key VARCHAR(160) PRIMARY KEY,
    scope VARCHAR(80) NOT NULL,
    payload JSON NOT NULL,                  -- 문장, 근거 번호, 시도 횟수, 모델, 토큰 수, 만든 시각
    created_at VARCHAR(40) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_outputs_scope ON ai_outputs(scope);

-- 화면은 FastAPI 만 거친다. Supabase 의 익명 REST 로는 읽지 못하게 한다(다른 테이블과 같은 규칙).
ALTER TABLE ai_outputs ENABLE ROW LEVEL SECURITY;

-- 비우는 방법(모든 문장을 다시 쓰게 하려면):  DELETE FROM ai_outputs;
-- 그 뒤 scripts/warm_ai.py 를 한 번 실행하면 다시 채워진다.
