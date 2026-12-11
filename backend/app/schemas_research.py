"""연구 모형(DFMBA 10차) 3·6개월 예측의 모양 (Pydantic). 올릴 때(POST …/runs) 검사하고, 내줄 때 Swagger 설명이 된다.

결과 JSON 은 model/predict.py 의 'khmi-research-forecast/1' 이다. 모형 쪽에서 칸이 늘면 이 파일도 함께 고친다.
변화율·오차의 단위는 h개월 변화율의 퍼센트포인트(%p), 확률은 0~1 이다.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"
SCHEMA = "khmi-research-forecast/1"


class ResearchSourceOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    input: str = Field(description="입력 자료: 'indicators/bundle?set=all'(서비스 지표 패널) 또는 입력표 CSV 이름")
    bundle_generated: str | None = Field(default=None, description="읽은 지표 번들을 만든 시각(UTC)")
    repo: str | None = None
    commit: str | None = Field(default=None, description="모형 코드 커밋")
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="입력표 지문. 같으면 같은 결과라 다시 올리지 않는다")
    quick: bool = Field(description="점검용(나무 100개) 실행인지. true 이면 올릴 수 없다")
    gj_split: dict[str, dict] | None = Field(default=None, description="광주·전남 통합값을 비중으로 나눈 변수: {변수: {share_gwangju, months}}")


class ResearchModelInfoOut(BaseModel):
    name: str = Field(description="E2")
    spec: str
    window_years: int = Field(description="학습창(년): 결정월마다 정답이 확정된 직전 몇 년으로 다시 학습하는지")
    n_features: int
    features: list[str] = Field(description="설명변수 열 이름(features.csv 순서)")
    policy_features: bool = Field(description="정책기조 변수를 넣었는지 (아직 false)")
    baseline: str
    event_threshold_pct: dict[str, float] = Field(description="급등·급락 기준 h개월 변화율(%): {up: 1, down: -1}")
    research: str = Field(description="원 연구와 커밋")


class ResearchRulesOut(BaseModel):
    publish: str
    band: str
    alert: str


class ResearchCarriedOut(BaseModel):
    feature: str
    months: int = Field(description="몇 달 전 값을 그대로 썼는지 (최대 3)")


class ResearchRegionBacktestOut(BaseModel):
    n: int = Field(description="이 지역에서 비교한 결정월 수")
    mae: float | None = Field(default=None, description="E2 평균 절대 오차(%p)")
    baseline_mae: float | None = Field(default=None, description="직전 값 유지(변화 0)의 오차")
    ar_mae: float | None = Field(default=None, description="비교용 AR(Ridge)의 오차")
    skill: float | None = Field(default=None, description="1 − mae ÷ baseline_mae. 0보다 커야 공개")
    skill_vs_ar: float | None = None
    coverage80: float | None = Field(default=None, description="80% 범위 안에 실제가 든 비율. 그때까지 알려진 오차만으로 범위를 만들어 잰 표본 외 값")
    coverage_n: int = Field(default=0, description="적중률을 잰 결정월 수")


class ResearchModelsOut(BaseModel):
    e1: float | None = Field(default=None, description="RF·ET·XGB 평균 변화율(%)")
    trend: float | None = Field(default=None, description="단순추세 h × 직전 1개월 변화(%)")
    ar: float | None = None
    rf: float | None = None
    et: float | None = None
    xgb: float | None = None


class ResearchHorizonOut(BaseModel):
    h: int = Field(ge=1, le=12, description="예측 기간(개월)")
    target_period: str = Field(pattern=MONTH, description="예측 대상 달(마지막 공표 지수 달 + h)")
    published: bool = Field(description="공개하는지. false 이면 변화율·범위·확률·경보가 null 이고 reason 에 이유가 있다")
    reason: str | None = None
    change_pct: float | None = Field(default=None, description="마지막 공표 지수 대비 h개월 뒤 예측 변화율(%)")
    lo_pct: float | None = Field(default=None, description="80% 범위 아래 끝(%)")
    hi_pct: float | None = Field(default=None, description="80% 범위 위 끝(%)")
    point: float | None = Field(default=None, description="h개월 뒤 예측 지수")
    lo: float | None = None
    hi: float | None = None
    p_up: float | None = Field(default=None, description="급등(+1% 이상) 확률")
    p_down: float | None = Field(default=None, description="급락(−1% 이하) 확률")
    alert: Literal["up", "mid", "down"] | None = Field(default=None, description="확률 0.5 이상이면 up · down, 아니면 mid")
    backtest: ResearchRegionBacktestOut
    models: ResearchModelsOut | None = Field(default=None, description="참고: 개별 모형 변화율(%). 공개 지역만")


class ResearchRegionOut(BaseModel):
    region: str
    now: float | None = Field(default=None, description="마지막 공표 지수(base_period)")
    horizons: list[ResearchHorizonOut]


class ResearchNationOut(ResearchRegionOut):
    """전국: 따로 학습하지 않고 17개 시도 예측 변화율을 가중합한 값. 급등·급락 확률은 없다(p_up · p_down · alert 가 null)."""
    weights: dict[str, float] = Field(default_factory=dict, description="시도별 가중치(합 1). 시도·전국 지수의 최근 월간 변화로 추정")
    weights_period: str | None = Field(default=None, description="가중치를 추정한 기간")


class ResearchPooledOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str | None = Field(default=None, alias="from", description="백테스트 첫 결정월")
    to: str | None = Field(default=None, description="정답이 확정된 마지막 결정월")
    n: int = Field(description="비교한 칸 수(지역 × 결정월)")
    mae: dict[str, float | None] = Field(description="모형별 오차(%p): baseline · ar · trend · e1 · e2")
    skill: float | None = None
    skill_vs_ar: float | None = None
    events: dict[str, dict[str, float | int | None]] = Field(description="급등·급락 사건 비율과 확률 성적(PR-AUC · Brier)")


class ResearchAlertCountOut(BaseModel):
    flagged: int = Field(description="경보를 낸 칸 수")
    happened: int = Field(description="실제로 일어난 칸 수")
    right: int = Field(description="경보를 냈고 실제로 일어난 칸 수")


class ResearchTrainOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    rows: int = Field(description="최신 예측의 학습 행 수")
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None
    fallback: dict[str, bool] = Field(default_factory=dict, description="급등·급락 사건이 너무 적어 확률을 AR(Logit)로 대신했는지")


class ResearchSummaryOut(BaseModel):
    target_period: str = Field(pattern=MONTH)
    published: int = Field(description="공개 지역 수")
    withheld: list[str] = Field(description="보류 지역")
    up: list[str] = Field(description="급등 경보 지역")
    down: list[str] = Field(description="급락 경보 지역")
    backtest: ResearchPooledOut
    alert_record: dict[str, ResearchAlertCountOut] = Field(description="공개 지역 백테스트의 경보 적중 기록")
    train: ResearchTrainOut


class ResearchDriverGroupOut(BaseModel):
    id: str = Field(max_length=20, description="동인 id (demand · supply · finance · rental · trigger · macro · momentum · region)")
    name: str = Field(max_length=40)


class ResearchDriverPastOut(BaseModel):
    t: list[str] = Field(description="백테스트 결정월")
    target: list[str] = Field(description="변화율이 끝나는 달(결정월 − 1 + h)")
    y: list[float | None] = Field(description="실제 h개월 변화율(%)")
    pred: list[float | None] = Field(description="그때 모형이 낸 예측(E2)")
    base: list[float | None] = Field(description="기준값: 그 달 학습창의 평균 예측")
    c: dict[str, list[float | None]] = Field(description="동인별 기여(%p). 기준값 + 기여의 합 = 예측")
    residual: list[float | None] = Field(description="모형 밖 요인 = 실제 − 예측")


class ResearchDriverForecastOut(BaseModel):
    t: str = Field(pattern=MONTH, description="결정월")
    target: str = Field(pattern=MONTH, description="예측 대상 달")
    pred: float | None
    base: float | None
    c: dict[str, float | None]


class ResearchDriverBlockOut(BaseModel):
    past: ResearchDriverPastOut
    forecast: ResearchDriverForecastOut | None = Field(default=None, description="최신 예측의 분해. 공개하지 않는 예측이면 null")


class ResearchDriversOut(BaseModel):
    method: str
    groups: list[ResearchDriverGroupOut]
    regions: dict[str, dict[str, ResearchDriverBlockOut]] = Field(description="지역(17개 시도 · 전국) → 예측 기간('3'·'6') → 분해")


class ResearchDriversRegionOut(BaseModel):
    """GET /ai/forecast/research/drivers: 한 지역의 동인별 기여."""
    model_config = ConfigDict(protected_namespaces=())
    decision_month: str
    base_period: str
    model_version: str
    method: str
    groups: list[ResearchDriverGroupOut]
    region: str
    horizons: dict[str, ResearchDriverBlockOut]


class ResearchForecastOut(BaseModel):
    model_config = ConfigDict(extra="allow", protected_namespaces=())
    schema_: Literal["khmi-research-forecast/1"] = Field(alias="schema")
    model_version: str = Field(max_length=40, description="모형 판. 특성·모형 사양이 바뀌면 올린다")
    generated_at: str
    source: ResearchSourceOut
    target: str
    label: str
    decision_month: str = Field(pattern=MONTH, description="결정월: 이 달 초에 알 수 있던 자료로 예측")
    base_period: str = Field(pattern=MONTH, description="마지막 공표 지수 달(결정월 − 1)")
    horizons: list[int] = Field(min_length=1)
    model: ResearchModelInfoOut
    rules: ResearchRulesOut
    carried_features: list[ResearchCarriedOut] = Field(description="아직 공표되지 않아 최근 값으로 채운 설명변수")
    missing_features: list[str] = Field(default_factory=list, description="일부 지역이 비어 학습창 중앙값으로 채운 설명변수")
    regions: list[ResearchRegionOut]
    nation: ResearchNationOut | None = Field(default=None, description="전국 예측(17개 시도 예측의 가중합). 전국 지수가 없던 실행에는 없다")
    summary: dict[str, ResearchSummaryOut] = Field(description="예측 기간(문자열 '3'·'6')별 요약")
    notes: list[str]
    drivers: ResearchDriversOut | None = Field(default=None, description="동인별 기여(Shapley 값). /forecast/research 에는 싣지 않고 /forecast/research/drivers 로 낸다")


class ResearchBacktestRowIn(BaseModel):
    """model.run 이 쓰는 backtest_h{h}.csv 한 줄. 다른 열(zero · rf · et · xgb …)은 받되 저장하지 않는다."""
    h: int = Field(ge=1, le=12)
    t: str = Field(pattern=MONTH, description="결정월")
    region: str = Field(max_length=10)
    y: float = Field(description="실제 h개월 변화율(%)")
    e2: float | None = None
    e1: float | None = None
    ar: float | None = None
    trend: float | None = None
    p_up: float | None = None
    p_down: float | None = None
    y_up: Literal[0, 1]
    y_down: Literal[0, 1]

    @field_validator("y", "e2", "e1", "ar", "trend", "p_up", "p_down", mode="before")
    @classmethod
    def finite_or_none(cls, value):
        """NaN·무한대는 빈칸(null)으로. y 는 빈칸이면 거절된다. 오류 응답에 NaN 이 실리면 JSON 으로 내보내지 못하므로 먼저 바꾼다."""
        return None if isinstance(value, float) and not math.isfinite(value) else value


class ResearchRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: ResearchForecastOut = Field(description="model.run 이 쓴 forecast.json")
    backtests: list[ResearchBacktestRowIn] = Field(max_length=50000, description="backtest_h3.csv · backtest_h6.csv 의 모든 줄")


class ResearchSaveOut(BaseModel):
    status: Literal["created", "unchanged"] = Field(description="created 새로 저장 · unchanged 같은 입력표 지문이 이미 있어 그 실행을 active 로 둠")
    run_id: int
    decision_month: str
    input_sha256: str
    backtest_rows: int
    removed_runs: int = Field(default=0, description="최근 3회만 남기려고 지운 옛 실행 수")


class ResearchMetaOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    active: bool = Field(description="화면에 내는 실행이 있는지")
    run_id: int | None = None
    model_version: str | None = None
    decision_month: str | None = None
    base_period: str | None = None
    input_sha256: str | None = None
    code_commit: str | None = None
    created_at: str | None = None


class ResearchBacktestPointOut(BaseModel):
    t: str = Field(description="결정월")
    region: str
    h: int
    y: float = Field(description="실제 h개월 변화율(%)")
    e2: float | None = Field(default=None, description="그때 모형이 낸 예측(E2)")
    ar: float | None = None
    trend: float | None = None
    p_up: float | None = None
    p_down: float | None = None
    y_up: int
    y_down: int


class ResearchBacktestOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    decision_month: str = Field(description="이 백테스트를 만든 실행의 결정월")
    model_version: str
    rows: list[ResearchBacktestPointOut] = Field(description="결정월 순. 직전 값 유지 예측은 늘 0 이라 싣지 않는다")
