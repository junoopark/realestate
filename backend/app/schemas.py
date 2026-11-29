"""API 입출력의 모양 (Pydantic). Swagger(/docs) 의 응답 예시가 여기서 만들어진다. 저장 방식은 db/models.py 가 맡는다."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SourceInfo(BaseModel):
    name: str = Field(description="외부 API·오픈데이터 명칭")
    organization: str = Field(description="제공 기관")
    url: str = Field(description="출처 URL")
    license: str = ""
    method: str = ""


class IndicatorVariableOut(BaseModel):
    id: str = Field(description="변수 ID (데이터사전과 동일, 예: V002)")
    label: str
    driver: str = Field(description="동인: demand·supply·finance·rental·trigger·macro")
    source: str = Field(description="R-ONE · ECOS · KOSIS")
    source_ref: str = Field(description="통계표·항목 코드 (예: 'R-ONE A_2024_00045')")
    freq: str = Field(description="M 월 · Q 분기 · A 연")
    scope: str = Field(description="sido(17개 시도) · nation(전국)")
    unit: str = ""
    enabled: bool = True
    item: str | None = Field(default=None, description="실제 수집한 항목명")
    first_period: str | None = None
    last_period: str | None = Field(default=None, description="DB 에 있는 가장 최근 시점")
    rows: int = 0
    last_fetched_at: str | None = Field(default=None, description="마지막 성공 수집 시각(UTC)")
    last_status: str = Field(default="never", description="never · ok · error")
    last_error: str | None = None
    stale: bool = Field(default=True, description="INDICATOR_REFRESH_HOURS 가 지났는지")


class IndicatorListOut(BaseModel):
    variables: list[IndicatorVariableOut]
    sources: dict[str, SourceInfo]
    refresh_hours: int


class MetricOut(BaseModel):
    """frontend/data/factor_sample.json 의 metrics[] 한 항목과 같은 모양 + 캐시 정보."""
    var: str
    column: str | None = Field(default=None, description="전처리본 원자료 열 이름 (기본 패널 계열)")
    label: str
    unit: str = ""
    freq: str
    scope: str = Field(description="지역 단위: sido(17개 시도) · gu(서울 구) · seoul(서울) · nation(전국)")
    periods: list[str] = Field(description="시점 목록 (월: 'YYYY-MM'). series 의 각 배열과 길이가 같다")
    series: dict[str, list[float | None]] = Field(description="지역 → 값 배열 (periods 와 같은 순서, 없으면 null)")
    source: str
    source_name: str = ""
    source_url: str = ""
    method: str = ""
    release: str = ""
    item: str | None = None
    filled: int | None = Field(default=None, description="보완한 칸 수 (기본 패널)")
    provisional_from: str | None = Field(default=None, description="이 시점부터 잠정값 (점선 표시)")
    live: bool = Field(default=True, description="true: Open API 실제 수집값 · false: 기본 패널(전처리본)")
    fetched_at: str | None = None
    origin: str = Field(description="'db(cache)' Open API 수집값을 DB 에서 · 'db(panel)' 기본 패널을 DB 에서 · 'api(R-ONE)' 방금 API 로 받아 저장 후 응답")
    stale: bool = False


class BundleOut(BaseModel):
    generated: str
    set: str = Field(default="live", description="live: Open API 수집 변수만 · all: 기본 패널 전체 + 수집 변수 실제값")
    origin: str = Field(description="'db(cache)' · 'db(cache)+api' (일부 변수를 방금 받아온 경우) · 'db(panel+cache)' (set=all)")
    regions: dict[str, list[str]]
    aliases: dict[str, str] = Field(default_factory=dict, description="같은 값을 쓰는 변수 ID (예: V033 → V005)")
    panel: dict | None = Field(default=None, description="기본 패널 적재 정보: generated(전처리본 생성) · loaded_at(DB 적재 시각) · source_note")
    metrics: list[MetricOut]
    missing: list[str] = Field(default_factory=list, description="DB 에 자료가 없고 키도 없어 못 준 변수")


class RefreshResultItem(BaseModel):
    id: str
    status: str = Field(description="ok · skipped(22시간 안에 이미 받아 건너뜀) · error")
    rows: int | None = Field(default=None, description="받은 행 수")
    new: int | None = Field(default=None, description="새로 생긴 값 (새로 공표된 시점 등)")
    changed: int | None = Field(default=None, description="값이 바뀐 것 (공표 뒤 수정)")
    unchanged: int | None = Field(default=None, description="DB 와 같아서 쓰지 않은 것")
    panel_written: int | None = Field(default=None, description="화면용 계열(indicator_series_values)에 쓴 값 수")
    last_period: str | None = None
    duration_ms: int | None = None
    reason: str | None = None
    error: str | None = None


class RefreshOut(BaseModel):
    status: str = Field(description="ok · partial · busy")
    checked_at: str | None = None
    changed: int = Field(default=0, description="새로·수정된 값의 합. 0 이면 캐시를 비우지 않는다")
    results: list[RefreshResultItem] = Field(default_factory=list)


class UsageEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID = Field(description="재전송해도 같은 UUID를 사용")
    event: Literal["indicator_view", "policy_view", "policy_open"]
    target: str = Field(min_length=1, max_length=100, description="V043:nation 또는 brief:/monitor:/history: 뒤에 서버가 제공한 정책 ID")
    page: Literal["index", "dashboard", "policies", "history"]


class UsageBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID = Field(description="sessionStorage에 저장하는 임의 UUID. 로그인 계정과 연결하지 않음")
    events: list[UsageEventIn] = Field(min_length=1, max_length=20)


class UsageReceiptOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: int
    ignored: bool = False


# ── AI 기능 (/ai) ─────────────────────────────────────────────────────────

class RegionHeadlineOut(BaseModel):
    word: str = Field(description="코드가 규칙으로 정한 한 낱말 평가: 큰 폭 상승 · 상승 · 보합 · 하락")
    now: str = Field(description="월세통합가격지수 현재 값")
    change: str = Field(description="최근 N개월 변화율 (예: '+2.1%')")
    direction: int = Field(description="변화율의 부호: 1 · 0 · -1")
    monthly: str = Field(description="월평균 변화율")
    rank: int
    of: int = Field(description="순위를 매긴 시도 수")
    average: str = Field(description="시도 평균 변화율")


class RegionRowOut(BaseModel):
    key: str
    var: str = Field(description="변수 ID (예: V001)")
    name: str = Field(description="표에 쓰는 짧은 이름")
    label: str
    period: str = Field(description="이 지표의 기준 월 'YYYY-MM'")
    now: str
    change: str = Field(description="1년 변화. 가격지수는 변화율(%), 나머지는 1년 전 값과의 차이. 없으면 '—'")
    rank: int | None = None
    of: int | None = None


class FactOut(BaseModel):
    id: str = Field(description="사실 번호 (예: F2). AI 문장이 근거로 가리킨다")
    text: str


class RegionSourceOut(BaseModel):
    var: str
    label: str = ""
    source: str = Field(default="", description="통계표 코드 (예: 'R-ONE A_2024_00054')")
    source_name: str = ""
    url: str = ""
    period: str | None = Field(default=None, description="받은 자료의 가장 최근 시점")


class RegionFactsOut(BaseModel):
    """지역 브리핑의 숫자. 모두 서버 코드가 지표 API 값으로 계산한다 (LLM 을 부르지 않는다)."""
    region: str
    window_months: int
    period: str = Field(description="월세통합가격지수 기준 월")
    headline: RegionHeadlineOut
    rows: list[RegionRowOut]
    facts: list[FactOut]
    sources: list[RegionSourceOut]
    data_fetched_at: str | None = Field(default=None, description="지표를 기관에서 마지막으로 받은 시각(UTC)")
    notes: list[str] = []


class BriefSentenceOut(BaseModel):
    text: str
    facts: list[str] = Field(description="이 문장의 근거 사실 번호")


class BriefUsageOut(BaseModel):
    seconds: float
    prompt_tokens: int
    completion_tokens: int


class RegionBriefOut(BaseModel):
    """지역 동향 문장. source='llm' 이면 검사를 통과한 AI 문장, 'rule' 이면 규칙으로 만든 문장이다."""
    region: str
    window_months: int
    period: str
    sentences: list[BriefSentenceOut]
    source: Literal["llm", "rule"]
    verified: bool = Field(description="숫자·부호·비교·금지 표현 검사를 통과했는지")
    attempts: int = Field(description="모델을 부른 횟수 (0 = 부르지 않음, 2 = 한 번 다시 요청함)")
    model: str | None = None
    note: str | None = Field(default=None, description="규칙 문장으로 대신한 이유")
    problems: list[str] = Field(default=[], description="마지막 검사에서 걸린 문제 (규칙 문장으로 대신한 경우)")
    usage: BriefUsageOut | None = None
    generated_at: str


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=2, max_length=300, description="질문 (2~300자). 답을 만들려고 AI 모델로 보내므로 개인정보를 넣지 않는다")


class AskSentenceOut(BaseModel):
    text: str
    sources: list[int] = Field(description="이 문장의 근거 번호 (sources[].n)")


class AskSourceOut(BaseModel):
    n: int = Field(description="근거 번호")
    kind: str = Field(description="policy 주요 정책 · history 정책 연혁 · era 시기 구분 · term 용어 · guide 절차·지표 · indicator 지역 지표(서버 계산)")
    title: str
    agency: str | None = None
    published_at: str | None = Field(default=None, description="발표일(또는 시행일) 'YYYY-MM-DD'")
    url: str | None = Field(default=None, description="공식 원문 주소")
    source_name: str | None = None
    excerpt: str = Field(description="모델에 보낸 근거 글 전체")
    score: float | None = Field(default=None, description="질문과의 코사인 유사도 (지표 근거는 없음)")
    link: str | None = Field(default=None, description="서비스 안의 관련 화면")
    cited: bool = Field(description="답의 문장이 실제로 가리킨 근거인지")


class AskLinkOut(BaseModel):
    label: str
    to: str


class AskRetrievalOut(BaseModel):
    top_score: float = Field(description="가장 가까운 청크의 유사도")
    min_score: float = Field(description="이보다 낮으면 근거가 없다고 보고 모델을 부르지 않는다")
    count: int


class AskOut(BaseModel):
    """kind: answer 근거와 대조한 답 · no_evidence 자료에서 찾지 못함 · advice 사라·팔라는 질문(판단하지 않음)
    · forecast 가격 전망 질문(지금까지의 숫자만) · sources_only 검사를 통과한 답을 만들지 못해 근거만 제공."""
    kind: Literal["answer", "no_evidence", "advice", "forecast", "sources_only"]
    question: str
    sentences: list[AskSentenceOut]
    sources: list[AskSourceOut]
    note: str | None = None
    links: list[AskLinkOut] = []
    verified: bool = Field(description="문장의 근거 번호와 숫자를 근거 글과 대조해 통과했는지")
    attempts: int = Field(description="답을 쓰려고 모델을 부른 횟수 (0 = 부르지 않음)")
    problems: list[str] = []
    model: str | None = None
    usage: BriefUsageOut | None = None
    retrieval: AskRetrievalOut | None = None
    generated_at: str


class RagStatusOut(BaseModel):
    mode: str = Field(description="pgvector: SQL 의 <=> 로 검색 · python: 서버가 코사인 유사도를 계산")
    chunks: int
    by_kind: dict[str, int]
    embedding_models: list[str]
    updated_at: str | None = None


class RagSyncOut(RagStatusOut):
    status: str = Field(description="ok · partial(요청 한도로 일부만 색인. 다시 부르면 이어서 한다)")
    embedded: int
    pending: int
    unchanged: int
    deleted: int
    embedding_model: str
