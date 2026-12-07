"""지역 비교 · 시장 특이점 · 지역 검토 보고서의 응답 모양 (Pydantic). Swagger(/docs)의 응답 예시가 여기서 만들어진다."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import BriefSentenceOut, BriefUsageOut, FactOut, RegionSourceOut
from app.schemas_research import ResearchRegionOut


class WrittenOut(BaseModel):
    """AI 가 쓴 문장과 그 검증 결과. source='llm' 이면 검사를 통과한 AI 문장, 'rule' 이면 규칙으로 만든 문장이다."""
    sentences: list[BriefSentenceOut]
    source: Literal["llm", "rule"]
    verified: bool = Field(description="숫자·부호·금지 표현 검사를 통과했는지")
    attempts: int = Field(description="모델을 부른 횟수 (0 = 부르지 않음, 2 = 한 번 다시 요청함)")
    model: str | None = None
    note: str | None = Field(default=None, description="규칙 문장으로 대신한 이유")
    problems: list[str] = []
    usage: BriefUsageOut | None = None
    generated_at: str


# ── 지역 비교 표 ──────────────────────────────────────────────────────────

class TableColumnOut(BaseModel):
    key: str
    label: str
    short: str
    unit: str = ""
    digits: int
    var: str = Field(description="변수 ID (예: V004)")
    kind: str = Field(description="pct 변화율 · diff 차이 · level 수준 · share 비율(%) · count 개수")
    period: str | None = Field(default=None, description="가장 최근 기준 월")
    note: str | None = None


class TableRowOut(BaseModel):
    region: str
    values: dict[str, float | None]
    display: dict[str, str] = Field(description="화면에 그대로 쓰는 표기 (부호·단위 포함)")
    ranks: dict[str, int | None] = Field(description="같은 달 값이 있는 시도 가운데 값이 큰 순서")
    periods: dict[str, str | None]


class TableViewOut(BaseModel):
    id: str
    label: str
    description: str
    columns: list[str]
    reading: list[str] = Field(description="이 관점에서 표를 읽는 방법")


class RegionsTableOut(BaseModel):
    """17개 시도 × 주요 지표. 모두 서버 코드가 지표 API 값으로 계산한다 (LLM 을 부르지 않는다)."""
    period: str | None
    columns: list[TableColumnOut]
    rows: list[TableRowOut]
    views: list[TableViewOut]
    sources: list[RegionSourceOut]
    notes: list[str] = []
    data_fetched_at: str | None = None


# ── 시장 특이점 ───────────────────────────────────────────────────────────

class SeriesOut(BaseModel):
    periods: list[str]
    values: list[float | None]


class SignalOut(BaseModel):
    id: str
    region: str
    key: str
    label: str
    driver: str
    var: str
    period: str
    value: float
    display: str
    z: float = Field(description="지난 값들의 가운데에서 흩어진 정도의 몇 배만큼 떨어져 있는지 (중앙값·MAD 기준)")
    direction: int = Field(description="1 평소보다 높음 · -1 평소보다 낮음")
    level: Literal["strong", "notable"]
    record: str | None = Field(default=None, description="얼마나 드문지 (예: '2017년 이후 가장 높은 수준')")
    percentile: int | None = Field(default=None, description="지난 값 가운데 지금 값 이하인 비율(%)")
    rank: int | None = None
    of: int | None = None
    sentence: str = Field(description="코드가 만든 한 문장 설명")
    history: SeriesOut


class SignalIndicatorOut(BaseModel):
    key: str
    label: str
    short: str
    driver: str
    driver_name: str
    var: str
    unit: str = ""
    digits: int
    kind: str
    note: str = ""


class SignalCellOut(BaseModel):
    z: float | None
    value: float | None
    display: str
    period: str | None


class SignalCountsOut(BaseModel):
    total: int
    strong: int
    by_region: dict[str, int]
    by_driver: dict[str, int]


class SignalBaselineOut(BaseModel):
    """같은 규칙을 지난 달들에 적용했을 때 달마다 표시된 칸의 수. 이번 달의 건수를 읽는 기준이다."""
    months: int
    mean: float
    low: int
    high: int


class SignalsOut(BaseModel):
    """지표 × 지역에서 평소 범위를 벗어난 값. 좋고 나쁨의 판단이 아니라, 그 지역·그 지표의 지난 값들과 견준 드문 정도다."""
    period: str | None
    threshold: float
    indicators: list[SignalIndicatorOut]
    regions: list[str]
    matrix: dict[str, dict[str, SignalCellOut]] = Field(description="지역 → 지표 → 값 (열지도용)")
    signals: list[SignalOut]
    national: list[SignalOut] = Field(description="전국 공통 지표(금리·물가) 가운데 평소 범위를 벗어난 것")
    counts: SignalCountsOut
    baseline: SignalBaselineOut | None = None
    method: list[str]
    sources: list[RegionSourceOut]
    data_fetched_at: str | None = None
    generated_at: str


class SignalsBriefOut(WrittenOut):
    facts: list[FactOut] = Field(description="요약의 근거로 보낸 사실 (가장 크게 벗어난 것부터)")


# ── 지역 검토 보고서 ──────────────────────────────────────────────────────

class ReportRowOut(BaseModel):
    key: str
    label: str
    period: str | None
    now: str
    change: str
    change_label: str
    rank: int | None = None
    of: int | None = None
    flag: str | None = Field(default=None, description="평소 범위를 벗어났으면 그 설명")


class ReportGroupOut(BaseModel):
    id: str
    title: str
    question: str
    rows: list[ReportRowOut]


class ReportZoneItemOut(BaseModel):
    name: str
    code: str
    state: str
    since: str | None = None


class ReportZoneOut(BaseModel):
    as_of: str
    share: float | None = Field(description="시도 안 시군구 가운데 규제지역 비율 (0~1)")
    text: str
    items: list[ReportZoneItemOut]
    rules: list[str] = Field(default=[], description="규제지역을 다룬 시행 중인 대책의 핵심 내용")


class ReportStanceOut(BaseModel):
    now: int | None
    label: str
    note: str
    as_of: str = ""


class ReportPolicyOut(BaseModel):
    id: str
    short: str
    name: str
    date: str
    direction: str
    kind: str
    status: str
    summary: str
    checkpoint: str
    reading: str
    applies: str = Field(description="이 지역에 해당하는지 (대책에 적힌 범위 낱말로 판단)")
    url: str | None = None


class ReportRecentOut(BaseModel):
    title: str
    date: str
    agency: str
    url: str


class ReportPolicySectionOut(BaseModel):
    zone: ReportZoneOut
    stance: ReportStanceOut
    policies: list[ReportPolicyOut]
    recent: list[ReportRecentOut]


class ReportCautionOut(BaseModel):
    level: Literal["주의", "확인"]
    title: str
    text: str
    facts: list[str] = []
    to: str | None = Field(default=None, description="서비스 안의 관련 화면")


class ReportOut(BaseModel):
    """지역 검토 보고서. 숫자·정책 현황·주의할 점은 코드가 만들고, 요약 문장만 AI 가 쓴다(검증 후 제공)."""
    region: str
    period: str
    summary: WrittenOut
    groups: list[ReportGroupOut]
    policy: ReportPolicySectionOut
    cautions: list[ReportCautionOut]
    forecast: ResearchRegionOut | None = Field(default=None, description="연구 모형(DFMBA 10차)의 이 지역 3·6개월 예측. 결과가 없으면 null")
    facts: list[FactOut]
    sources: list[RegionSourceOut]
    notes: list[str] = []
    data_fetched_at: str | None = None
    generated_at: str


# ── 정책 브리핑 ───────────────────────────────────────────────────────────

class PolicyBriefOut(WrittenOut):
    """대책 하나의 세 문장 브리핑. 근거는 정책 원장(policy-ledger)의 항목뿐이다."""
    id: str
    name: str
    facts: list[FactOut] = Field(description="근거로 보낸 원장의 항목 (P1, P2, …)")
