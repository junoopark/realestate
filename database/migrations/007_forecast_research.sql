-- 연구 모형(DFMBA 10차) 3·6개월 예측 결과. 앱이 시작할 때 같은 ORM 테이블과 RLS 를 자동으로 준비한다(backend/app/services/content_store.py 의 initialize_storage).
-- 이 파일은 Supabase SQL Editor 에서 직접 준비하거나 구조를 확인할 때 쓴다.
--
-- 누가 쓰는가: GitHub Actions(model-forecast.yml)가 model/ 로 학습·예측한 뒤 POST /ai/forecast/research/runs (X-Admin-Token)로 올린다.
-- 화면은 GET /ai/forecast/research 로 active 실행 1건만 읽는다. 학습은 서버에서 하지 않는다.
--
-- 실행 1회 = forecast_runs 1행(결과 JSON 약 25KB) + forecast_backtests 약 2,300행(3개월 1,156 + 6개월 1,105, 결정월이 늘면 조금씩 증가).
-- 같은 입력표 지문(input_sha256)이 다시 오면 새로 쓰지 않는다. 최근 3회만 남기고 지운다(1MB 안팎).
CREATE TABLE IF NOT EXISTS forecast_runs (
    id SERIAL PRIMARY KEY,
    model_version VARCHAR(40) NOT NULL,      -- 'dfmba10-e2-w4' (특성·모형 사양이 바뀌면 올린다)
    decision_month VARCHAR(7) NOT NULL,      -- 2026-11
    base_period VARCHAR(7) NOT NULL,         -- 2026-10 (마지막 공표 지수)
    input_sha256 VARCHAR(64) NOT NULL,       -- 입력표 지문: 같으면 다시 쓰지 않는다
    code_commit VARCHAR(40),
    status VARCHAR(12) NOT NULL,             -- active · superseded
    payload JSON NOT NULL,                   -- 결과 JSON 전체 (khmi-research-forecast/1)
    created_at VARCHAR(40) NOT NULL,
    CONSTRAINT uq_forecast_runs_version_input UNIQUE (model_version, input_sha256)
);
CREATE INDEX IF NOT EXISTS ix_forecast_runs_status ON forecast_runs(status);

-- 지난 예측과 실제(화면의 과거 성적 차트). t = 결정월, y = 실제 h개월 변화율(%), y_up·y_down = 실제 급등·급락(±1%) 여부
CREATE TABLE IF NOT EXISTS forecast_backtests (
    run_id INTEGER REFERENCES forecast_runs(id) ON DELETE CASCADE,
    h SMALLINT,
    t VARCHAR(7),
    region VARCHAR(10),
    y REAL NOT NULL,
    e2 REAL, e1 REAL, ar REAL, trend REAL,
    p_up REAL, p_down REAL,
    y_up SMALLINT NOT NULL, y_down SMALLINT NOT NULL,
    PRIMARY KEY (run_id, h, t, region)
);

-- 화면은 FastAPI 만 거친다. Supabase 의 익명 REST 로는 읽지 못하게 한다(다른 테이블과 같은 규칙).
ALTER TABLE forecast_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE forecast_backtests ENABLE ROW LEVEL SECURITY;

-- 결과를 내리려면(화면에서 연구 모형 전망을 감추려면):  UPDATE forecast_runs SET status = 'superseded';
