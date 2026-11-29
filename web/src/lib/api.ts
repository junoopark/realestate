// 서버 호출 한 곳. 화면은 같은 출처의 /api/… 만 부른다 (개발: Vite 프록시, 배포: Vercel rewrite).
// LLM 키는 서버에만 있고 이 파일에는 주소와 응답 모양만 있다.

export const SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'] as const
export type Sido = (typeof SIDO)[number]
export const WINDOWS = [3, 6, 12] as const
export type WindowMonths = (typeof WINDOWS)[number]

export type ApiErrorKind = 'network' | 'timeout' | 'notfound' | 'server'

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

type Params = Record<string, string | number>

export async function getJson<T>(path: string, params: Params = {}, options: { signal?: AbortSignal; timeoutMs?: number } = {}): Promise<T> {
  const query = new URLSearchParams(Object.entries(params).map(([key, value]) => [key, String(value)])).toString()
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
    const response = await fetch(`/api${path}${query ? `?${query}` : ''}`, { signal: timeout.signal, headers: { Accept: 'application/json' } })
    if (!response.ok) {
      const detail = await response.json().then((body) => (typeof body?.detail === 'string' ? body.detail : null), () => null)
      if (response.status === 404) throw new ApiError('notfound', detail ?? '자료가 없습니다.', 404)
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

// ── /ai/region ───────────────────────────────────────────────────────────

export type RegionRow = { key: string; var: string; name: string; label: string; period: string; now: string; change: string; rank: number | null; of: number | null }
export type Fact = { id: string; text: string }
export type RegionSource = { var: string; label: string; source: string; source_name: string; url: string; period: string | null }

export type RegionFacts = {
  region: string
  window_months: number
  period: string
  headline: { word: string; now: string; change: string; direction: number; monthly: string; rank: number; of: number; average: string }
  rows: RegionRow[]
  facts: Fact[]
  sources: RegionSource[]
  data_fetched_at: string | null
  notes: string[]
}

export type RegionBrief = {
  region: string
  window_months: number
  period: string
  sentences: { text: string; facts: string[] }[]
  source: 'llm' | 'rule'
  verified: boolean
  attempts: number
  model: string | null
  note: string | null
  problems: string[]
  usage: { seconds: number; prompt_tokens: number; completion_tokens: number } | null
  generated_at: string
}

export const fetchRegionFacts = (region: string, months: number, signal?: AbortSignal) =>
  getJson<RegionFacts>('/ai/region/facts', { region, months }, { signal })

// 모델을 최대 두 번 부를 수 있어(각 20초 한도) 넉넉히 기다린다.
export const fetchRegionBrief = (region: string, months: number, signal?: AbortSignal) =>
  getJson<RegionBrief>('/ai/region/brief', { region, months }, { signal, timeoutMs: 60_000 })

// ── /indicators (운영 지표 API) ───────────────────────────────────────────

type Metric = { var: string; scope: string; periods: string[]; series: Record<string, (number | null)[]> }

/** 한 지역의 여러 지표 시계열. 응답이 어느 지역 것인지 함께 돌려줘, 조건을 바꾸는 사이에 다른 지역 이름이 붙지 않게 한다. */
export type RegionSeries = { region: string; periods: string[]; values: Record<string, (number | null)[]> }

export async function fetchSeries(vars: string[], region: string, start: string, signal?: AbortSignal): Promise<RegionSeries> {
  const bundle = await getJson<{ metrics: Metric[] }>('/indicators/bundle', { vars: vars.join(','), regions: region, start }, { signal })
  // 같은 변수가 시도·서울 구 단위로 함께 오므로 시도 계열만 쓴다.
  const metrics = bundle.metrics.filter((metric) => metric.scope === 'sido' && metric.series[region])
  return {
    region,
    periods: metrics[0]?.periods ?? [],
    values: Object.fromEntries(metrics.map((metric) => [metric.var, metric.series[region]])),
  }
}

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
  usage: { seconds: number; prompt_tokens: number; completion_tokens: number } | null
  retrieval: { top_score: number; min_score: number; count: number } | null
  generated_at: string
}

export async function askQuestion(question: string, signal?: AbortSignal): Promise<AskResult> {
  const timeout = new AbortController()
  let timedOut = false
  // 임베딩 1번 + 모델 최대 2번(각 20초 한도)이라 넉넉히 기다린다.
  const timer = setTimeout(() => {
    timedOut = true
    timeout.abort()
  }, 70_000)
  const cancel = () => timeout.abort()
  signal?.addEventListener('abort', cancel)
  try {
    const response = await fetch('/api/ai/ask', {
      method: 'POST',
      signal: timeout.signal,
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ question }),
    })
    if (!response.ok) {
      const detail = await response.json().then((body) => (typeof body?.detail === 'string' ? body.detail : null), () => null)
      const fallback = response.status === 422 ? '질문은 2자 이상 300자 이하로 입력해 주세요.' : `서버가 요청을 처리하지 못했습니다 (HTTP ${response.status}).`
      throw new ApiError('server', detail ?? fallback, response.status)
    }
    return (await response.json()) as AskResult
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (signal?.aborted) throw error
    if (timedOut) throw new ApiError('timeout', '응답이 너무 오래 걸립니다. 잠시 뒤 다시 시도해 주세요.')
    throw new ApiError('network', '서버에 연결하지 못했습니다. 인터넷 연결이나 서버 상태를 확인해 주세요.')
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', cancel)
  }
}
