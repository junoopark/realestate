// 지표 계열 계산과 설명 문장. 기존 대시보드(frontend/js/charts.js · notes.js · factors.js)의 규칙을 옮겼다.
// 문장의 숫자는 모두 지표 API 값으로 계산한다. 원인·전망은 쓰지 않고, 해석은 데이터사전의 '예상 부호'만 근거로 한다.
import { displayUnit, fmtChange, fmtValue, monthAfter, periodLabel, type ChangeMode } from './format'

export type Freq = 'M' | 'Q' | 'H' | 'A'
export type Scope = 'sido' | 'gu' | 'seoul' | 'nation'
export type Comparison = 'yoy' | 'mom'

/** /indicators/bundle 의 계열 하나. */
export type Metric = {
  var: string
  column?: string
  label: string
  unit: string
  freq: Freq
  scope: Scope
  periods: string[]
  series: Record<string, (number | null)[]>
  source?: string
  source_name?: string
  source_url?: string
  method?: string | null
  release?: string | null
  item?: string | null
  filled?: number | null
  provisional_from?: string | null
  live?: boolean
  fetched_at?: string | null
  stale?: boolean
}

export type Bundle = {
  generated: string
  origin: string
  regions: { sido: string[]; gu: string[]; nation?: string[] }
  aliases: Record<string, string>
  panel?: { generated?: string; loaded_at?: string; source_note?: string }
  metrics: Metric[]
}

/** drivers.json 의 변수(데이터사전 항목). */
export type Variable = {
  id: string
  name: string
  driver: string
  sign?: string | null
  lead?: string | null
  leakage?: string | null
  transform?: string | null
  period?: string | null
  freq?: string | null
  release?: string | null
  region?: string | null
  source?: string | null
  code?: string | null
}

export type Driver = {
  id: string
  no: number
  name: string
  short: string
  question: string
  subareas: string[]
  principle: string
  description: string
  scope: string
  lit: string
}

export const YOY_LAG: Record<Freq, number> = { M: 12, Q: 4, H: 2, A: 1 }
export const FREQ_NAME: Record<Freq, string> = { M: '월', Q: '분기', H: '반기', A: '연' }
const RECENT: Record<Freq, number> = { M: 36, Q: 12, H: 6, A: 3 } // '최근 3년'의 관측 개수

/** 비율(%)·음수가 있는 계열은 차이(%p 또는 같은 단위), 그 밖은 증감률(%). */
export function yoyMode(metric: Metric): ChangeMode {
  if (metric.unit === '%' || metric.unit === '연%') return 'diff-pp'
  const hasNonPositive = Object.values(metric.series).some((values) => values.some((value) => value != null && value <= 0))
  return hasNonPositive ? 'diff' : 'pct'
}

function changeBetween(value: number | null | undefined, previous: number | null | undefined, mode: ChangeMode): number | null {
  if (value == null || previous == null) return null
  if (mode === 'pct') return previous === 0 ? null : (value / previous - 1) * 100
  return value - previous
}

export function changeSeries(values: (number | null)[], lag: number, mode: ChangeMode): (number | null)[] {
  return values.map((value, index) => changeBetween(value, values[index - lag], mode))
}

/** 공표 시점은 오름차순이다. 중간 달이 빠졌을 때 이전 관측을 전월 값으로 쓰지 않는다. */
function previousMonthValue(metric: Metric, values: (number | null)[], index: number) {
  if (metric.freq !== 'M' || index === 0 || metric.periods[index - 1] !== monthAfter(metric.periods[index], -1)) return null
  return values[index - 1]
}

export function monthChangeSeries(metric: Metric, values: (number | null)[], mode = yoyMode(metric)): (number | null)[] {
  return metric.periods.map((_, index) => changeBetween(values[index], previousMonthValue(metric, values, index), mode))
}

/** 잠정 구간이 시작되는 위치 (없으면 계열 길이). 실거래 신고건수처럼 최근 값이 아직 바뀌는 계열. */
export function provisionalIndex(metric: Metric, periods: string[] = metric.periods): number {
  if (!metric.provisional_from) return periods.length
  const index = periods.indexOf(metric.provisional_from)
  return index < 0 ? periods.length : index
}

export type Latest = { value: number; period: string; change: number | null; mode: ChangeMode }

/** 마지막 확정 값과 그 시점, 선택한 비교 기간의 변화 (잠정 구간은 건너뛴다). */
export function latestOf(metric: Metric, region: string, comparison: Comparison = 'yoy'): Latest | null {
  const values = metric.series[region] ?? []
  for (let index = provisionalIndex(metric) - 1; index >= 0; index--) {
    const value = values[index]
    if (value == null) continue
    const previous = comparison === 'mom' ? previousMonthValue(metric, values, index) : values[index - YOY_LAG[metric.freq]]
    const mode = yoyMode(metric)
    return { value, period: metric.periods[index], change: changeBetween(value, previous, mode), mode }
  }
  return null
}

export function changeName(metric: Metric, comparison: Comparison = 'yoy') {
  if (comparison === 'mom') return '전월 대비'
  return metric.freq === 'M' ? '전년동월 대비' : '전년동기 대비'
}

/** 지역 단위(시도/서울 구)에 맞는 계열을 고른다. 없으면 다른 단위로 대신하고 그 사실을 알린다. */
export function metricsFor(bundle: Bundle, varId: string, mode: 'sido' | 'gu') {
  const id = bundle.aliases?.[varId] ?? varId
  const all = bundle.metrics.filter((metric) => metric.var === id)
  const prefer: Scope[] = mode === 'gu' ? ['gu', 'seoul', 'nation'] : ['sido', 'nation']
  const fallback: Scope[] = mode === 'gu' ? ['sido'] : ['seoul', 'gu']
  let list = all.filter((metric) => prefer.includes(metric.scope))
  // 시도 계열이 있는 변수(가격지수)에 따로 수집한 전국 계열이 붙어 와도, 시도 보기에는 시도 계열만 쓴다
  if (mode === 'sido' && list.some((metric) => metric.scope === 'sido')) list = list.filter((metric) => metric.scope === 'sido')
  let substituted = false
  if (!list.length) {
    list = all.filter((metric) => fallback.includes(metric.scope))
    substituted = list.length > 0
  }
  const last = (metric: Metric) => metric.periods[metric.periods.length - 1]
  list = [...list].sort((a, b) => (last(a) < last(b) ? 1 : last(a) > last(b) ? -1 : 0))
  return { list, substituted, alias: id !== varId ? id : null }
}

/** 기간 필터: 계열의 마지막 시점에서 N년 전까지. */
export function sliceYears<T>(periods: string[], rows: T[][], years: number): { periods: string[]; rows: T[][] } {
  if (!Number.isFinite(years) || !periods.length) return { periods, rows }
  const lastYear = Number(periods[periods.length - 1].slice(0, 4))
  const start = Math.max(0, periods.findIndex((period) => Number(period.slice(0, 4)) > lastYear - years))
  return { periods: periods.slice(start), rows: rows.map((row) => row.slice(start)) }
}

const PREFIX = /^(국토부실거래|주민등록인구|인구이동|주택건설|소비자동향조사|부동산원|경제활동인구조사|임대주택공급)\s*/
const SUFFIX = /\((구지수연결|권역역산 학습용)\)$/
export const shortLabel = (metric: Metric) => metric.label.replace(PREFIX, '').replace(SUFFIX, '')

export function metricTitle(metric: Metric): string {
  const unit = displayUnit(metric.unit)
  return unit && !unit.includes('=') ? `${metric.label} (${unit})` : metric.label
}

/** 최근 3년 안에서 최신값의 위치. */
export function recentPosition(metric: Metric, region: string): string | null {
  const values = (metric.series[region] ?? []).slice(0, provisionalIndex(metric))
  const window = values.slice(-RECENT[metric.freq]).filter((value): value is number => value != null)
  if (window.length < 3) return null
  const last = window[window.length - 1]
  const low = Math.min(...window)
  const high = Math.max(...window)
  if (high === low) return null
  if (last === high) return '최근 3년 최고'
  if (last === low) return '최근 3년 최저'
  const position = (last - low) / (high - low)
  return position >= 2 / 3 ? '최근 3년 범위의 상단' : position <= 1 / 3 ? '최근 3년 범위의 하단' : '최근 3년 범위의 중간'
}

/** 최근 3개 관측(월이면 3개월) 동안의 방향. */
export function recentDirection(metric: Metric, region: string): string | null {
  const values = (metric.series[region] ?? []).slice(0, provisionalIndex(metric)).filter((value): value is number => value != null)
  if (values.length < 4) return null
  const before = values[values.length - 4]
  const now = values[values.length - 1]
  const span = `최근 3${{ M: '개월', Q: '분기', H: '반기', A: '년' }[metric.freq]}`
  if (Math.abs(now - before) <= Math.abs(before) * 0.001) return `${span} 보합`
  return `${span} ${now > before ? '상승' : '하락'}`
}

/** 데이터사전 예상 부호로 읽은 방향: +는 값이 오를 때 월세 리스크가 커지는 쪽, -는 그 반대. */
function signReading(variable: Variable | undefined, change: number | null): string | null {
  if (!variable?.sign || change == null || change === 0) return null
  if (variable.sign === '±' || variable.sign === '+/-') return '예상 부호가 ±라 방향 해석은 국면에 따라 달라집니다.'
  const riskUp = variable.sign === '+' ? change > 0 : change < 0
  return `데이터사전 예상 부호(${variable.sign}) 기준으로는 월세 리스크를 ${riskUp ? '키우는' : '낮추는'} 쪽의 변화입니다.`
}

export type Description = { headline: string; body: string[]; latest: Latest | null }

/** 차트 한 개의 머리기사와 본문 문장들. */
export function describe(variable: Variable | undefined, metric: Metric, region: string, comparison: Comparison = 'yoy'): Description {
  const latest = latestOf(metric, region, comparison)
  const name = shortLabel(metric)
  if (!latest) return { headline: `${region} ${name}: 이 기간에 값이 없습니다`, body: [], latest: null }
  const value = fmtValue(latest.value, metric.unit)
  const change = latest.change != null ? `${changeName(metric, comparison)} ${fmtChange(latest.change, latest.mode, metric.unit)}` : null
  const position = recentPosition(metric, region)
  const extreme = position === '최근 3년 최고' || position === '최근 3년 최저'
  const headline = `${region} ${name} ${value}${change ? `, ${change}` : ''}${extreme ? ` (${position})` : ''}`
  const facts = [`${periodLabel(latest.period, true)} 기준 ${value}`]
  if (change) facts.push(change)
  const direction = recentDirection(metric, region)
  if (direction) facts.push(direction)
  const body = [`${facts.join(', ')}입니다.`]
  if (position && !extreme) body.push(`현재 수준은 ${position}에 있습니다.`)
  const reading = signReading(variable, latest.change)
  if (reading) body.push(reading)
  return { headline, body, latest }
}

/** 변수 설명 (데이터사전 항목을 문장으로). */
export function variableProse(variable: Variable): string {
  const parts: string[] = []
  if (variable.sign === '+') parts.push('값이 오르면 월세 리스크가 커지는 방향(+)으로 분류합니다.')
  else if (variable.sign === '-') parts.push('값이 오르면 월세 리스크가 줄어드는 방향(−)으로 분류합니다.')
  else if (variable.sign) parts.push('국면에 따라 방향이 달라지는 변수(±)로 분류합니다.')
  if (variable.lead) parts.push(`기대 선행성은 ${variable.lead}입니다.`)
  if (variable.transform) parts.push(`분석 때는 ${variable.transform} 형태로 가공해 쓰기를 권장합니다.`)
  if (variable.leakage && variable.leakage !== '낮음') parts.push(`목표변수와 같은 달 값을 쓰면 정보 누출(Leakage) 위험이 ${variable.leakage}입니다.`)
  return parts.join(' ')
}

/** 값이 어디서 왔는지: 매일 수집하는 계열(live)은 KHMI DB, 공표가 끝나 처음 적재값만 쓰는 계열은 전처리본. */
export const dataBase = (metric: Metric | undefined) => (metric?.live ? 'KHMI DB(Open API 매일 갱신)' : 'DFMBA 전처리본(1차_결측보완)')

export function sourceLine(variable: Variable | undefined, metric: Metric | undefined): string {
  const source = (metric?.source || variable?.source || '').split(/\s*[/|]\s*/)[0]
  return `자료: ${source ? `${source}, ` : ''}${dataBase(metric)}`
}
