// 숫자·기간 표기 규칙. 기존 대시보드(frontend/js/charts.js)의 규칙을 그대로 옮겼다 — 같은 값은 어느 화면에서나 같은 모양으로 보인다.

/** 큰 단위는 읽기 쉬운 단위로 바꿔 보여 준다 (값 자체는 바꾸지 않고 표시만). */
const UNIT_SCALE: Record<string, { div: number; unit: string }> = {
  십억원: { div: 1000, unit: '조원' },
  천불: { div: 100000, unit: '억달러' },
  원: { div: 10000, unit: '만원' },
}

export const displayUnit = (unit: string) => UNIT_SCALE[unit]?.unit ?? unit
export const scaleValue = (value: number, unit: string) => (UNIT_SCALE[unit] ? value / UNIT_SCALE[unit].div : value)

export function fmtNumber(value: number | null | undefined, digits?: number): string {
  if (value == null || Number.isNaN(value)) return '–'
  const abs = Math.abs(value)
  // 건수·인구처럼 정수인 값은 소수점 없이, 그 밖은 크기에 따라 0~2자리
  const d = digits ?? (Number.isInteger(value) || abs >= 1000 ? 0 : abs >= 100 ? 1 : 2)
  return value.toLocaleString('ko-KR', { minimumFractionDigits: d, maximumFractionDigits: d })
}

export function fmtValue(value: number | null | undefined, unit: string): string {
  if (value == null) return '–'
  const u = displayUnit(unit)
  const text = fmtNumber(scaleValue(value, unit))
  if (!u || u.includes('=')) return text // 2020=100 같은 기준 표기는 값 옆에 붙이지 않는다
  return `${text}${u.startsWith('연%') || u === '%' ? '%' : ` ${u}`}`
}

export type ChangeMode = 'pct' | 'diff-pp' | 'diff'

export function fmtChange(value: number | null | undefined, mode: ChangeMode, unit: string): string {
  if (value == null) return '–'
  const sign = value > 0 ? '+' : value < 0 ? '−' : '±'
  const abs = Math.abs(value)
  if (mode === 'pct') return `${sign}${fmtNumber(abs, 1)}%`
  if (mode === 'diff-pp') return `${sign}${fmtNumber(abs, 2)}%p`
  return `${sign}${fmtValue(abs, unit)}`
}

/** '+2.1%' · '−0.4%' · '0.0%'. 0 으로 반올림되면 부호를 붙이지 않는다. */
export function signed(value: number | null | undefined, digits = 1, suffix = '%'): string {
  if (value == null || Number.isNaN(value)) return '–'
  const rounded = Number(value.toFixed(digits))
  const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : ''
  return `${sign}${Math.abs(rounded).toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits })}${suffix}`
}

/** 기간 표기: 2026-08 → 26.08 / 2026년 8월, 2026Q2 → 26.2Q / 2026년 2분기, 2026H1 → 26.상 / 2026년 상반기, 2024 → 2024 / 2024년 */
export function periodLabel(period: string, long = false): string {
  if (/^\d{4}-\d{2}$/.test(period)) return long ? `${period.slice(0, 4)}년 ${Number(period.slice(5))}월` : `${period.slice(2, 4)}.${period.slice(5)}`
  if (/Q\d$/.test(period)) return long ? `${period.slice(0, 4)}년 ${period.slice(-1)}분기` : `${period.slice(2, 4)}.${period.slice(-1)}Q`
  if (/H\d$/.test(period)) {
    const half = period.endsWith('1') ? '상' : '하'
    return long ? `${period.slice(0, 4)}년 ${half}반기` : `${period.slice(2, 4)}.${half}`
  }
  return long ? `${period}년` : period
}

/** 월 기간(YYYY-MM)의 k개월 뒤: monthAfter('2026-10', 3) → '2027-01'. */
export function monthAfter(period: string, k: number): string {
  const ord = Number(period.slice(0, 4)) * 12 + Number(period.slice(5, 7)) - 1 + k
  return `${Math.floor(ord / 12)}-${String((ord % 12) + 1).padStart(2, '0')}`
}

/** 한 해에 기간이 몇 번 있는지와, 그 단위로 센 순서 번호 (x축 눈금을 연 경계에 맞추는 데 쓴다). */
export function periodOrdinal(period: string): { perYear: number; ord: number } {
  const year = Number(period.slice(0, 4))
  if (/^\d{4}-\d{2}$/.test(period)) return { perYear: 12, ord: year * 12 + Number(period.slice(5)) - 1 }
  if (/[QH]\d$/.test(period)) {
    const perYear = period.includes('Q') ? 4 : 2
    return { perYear, ord: year * perYear + Number(period.slice(-1)) - 1 }
  }
  return { perYear: 1, ord: year }
}

/** 눈금을 1·2·2.5·5 단위의 깔끔한 수로 잡는다. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  if (min === max) {
    const pad = Math.abs(min) * 0.05 || 1
    min -= pad
    max += pad
  }
  const raw = (max - min) / count
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? 10 * magnitude
  const low = Math.floor(min / step) * step
  const high = Math.ceil(max / step) * step
  const ticks: number[] = []
  for (let value = low; value <= high + step / 2; value += step) ticks.push(Number(value.toFixed(10)))
  return ticks
}

export const fmtAxis = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 2 })

export const dateText = (value: string | null | undefined) =>
  value && value.length >= 10 ? `${value.slice(0, 4)}년 ${Number(value.slice(5, 7))}월 ${Number(value.slice(8, 10))}일` : (value ?? '')

export const dateDots = (value: string | null | undefined) => (value && value.length >= 10 ? `${value.slice(0, 4)}.${Number(value.slice(5, 7))}.${Number(value.slice(8, 10))}` : (value ?? ''))

/** 서버의 UTC 시각을 한국 시간 'YYYY-MM-DD HH:mm' 으로. */
export function kstText(value: string | null | undefined): string {
  if (!value) return ''
  const time = new Date(value)
  if (Number.isNaN(time.getTime())) return value
  return new Date(time.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}
