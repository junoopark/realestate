// 서버 호출 한 곳. 화면은 같은 출처의 /api/… 만 부른다 (개발: Vite 프록시, 배포: Vercel rewrite).
// LLM 키는 서버에만 있고 이 파일에는 주소와 응답 모양만 있다.
import type { Bundle } from './series'
import type { PriceFocus } from './priceIndices'

export const SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'] as const
export type Sido = (typeof SIDO)[number]
/** 동향을 볼 기간(개월). 서버(region_brief.WINDOWS)와 같은 값이다. */
export const WINDOWS = [1, 3, 6, 12, 24] as const
export type WindowMonths = (typeof WINDOWS)[number]
export const isSido = (value: string | null | undefined): value is Sido => (SIDO as readonly string[]).includes(value ?? '')

export type ApiErrorKind = 'network' | 'timeout' | 'notfound' | 'busy' | 'server'

/** 화면이 그대로 보여 줄 수 있는 오류. kind 로 '빈 결과'(notfound)와 '장애'를 구분한다. */
export class ApiError extends Error {
  kind: ApiErrorKind
  status: number | null

  constructor(kind: ApiErrorKind, message: string, status: number | null = null) {
    super(message)
    this.kind = kind
    this.status = status
  }
}

type Params = Record<string, string | number | undefined>
type Options = { signal?: AbortSignal; timeoutMs?: number; method?: 'GET' | 'POST'; body?: unknown }

export async function getJson<T>(path: string, params: Params = {}, options: Options = {}): Promise<T> {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)])).toString()
  const timeout = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    timeout.abort()
  }, options.timeoutMs ?? 20_000)
  // 화면이 바뀌어 요청을 취소하는 경우(signal)와 시간 초과를 구분한다.
  const cancel = () => timeout.abort()
  options.signal?.addEventListener('abort', cancel)
  try {
    const response = await fetch(`/api${path}${query ? `?${query}` : ''}`, {
      method: options.method ?? 'GET',
      signal: timeout.signal,
      headers: { Accept: 'application/json', ...(options.body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    })
    if (!response.ok) {
      const detail = await response.json().then((body) => (typeof body?.detail === 'string' ? body.detail : null), () => null)
      if (response.status === 404) throw new ApiError('notfound', detail ?? '자료가 없습니다.', 404)
      if (response.status === 429) throw new ApiError('busy', detail ?? '요청이 많습니다. 1분쯤 뒤에 다시 시도해 주세요.', 429)
      throw new ApiError('server', detail ?? `서버가 요청을 처리하지 못했습니다 (HTTP ${response.status}).`, response.status)
    }
    return (await response.json()) as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (options.signal?.aborted) throw error // 취소된 요청: 부른 쪽이 무시한다
    if (timedOut) throw new ApiError('timeout', '응답이 너무 오래 걸립니다. 잠시 뒤 다시 시도해 주세요.')
    throw new ApiError('network', '서버에 연결하지 못했습니다. 인터넷 연결이나 서버 상태를 확인해 주세요.')
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', cancel)
  }
}

// 같은 주소는 잠깐 다시 부르지 않는다: 화면을 오갈 때 같은 자료를 또 받지 않게. 실패한 요청은 기억하지 않는다.
const memo = new Map<string, { at: number; promise: Promise<unknown> }>()

export function cachedJson<T>(path: string, params: Params = {}, ttlMs = 5 * 60_000, timeoutMs?: number): Promise<T> {
  const key = `${path}?${JSON.stringify(params)}`
  const hit = memo.get(key)
  if (hit && Date.now() - hit.at < ttlMs) return hit.promise as Promise<T>
  const promise = getJson<T>(path, params, { timeoutMs })
  memo.set(key, { at: Date.now(), promise })
  promise.catch(() => memo.delete(key))
  return promise
}

// ── /indicators (지표) ───────────────────────────────────────────────────

/** 51개 변수 전체. 약 1MB 라 CDN 이 캐시하고, 서버가 잠들어 있으면 첫 응답이 오래 걸릴 수 있어 넉넉히 기다린다. */
export const fetchBundleAll = () => cachedJson<Bundle>('/indicators/bundle', { set: 'all' }, 10 * 60_000, 60_000)

export const fetchBundleVars = (vars: string[], start?: string) => cachedJson<Bundle>('/indicators/bundle', { vars: vars.join(','), start }, 10 * 60_000, 60_000)

export type IndicatorVariable = {
  id: string; label: string; driver: string; source: string; source_ref: string; freq: string; scope: string; unit: string; enabled: boolean
  first_period: string | null; last_period: string | null; rows: number; last_fetched_at: string | null; last_status: string | null; last_error: string | null; stale: boolean
}
export type IndicatorSource = { name: string; organization: string; url: string; license: string; method: string }
export type IndicatorStatus = {
  variables: IndicatorVariable[]
  sources?: Record<string, IndicatorSource>
  panel?: { loaded: boolean; variables: number; series: number; values: number; generated: string; loaded_at: string }
  refresh_hours: number
  checked_at?: string
  keys?: Record<string, boolean>
}
export const fetchIndicatorStatus = () => cachedJson<IndicatorStatus>('/indicators/status', {}, 5 * 60_000, 40_000)
export const fetchIndicatorList = () => cachedJson<IndicatorStatus>('/indicators', {}, 5 * 60_000, 40_000)

// ── /ai/region (지역 브리핑) ──────────────────────────────────────────────

export type RegionRow = { key: string; var: string; name: string; label: string; period: string; now: string; change: string; rank: number | null; of: number | null }
export type Fact = { id: string; text: string }
export type RegionSource = { var: string; label: string; source: string; source_name: string; url: string; period: string | null }

/** 동향 문장에 연결한 대책. 정책 원장에 적힌 것만 온다. fact 는 이 대책을 담은 사실 번호(P2 · P3). */
export type RegionPolicy = { id: string; short: string; name: string; date: string; status: string; direct: boolean; applies: string; fact: string }
export type RegionFacts = {
  region: string
  focus?: PriceFocus
  window_months: number
  period: string
  headline: {
    word: string; now: string; change: string; direction: number; monthly: string; of: number; average: string
    /** 17개 시도 가운데 순위. 전국은 없다 */
    rank: number | null
    /** 전국만: 같은 기간 변화율이 플러스·마이너스인 시도 수 */
    up?: number | null; down?: number | null
  }
  rows: RegionRow[]
  facts: Fact[]
  policies?: RegionPolicy[]
  sources: RegionSource[]
  data_fetched_at: string | null
  notes: string[]
}

export type Usage = { seconds: number; prompt_tokens: number; completion_tokens: number }
export type Written = {
  sentences: { text: string; facts: string[] }[]
  source: 'llm' | 'rule'
  verified: boolean
  attempts: number
  model: string | null
  note: string | null
  problems: string[]
  usage: Usage | null
  generated_at: string
}
export type RegionBrief = Written & { region: string; focus?: PriceFocus; window_months: number; period: string }

async function regionData<T extends RegionBrief | RegionFacts>(path: string, region: string, months: number, focus: PriceFocus, signal?: AbortSignal, timeoutMs?: number) {
  // 지표 선택을 지원하기 전 API가 전세·매매 요청에도 반환했던 월세 응답과 CDN 캐시를 구분한다.
  const params = focus === 'rent' ? { region, months } : { region, months, focus, v: 2 }
  const data = await getJson<T>(path, params, { signal, timeoutMs })
  if ((data.focus ?? 'rent') !== focus) throw new ApiError('server', '선택한 가격지수의 동향 자료를 받지 못했습니다.')
  return data
}

export const fetchRegionFacts = (region: string, months: number, signal?: AbortSignal, focus: PriceFocus = 'rent') =>
  regionData<RegionFacts>('/ai/region/facts', region, months, focus, signal)

// 모델을 최대 두 번 부를 수 있어(각 20초 한도) 넉넉히 기다린다.
export const fetchRegionBrief = (region: string, months: number, signal?: AbortSignal, focus: PriceFocus = 'rent') =>
  regionData<RegionBrief>('/ai/region/brief', region, months, focus, signal, 60_000)

// ── /ai/ask (AI 챗봇) ────────────────────────────────────────────────────

export type AskSource = {
  n: number
  kind: 'policy' | 'history' | 'era' | 'term' | 'guide' | 'indicator' | string
  title: string
  agency: string | null
  published_at: string | null
  url: string | null
  source_name: string | null
  excerpt: string
  score: number | null
  link: string | null
  cited: boolean
}

export type AskResult = {
  /** answer 근거와 대조한 답 · no_evidence 자료에 없음 · advice 사라·팔라는 질문 · forecast 전망 질문 · sources_only 근거만 */
  kind: 'answer' | 'no_evidence' | 'advice' | 'forecast' | 'sources_only'
  question: string
  sentences: { text: string; sources: number[] }[]
  sources: AskSource[]
  note: string | null
  links: { label: string; to: string }[]
  verified: boolean
  attempts: number
  problems: string[]
  model: string | null
  usage: Usage | null
  retrieval: { top_score: number; min_score: number; count: number } | null
  /** 이어지는 질문으로 보고 함께 읽은 직전 질문 */
  followed?: string | null
  generated_at: string
}

// 임베딩 1번 + 모델 최대 2번(각 20초 한도)이라 넉넉히 기다린다.
// previous: 같은 화면에서 바로 앞에 한 질문. '그럼 부산은?' 같은 이어지는 질문을 서버가 이해하는 데만 쓴다.
export const askQuestion = (question: string, signal?: AbortSignal, previous?: string) =>
  getJson<AskResult>('/ai/ask', {}, { method: 'POST', body: previous ? { question, previous } : { question }, signal, timeoutMs: 70_000 }).catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 422) throw new ApiError('server', '질문은 2자 이상 300자 이하로 입력해 주세요.', 422)
    throw error
  })

// ── /ai/forecast/research (연구 모형 3·6개월 전망) ─────────────────────────
// GitHub Actions 가 연구 모형(model/)으로 계산해 올린 결과를 서버가 그대로 내준다. 화면은 계산하지 않는다.
// 서버가 '올린 그대로'(없던 칸은 빼고) 돌려주므로 선택 항목은 ? 로 둔다.

export type ResearchAlert = 'up' | 'mid' | 'down'
export type ResearchHorizon = {
  h: number
  target_period: string
  /** false 면 변화율 · 범위 · 확률 · 경보가 null 이고 reason 에 이유가 있다. */
  published: boolean
  reason?: string | null
  change_pct?: number | null
  lo_pct?: number | null
  hi_pct?: number | null
  point?: number | null
  lo?: number | null
  hi?: number | null
  p_up?: number | null
  p_down?: number | null
  alert?: ResearchAlert | null
  backtest: {
    n: number
    mae?: number | null
    baseline_mae?: number | null
    ar_mae?: number | null
    skill?: number | null
    skill_vs_ar?: number | null
    coverage80?: number | null
    coverage_n?: number
  }
  /** 참고: 개별 모형의 변화율(%). 공개 지역만. */
  models?: { e1?: number | null; trend?: number | null; ar?: number | null; rf?: number | null; et?: number | null; xgb?: number | null } | null
}
export type ResearchRegion = { region: string; now?: number | null; horizons: ResearchHorizon[] }
export type ResearchSummary = {
  target_period: string
  published: number
  withheld: string[]
  up: string[]
  down: string[]
  backtest: {
    from?: string | null
    to?: string | null
    n: number
    /** 모형별 오차(%p): baseline · ar · trend · e1 · e2 */
    mae: Record<string, number | null>
    skill?: number | null
    skill_vs_ar?: number | null
    events: Record<string, Record<string, number | null>>
  }
  alert_record: Record<string, { flagged: number; happened: number; right: number }>
  train: { rows: number; from?: string | null; to?: string | null; fallback?: Record<string, boolean> }
}
export type ResearchForecast = {
  schema: string
  model_version: string
  generated_at: string
  source: {
    input: string
    bundle_generated?: string | null
    commit?: string | null
    input_sha256: string
    quick: boolean
    /** 광주·전남 통합(2026-07) 뒤 통합값을 광주 비중으로 나눈 변수. */
    gj_split?: Record<string, { share_gwangju: number; months: string[] }> | null
  }
  target: string
  label: string
  decision_month: string
  base_period: string
  horizons: number[]
  model: {
    name: string
    spec: string
    window_years: number
    n_features: number
    features: string[]
    policy_features: boolean
    baseline: string
    event_threshold_pct: Record<string, number>
    research: string
  }
  rules: { publish: string; band: string; alert: string }
  carried_features: { feature: string; months: number }[]
  missing_features?: string[]
  regions: ResearchRegion[]
  /** 전국: 17개 시도 예측 변화율의 가중합. 급등·급락 확률은 없다. 전국 지수가 없던 실행에는 없다 */
  nation?: ResearchRegion & { weights?: Record<string, number>; weights_period?: string | null }
  /** 예측 기간('3' · '6')별 요약 */
  summary: Record<string, ResearchSummary>
  notes: string[]
}
export type ResearchBacktestRow = {
  /** 결정월 */
  t: string
  region: string
  h: number
  /** 실제 h개월 변화율(%) */
  y: number
  e2: number | null
  ar: number | null
  trend: number | null
  p_up: number | null
  p_down: number | null
  y_up: 0 | 1
  y_down: 0 | 1
}
export type ResearchBacktest = { decision_month: string; model_version: string; rows: ResearchBacktestRow[] }

/** 아직 올라온 실행이 없으면 서버가 503 과 이 문장을 준다. 화면은 장애가 아니라 '아직 없음'으로 보여 준다. */
const NO_RESEARCH = '연구 모형 결과가 아직 없습니다.'
const noRunYet = (error: unknown): never => {
  if (error instanceof ApiError && error.status === 503 && error.message === NO_RESEARCH) throw new ApiError('notfound', NO_RESEARCH, 503)
  throw error
}
export const fetchResearchForecast = () => cachedJson<ResearchForecast>('/ai/forecast/research', {}, 10 * 60_000, 60_000).catch(noRunYet)
export const fetchResearchBacktest = (region: string, h: number) =>
  cachedJson<ResearchBacktest>('/ai/forecast/research/backtest', { region, h }, 10 * 60_000, 60_000).catch(noRunYet)

/** /ai/forecast/research/drivers: 과거 h개월 변화율과 최신 예측을 동인별 기여(Shapley 값, %p)로 나눈 것. 기준값 + 기여의 합 = 예측. */
export type DriverGroup = { id: string; name: string }
export type DriverBlock = {
  past: { t: string[]; target: string[]; y: (number | null)[]; pred: (number | null)[]; base: (number | null)[]; c: Record<string, (number | null)[]>; residual: (number | null)[] }
  forecast: { t: string; target: string; pred: number | null; base: number | null; c: Record<string, number | null> } | null
}
export type ResearchDrivers = {
  decision_month: string; base_period: string; model_version: string; method: string
  groups: DriverGroup[]; region: string; horizons: Record<string, DriverBlock>
}
export const fetchResearchDrivers = (region: string) =>
  cachedJson<ResearchDrivers>('/ai/forecast/research/drivers', { region }, 10 * 60_000, 60_000).catch(noRunYet)

// ── /ai/regions/table · /ai/signals · /ai/region/report (지역 비교 · 시장 특이점 · 지역 검토 보고서) ──

export type TableColumn = {
  key: string
  label: string
  short: string
  unit: string
  digits: number
  var: string
  /** pct 변화율(부호를 붙인다) · level 수준 · count 개수 · share 비중 */
  kind: 'pct' | 'level' | 'count' | 'share' | 'diff'
  period: string | null
  note: string | null
}
export type TableRow = { region: string; values: Record<string, number | null>; display: Record<string, string>; ranks: Record<string, number | null>; periods: Record<string, string | null> }
export type TableView = { id: string; label: string; description: string; columns: string[]; reading: string[] }
export type RegionsTable = {
  period: string
  columns: TableColumn[]
  rows: TableRow[]
  views: TableView[]
  sources: RegionSource[]
  notes: string[]
  data_fetched_at: string | null
}
export const fetchRegionsTable = () => cachedJson<RegionsTable>('/ai/regions/table', {}, 10 * 60_000, 60_000)

export type Signal = {
  id: string
  region: string
  key: string
  label: string
  driver: string
  var: string
  period: string
  value: number
  display: string
  z: number
  direction: number
  level: 'strong' | 'notable'
  record: string | null
  percentile: number
  rank: number | null
  of: number | null
  sentence: string
  history: { periods: string[]; values: (number | null)[] }
}
export type SignalIndicator = { key: string; label: string; short: string; driver: string; driver_name: string; var: string; unit: string; digits: number; kind: string; note: string }
export type SignalCell = { z: number | null; value: number | null; display: string; period: string | null }
export type Signals = {
  period: string
  threshold: number
  indicators: SignalIndicator[]
  regions: string[]
  matrix: Record<string, Record<string, SignalCell>>
  signals: Signal[]
  national: Signal[]
  counts: { total: number; strong: number; by_region: Record<string, number>; by_driver: Record<string, number> }
  /** 같은 규칙을 지난 달들에 적용했을 때 달마다 표시된 건수 (이번 달 건수를 읽는 기준). */
  baseline: { months: number; mean: number; low: number; high: number } | null
  method: string[]
  sources: RegionSource[]
  data_fetched_at: string | null
  generated_at: string
}
export type SignalsBrief = Written & { facts: Fact[] }
export const fetchSignals = () => cachedJson<Signals>('/ai/signals', {}, 10 * 60_000, 60_000)
export const fetchSignalsBrief = (signal?: AbortSignal) => getJson<SignalsBrief>('/ai/signals/brief', {}, { signal, timeoutMs: 60_000 })

export type ReportRow = { key: string; label: string; period: string | null; now: string; change: string; change_label: string; rank: number | null; of: number | null; flag: string | null }
export type ReportGroup = { id: string; title: string; question: string; rows: ReportRow[] }
export type ReportZone = { name: string; code: string; state: string; since: string | null }
export type ReportPolicy = { id: string; short: string; name: string; date: string; direction: string; kind: string; status: string; summary: string; checkpoint: string; reading: string; applies: string; url: string | null }
export type ReportCaution = { level: '주의' | '확인'; title: string; text: string; facts: string[]; to: string | null }
export type Report = {
  region: string
  period: string
  summary: Written
  groups: ReportGroup[]
  policy: {
    zone: { as_of: string; share: number | null; text: string; items: ReportZone[]; rules: string[] }
    stance: { now: number | null; label: string; note: string; as_of: string }
    policies: ReportPolicy[]
    recent: { title: string; date: string; agency: string; url: string }[]
  }
  cautions: ReportCaution[]
  /** 연구 모형의 이 지역 3·6개월 예측(/ai/forecast/research 의 지역 항목). 결과가 없으면 null. */
  forecast: ResearchRegion | null
  facts: Fact[]
  sources: RegionSource[]
  notes: string[]
  data_fetched_at: string | null
  generated_at: string
}
export const fetchReportFacts = (region: string, signal?: AbortSignal) => getJson<Report>('/ai/region/report', { region, summary: 'rule' }, { signal, timeoutMs: 60_000 })
export const fetchReport = (region: string, signal?: AbortSignal) => getJson<Report>('/ai/region/report', { region }, { signal, timeoutMs: 70_000 })

// ── /policies · /zones · /knowledge · /usage (검토한 자료와 수집 현황) ───

export type Storage = { type: string; available: boolean; persistent: boolean; note: string }

export type PolicyBrief = {
  id: string; title: string; agency: string; published_at: string; category: string; summary: string; highlights: string[]
  effective_date: string | null; effective_note: string | null; status: string; status_note?: string | null; risk_points: string[]; impact_path: string | string[] | null
  source_url: string; source_name: string; original_source_url?: string | null; summary_kind?: string; review_status?: string; verified_at?: string | null
  generated_at?: string | null; selection_reason?: string | null; source_kind?: string | null; excerpt_url?: string | null; source_checked_at?: string | null; source_stale?: boolean
}
export type PolicySource = {
  id: string; name: string; organization: string; url: string; collection_method: string; monitor_topics?: string; note?: string
  status?: string; last_checked_at?: string | null; last_success_at?: string | null; error?: string | null; item_count?: number
}
export type Policies = {
  verified_at: string; coverage_note: string; reviewed_coverage_note?: string; sources: PolicySource[]; policies: PolicyBrief[]
  last_checked_at?: string | null; automation?: { checked_at: string; status: string; count: number; method: string; deferred: number; failed: number } | null
  storage: Storage
}
export const fetchPolicies = () => cachedJson<Policies>('/policies', {}, 5 * 60_000, 40_000)

export type MonitorItem = {
  id: string; source_id: string; title: string; agency: string; published_at: string; source_url: string; summary: string; category: string
  matched_keywords: string[]; first_seen_at: string; status: string; summary_kind: string; revision_count?: number
}
export type Monitor = { items: MonitorItem[]; sources: PolicySource[]; last_checked_at: string | null; coverage_note: string; storage: Storage }
export const fetchMonitor = () => cachedJson<Monitor>('/policies/monitor', { limit: 100 }, 5 * 60_000, 40_000)

export type HistoryEra = { id: string; label: string; period: string; from: string; to: string; title: string; summary: string; shift: string; focus: string[] }
export type HistoryEvent = {
  id: string; date: string; title: string; short_title: string; agency: string; topics: string[]; directions: string[]; summary: string; change: string; context: string
  highlights: string[]; timing_note: string; reading_note: string; sources: { title: string; organization: string; url: string }[]; era: string; date_kind?: string
}
export type PolicyHistory = { verified_at: string; period_start: string; period_end: string; coverage_note: string; eras: HistoryEra[]; events: HistoryEvent[] }
export const fetchHistory = () => cachedJson<PolicyHistory>('/policies/history', {}, 30 * 60_000, 40_000)

export type StanceEvent = {
  id: string; date: string; title: string; summary: string; change: string; kind: string; chips?: { name: string; kind: string }[]; delta: number; after: number; counted: boolean
  url: string; org: string; policy_id: string | null; label?: string | null
}
export type LedgerPolicy = {
  id: string; short: string; date: string; kind: string; direction: string; name: string; agency: string; tools: string[]; cats: string[]; status: string; zone?: boolean
  summary: string; highlights: string[]; change: string; timing: string; reading: string; audience: Record<string, string>; relation: string
  commentary: string; checkpoint: string; watch: string[]; review: { name: string; question: string; grade: string; why: string }[]
  market?: [string, number | null][]; sources: { title: string; org: string; url: string }[]; ask: string
}
export type LedgerNews = { id: string; date: string; cat: string; kind?: string; status: string; direction?: string; title: string; agency?: string; line: string; body?: string; who?: string; when?: string; url: string; checkpoint?: string }
export type Ledger = {
  as_of: string
  verified_at?: string
  source_note?: string
  headline?: string
  stance: {
    now: number; label: string; summary?: string; base_note: string; rule_note?: string; scope_note?: string; scale_note?: string
    points: { date: string; value: number }[]; events: StanceEvent[]
  }
  recent_12m?: Record<string, number>
  tools: { name: string; state: string; kind: string }[]
  flows: { cat: string; now: string; check: string; steps: { stage?: string; date: string; title: string; sub: string }[] }[]
  policies: LedgerPolicy[]
  news: LedgerNews[]
  labels?: { categories?: string[]; audience?: Record<string, string> }
  notes?: Record<string, string>
}
export const fetchLedger = () => cachedJson<Ledger>('/policies/ledger', {}, 30 * 60_000, 40_000)

/** 대책 하나의 세 문장 브리핑. 근거는 정책 원장의 항목뿐이다. */
export type LedgerBrief = Written & { id: string; name: string; facts: Fact[] }
export const fetchLedgerBrief = (id: string, signal?: AbortSignal) => getJson<LedgerBrief>('/ai/policy/brief', { id }, { signal, timeoutMs: 60_000 })

export type ZoneEvent = {
  date: string; announced: string; title: string; source: string; url: string; official: boolean
  counts: { adj: number; over: number; spec: number; ltp: number; ltp_sigungu?: number }; reg: string; ltp: string
  changes: { sign: string; head: string; body: string }[]; sido: [string, number][]
}
export type Zones = {
  as_of: string
  codes: string[]
  names: Record<string, string>
  events: ZoneEvent[]
  history: Record<string, { date: string; zone: string; action: string }[]>
  shares: { periods: string[]; series: Record<string, number[]> }
  state_legend: Record<'reg' | 'ltp', Record<string, { label: string; partial: boolean; color: string; base?: string; weight?: number }>>
  notes: string[]
}
export const fetchZones = () => cachedJson<Zones>('/zones', {}, 30 * 60_000, 40_000)

export type KnowledgeSource = { id: string; name: string; organization: string; url: string }
export type KnowledgeStep = { title: string; description: string; checks: string[] }
export type KnowledgeFlow = { id?: string; title: string; intro: string; steps: KnowledgeStep[]; pitfalls?: string[]; metrics?: { name: string; formula: string; meaning: string; caution: string }[]; source_ids: string[] }
export type Knowledge = {
  title: string; verified_at: string; scope_note: string; sources: KnowledgeSource[]
  glossary: { id: string; term: string; category: string; definition: string; why: string; source_ids: string[] }[]
  transactions: KnowledgeFlow[]; development: KnowledgeFlow; investment: KnowledgeFlow
}
export const fetchKnowledge = () => cachedJson<Knowledge>('/knowledge', {}, 30 * 60_000, 40_000)

export type UsageCount = { events: number; users?: number; sessions?: number }
export type UsageStats = {
  checked_at: string; days: number; source: string; period: { label: string; start_at: string; end_at: string }; notes: string[]; available: boolean
  totals: Record<string, UsageCount>; users: number; all_time: { events: number; users: number; since: string | null }
  downloads: { target: string; label: string; scope: string; format: string; downloads: number; users: number; last_at: string }[]
  views: {
    available: boolean; since: string | null; sessions: number; totals: Record<string, UsageCount>
    daily: { day_kst: string; event: string; events: number; sessions: number }[]
    indicators: { target: string; label: string; scope: string; views: number; sessions: number; last_at: string }[]
    policies: { target: string; title: string; agency: string; url: string; views: number; opens: number; sessions: number; last_at: string }[]
  }
}
export const fetchUsage = (days: number, signal?: AbortSignal) => getJson<UsageStats>('/usage', { days }, { signal, timeoutMs: 40_000 })
