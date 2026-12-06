"""테이블 정의 — 정량 지표(indicator_*)와 정성 자료(content_*·policy_*). 대응 SQL 은 database/schema.sql."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


# ── 정량 지표: 외부 Open API(R-ONE·ECOS·KOSIS) → DB 캐시 → /indicators ──

class IndicatorVariable(Base):
    """레지스트리(services/indicator_registry.py)의 변수 1개 = 1행. 앱 시작 시 레지스트리와 동기화."""
    __tablename__ = "indicator_variables"
    id: Mapped[str] = mapped_column(String(10), primary_key=True)          # V002
    label: Mapped[str] = mapped_column(Text)
    driver: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(10))                        # R-ONE · ECOS · KOSIS
    source_ref: Mapped[str] = mapped_column(Text)                          # 'R-ONE A_2024_00045'
    freq: Mapped[str] = mapped_column(String(2))                           # M · Q · A
    scope: Mapped[str] = mapped_column(String(10))                         # sido · nation
    unit: Mapped[str] = mapped_column(String(20), default="")
    release: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    item_name: Mapped[str | None] = mapped_column(Text)                    # 실제로 받은 항목명 (R-ONE ITM_NM 등)
    first_period: Mapped[str | None] = mapped_column(String(10))
    last_period: Mapped[str | None] = mapped_column(String(10))            # DB 에 있는 가장 최근 시점
    last_fetched_at: Mapped[str | None] = mapped_column(String(40))        # 마지막 성공 수집 시각(UTC)
    last_status: Mapped[str] = mapped_column(String(20), default="never")  # never · ok · error
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String(40))


class IndicatorObservation(Base):
    """관측값 1개 = 1행. (변수, 지역, 시점) 이 기본키라 재수집해도 중복이 쌓이지 않는다 (UPSERT)."""
    __tablename__ = "indicator_observations"
    variable_id: Mapped[str] = mapped_column(ForeignKey("indicator_variables.id"), primary_key=True)
    region: Mapped[str] = mapped_column(String(30), primary_key=True)      # 서울 · 부산 … · 전국
    period: Mapped[str] = mapped_column(String(10), primary_key=True)      # 2026-08 · 2026-Q1 · 2026
    value: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (Index("ix_indicator_observations_variable_period", "variable_id", "period"),)


class IndicatorFetchLog(Base):
    """수집 1회 = 1행. /indicators/status 와 발표용 '캐시 효과' 근거(소요 시간·행 수)."""
    __tablename__ = "indicator_fetch_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    variable_id: Mapped[str] = mapped_column(ForeignKey("indicator_variables.id"), index=True)
    started_at: Mapped[str] = mapped_column(String(40))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20))                        # ok · error · skipped
    trigger: Mapped[str] = mapped_column(String(20))                       # cli · admin · lazy · background
    rows_received: Mapped[int] = mapped_column(Integer, default=0)
    rows_upserted: Mapped[int] = mapped_column(Integer, default=0)
    last_period: Mapped[str | None] = mapped_column(String(10))
    error: Mapped[str | None] = mapped_column(Text)


# ── 지표 기본 패널: 전처리본(DFMBA, 51개 변수·106개 계열)을 DB 에 적재 → 화면의 단일 데이터 출처 ──
# Open API 로 받는 변수(indicator_observations)는 같은 (변수, 지역 단위) 계열을 /indicators/bundle 에서 덮어쓴다.

class IndicatorSeries(Base):
    """계열 1개 = 1행. 한 변수가 지역 단위(sido·gu·seoul·nation)와 세부 항목별로 여러 계열을 가질 수 있다."""
    __tablename__ = "indicator_series"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)          # '{scope}:{column}' 예: 'sido:Y_V001_월세통합가격지수(구지수연결)'
    var_id: Mapped[str] = mapped_column(String(10), index=True)            # V001 (데이터사전 drivers.json 의 변수 ID)
    scope: Mapped[str] = mapped_column(String(10))                         # sido · gu · seoul · nation
    column_name: Mapped[str] = mapped_column(Text)                         # 전처리본 원자료 열 이름
    label: Mapped[str] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(30), default="")
    freq: Mapped[str] = mapped_column(String(2))                           # M · Q · H · A
    periods: Mapped[list] = mapped_column(JSON)                            # 시점 목록 (값 배열의 순서)
    source: Mapped[str] = mapped_column(Text, default="")                  # 'R-ONE A_2024_00054'
    method: Mapped[str] = mapped_column(Text, default="")                  # 보완·연결 방법
    release: Mapped[str] = mapped_column(Text, default="")                 # 공표 시기
    filled: Mapped[int | None] = mapped_column(Integer)                    # 보완한 칸 수
    provisional_from: Mapped[str | None] = mapped_column(String(10))       # 이 시점부터 잠정값
    sort_order: Mapped[int] = mapped_column(Integer, default=0)            # 원본 파일의 순서
    dataset: Mapped[str] = mapped_column(Text, default="")                 # 적재한 원본 (전처리본 생성 정보)
    loaded_at: Mapped[str] = mapped_column(String(40))


class IndicatorSeriesValue(Base):
    """값 1개 = 1행. (계열, 지역, 시점) 이 기본키. 빈칸(null)은 저장하지 않는다."""
    __tablename__ = "indicator_series_values"
    series_id: Mapped[str] = mapped_column(ForeignKey("indicator_series.id", ondelete="CASCADE"), primary_key=True)
    region: Mapped[str] = mapped_column(String(30), primary_key=True)      # 서울 … · 강남구 · 전국
    period: Mapped[str] = mapped_column(String(10), primary_key=True)
    value: Mapped[float] = mapped_column(Float)


class RtmsProgress(Base):
    """국토부 실거래(V006 전월세·V007 매매) 수집 진행 기록 겸 시군구·월별 건수. (유형, 시군구, 계약월) 이 기본키.

    거래 건별 원자료(1GB 이상)는 저장하지 않고 건수만 둔다. 최근 몇 달만 다시 받으므로 행은 수천 개 수준이다.
    시도 값 = 그 시도 시군구를 모두 받은 달만 합계(services/rtms.py). 이 표는 수집기만 쓰고 화면은 패널 계열을 읽는다."""
    __tablename__ = "rtms_progress"
    kind: Mapped[str] = mapped_column(String(12), primary_key=True)        # apt_rent · apt_trade
    lawd_cd: Mapped[str] = mapped_column(String(5), primary_key=True)      # 시군구 코드 (sgg_codes.py)
    deal_ym: Mapped[str] = mapped_column(String(6), primary_key=True)      # 계약년월 YYYYMM
    count_all: Mapped[int] = mapped_column(Integer, default=0)             # 전월세 전체 · 매매(해제 제외)
    count_monthly: Mapped[int] = mapped_column(Integer, default=0)         # 전월세 중 월세(보증부 포함, 월세액 > 0)
    count_jeonse: Mapped[int] = mapped_column(Integer, default=0)          # 전월세 중 전세(월세액 0)
    count_canceled: Mapped[int] = mapped_column(Integer, default=0)        # 매매 중 해제(cdealType='O') — 참고용
    calls: Mapped[int] = mapped_column(Integer, default=1)                 # 이번 조회에 쓴 호출 수(페이지 수)
    first_fetched_at: Mapped[str] = mapped_column(String(40))
    fetched_at: Mapped[str] = mapped_column(String(40))                    # 마지막 조회 시각(UTC)


# ── 정성 자료: 검토한 JSON 스냅샷과 정책 수집 ──


class ContentSnapshot(Base):
    __tablename__ = "content_snapshots"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    content: Mapped[dict] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[str] = mapped_column(String(40))


class PolicySourceState(Base):
    __tablename__ = "policy_source_states"
    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    last_checked_at: Mapped[str | None] = mapped_column(String(40))
    last_success_at: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="never_collected")
    error: Mapped[str | None] = mapped_column(Text)
    item_count: Mapped[int] = mapped_column(Integer, default=0)


class PolicyDocument(Base):
    __tablename__ = "policy_documents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(50), index=True)
    source_url: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    agency: Mapped[str] = mapped_column(String(100))
    published_at: Mapped[str | None] = mapped_column(String(40), index=True)
    summary: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    matched_keywords: Mapped[list] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[str] = mapped_column(String(40))
    last_seen_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    revision: Mapped[int] = mapped_column(Integer, default=1)


class PolicyDocumentVersion(Base):
    __tablename__ = "policy_document_versions"
    __table_args__ = (UniqueConstraint("document_id", "revision"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict] = mapped_column(JSON)
    observed_at: Mapped[str] = mapped_column(String(40))


class PolicyBrief(Base):
    """자동 정책 요약. 검토한 JSON과 별도 보관하여 재배포 시에도 유지한다."""
    __tablename__ = "policy_briefs"
    document_id: Mapped[str] = mapped_column(ForeignKey("policy_documents.id", ondelete="CASCADE"), primary_key=True)
    document_hash: Mapped[str] = mapped_column(String(64), default="")
    algorithm_version: Mapped[str] = mapped_column(String(20), default="")
    content: Mapped[dict | None] = mapped_column(JSON)
    body_hash: Mapped[str | None] = mapped_column(String(64))
    last_attempt_at: Mapped[str] = mapped_column(String(40))
    last_success_at: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)


class UsageEvent(Base):
    """익명 탭 방문의 관심 신호. 사용자·IP·UA 없이 서버가 검증한 대상만 저장한다."""
    __tablename__ = "usage_events"
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36))
    event: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(100))
    page: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(String(10), default="")
    agency: Mapped[str] = mapped_column(String(100), default="")
    source_url: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("session_id", "event", "target", name="uq_usage_session_event_target"),
        Index("ix_usage_events_time", "occurred_at"),
        Index("ix_usage_events_event_target_time", "event", "target", "occurred_at"),
    )


# ── AI 기능: 검증을 통과한 문장 보관 ──


class AiOutput(Base):
    """검증을 통과한 AI 문장. 같은 자료에는 모델을 다시 부르지 않고 이 값을 돌려준다 (서버가 재시작돼도 남는다).

    key 는 '종류:대상:자료 지문', scope 는 '종류:대상'이다. 자료가 바뀌면 지문이 달라져 새로 쓰고, 같은 scope 의 옛 줄은 지운다.
    사용자의 질문이나 개인정보는 여기에 넣지 않는다.
    """
    __tablename__ = "ai_outputs"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))


# ── 연구 모형 예측: GitHub Actions 가 model/ 로 학습·예측해 올린 결과 (database/migrations/007_forecast_research.sql) ──


class ForecastRun(Base):
    """연구 모형 실행 1회 = 1행. 화면은 status='active' 인 1건만 읽는다. 같은 (모형 판, 입력표 지문)은 다시 쓰지 않는다."""
    __tablename__ = "forecast_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(40))                 # dfmba10-e2-w4
    decision_month: Mapped[str] = mapped_column(String(7))                 # 2026-11
    base_period: Mapped[str] = mapped_column(String(7))                    # 2026-10 (마지막 공표 지수)
    input_sha256: Mapped[str] = mapped_column(String(64))                  # 입력표 지문
    code_commit: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), index=True)            # active · superseded
    payload: Mapped[dict] = mapped_column(JSON)                            # 결과 JSON 전체 (khmi-research-forecast/1)
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (UniqueConstraint("model_version", "input_sha256", name="uq_forecast_runs_version_input"),)


class ForecastBacktest(Base):
    """백테스트 1칸 = 1행: 결정월 t 에 h개월 뒤를 예측한 값과 실제. 실행을 지우면 함께 지운다."""
    __tablename__ = "forecast_backtests"
    run_id: Mapped[int] = mapped_column(ForeignKey("forecast_runs.id", ondelete="CASCADE"), primary_key=True)
    h: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    t: Mapped[str] = mapped_column(String(7), primary_key=True)            # 결정월
    region: Mapped[str] = mapped_column(String(10), primary_key=True)
    y: Mapped[float] = mapped_column(Float)                                # 실제 h개월 변화율(%)
    e2: Mapped[float | None] = mapped_column(Float)                        # 공개하는 예측(E2)
    e1: Mapped[float | None] = mapped_column(Float)                        # 트리 3개 평균
    ar: Mapped[float | None] = mapped_column(Float)                        # 비교용 AR(Ridge)
    trend: Mapped[float | None] = mapped_column(Float)                     # 단순추세(h × 직전 1개월 변화)
    p_up: Mapped[float | None] = mapped_column(Float)
    p_down: Mapped[float | None] = mapped_column(Float)
    y_up: Mapped[int] = mapped_column(SmallInteger)                        # 실제 급등(+1% 이상) 1/0
    y_down: Mapped[int] = mapped_column(SmallInteger)                      # 실제 급락(−1% 이하) 1/0
