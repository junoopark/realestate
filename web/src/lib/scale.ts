// 양방향 색 단계: 상승은 파랑, 하락은 빨강, 0 근처는 회색. 방향마다 4단계이고 단계 폭은 가장 큰 변화폭으로 정한다.
// 색 값은 tokens.css 의 --div-* (라이트·다크 각각 정한 값)이다.
import { fmtAxis } from './format'

export type Step = { step: number; color: string }
export type LegendItem = { color: string; label: string }

const niceStep = (value: number) => {
  const magnitude = 10 ** Math.floor(Math.log10(value))
  return [1, 2, 2.5, 5, 10].map((k) => k * magnitude).find((size) => size >= value) ?? 10 * magnitude
}

/** step: -4…-1 하락, 0 보합, 1…4 상승. */
export const stepColor = (step: number) => (step === 0 ? 'var(--div-0)' : step > 0 ? `var(--div-p${Math.min(4, step)})` : `var(--div-n${Math.min(4, -step)})`)

export function divergingScale(values: (number | null | undefined)[], unit = '%') {
  const numbers = values.filter((value): value is number => value != null && Number.isFinite(value))
  const maxAbs = Math.max(...numbers.map(Math.abs), 0) || 1
  const size = niceStep(maxAbs / 4)
  const zeroBand = size / 10
  const stepOf = (value: number) => (Math.abs(value) < zeroBand ? 0 : Math.sign(value) * (Math.min(3, Math.floor(Math.abs(value) / size)) + 1))
  const low = (k: number) => fmtAxis(k === 0 ? zeroBand : size * k)
  const legend: LegendItem[] = []
  const used = new Set(numbers.map(stepOf))
  for (let k = 3; k >= 0; k--) if (used.has(-(k + 1))) legend.push({ color: stepColor(-(k + 1)), label: k === 3 ? `−${fmtAxis(size * 3)}${unit} 이하` : `−${low(k)}~${fmtAxis(size * (k + 1))}${unit}` })
  if (used.has(0)) legend.push({ color: stepColor(0), label: `±${fmtAxis(zeroBand)}${unit} 미만` })
  for (let k = 0; k <= 3; k++) if (used.has(k + 1)) legend.push({ color: stepColor(k + 1), label: k === 3 ? `+${fmtAxis(size * 3)}${unit} 이상` : `+${low(k)}~${fmtAxis(size * (k + 1))}${unit}` })
  return { stepOf, colorOf: (value: number) => stepColor(stepOf(value)), legend, maxAbs }
}

/** 표준화 점수(z)의 색 단계: ±1 미만은 평소 범위로 본다. */
export const zStep = (z: number) => (Math.abs(z) < 1 ? 0 : Math.sign(z) * Math.min(4, Math.floor(Math.abs(z))))
