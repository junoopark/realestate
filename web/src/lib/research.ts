// 연구 모형(/ai/forecast/research) 결과를 화면 여러 곳(홈 · 예측 지표 · 지역별 동향 · 지역 비교 · 보고서)에서 같은 방식으로 읽는 도구.
// 숫자는 GitHub Actions 가 연구 모형(model/)으로 계산해 올린 값 그대로다. 여기서는 고르고 이름을 붙이기만 한다.
import type { ResearchAlert, ResearchForecast, ResearchHorizon, ResearchRegion } from './api'
import { monthAfter } from './format'

export const RESEARCH_HORIZONS = [3, 6] as const
export type ResearchH = (typeof RESEARCH_HORIZONS)[number]

/** 경보 이름과 칩 색. 경보 = h개월 뒤 급등(+1% 이상)·급락(−1% 이하) 확률이 50% 이상. */
export const ALERT_LABEL: Record<ResearchAlert, readonly [string, string]> = { up: ['▲ 급등 경보', 'chip-tight'], mid: ['보통', 'chip-plain'], down: ['▼ 급락 경보', 'chip-ease'] }
export const alertMark = (alert: ResearchAlert | null | undefined) => (alert === 'up' ? ' ▲' : alert === 'down' ? ' ▼' : '')

/** 시도 하나의 예측. '전국'은 17개 시도 예측의 가중합(nation, 그런 실행에만 있다) */
export const regionOf = (data: ResearchForecast | null | undefined, name: string): ResearchRegion | null =>
  (name === '전국' ? data?.nation : data?.regions.find((item) => item.region === name)) ?? null
export const horizonOf = (region: ResearchRegion | null | undefined, h: number): ResearchHorizon | undefined => region?.horizons.find((item) => item.h === h)
/** 숫자를 공개한 기간만 (지역·기간마다 공개 여부가 다르다. 예: 세종은 6개월만 보류). */
export const publishedOf = (region: ResearchRegion | null | undefined) =>
  (region?.horizons ?? []).filter((item): item is ResearchHorizon & { point: number; change_pct: number } => item.published && item.point != null && item.change_pct != null)

/**
 * 변화율을 한 낱말로. backend/app/services/trend.py 의 trend_word 와 같은 눈금이다(월평균 변화율, 소수 둘째 자리로 반올림).
 * 홈의 '동향'과 '전망'이 같은 말로 읽히게 한다.
 */
const STEPS: [number, string][] = [[0.8, '큰 폭 상승'], [0.3, '상승'], [0.08, '완만한 상승'], [-0.08, '보합'], [-0.3, '완만한 하락'], [-0.8, '하락']]
export function trendWord(change: number, months: number): string {
  const monthly = Math.round((change / months) * 100) / 100
  const found = STEPS.find(([floor]) => (floor > 0 ? monthly >= floor : monthly > floor))
  return found ? found[1] : '큰 폭 하락'
}

/**
 * 차트에 이어 그릴 예측: 마지막 실제 달(basePeriod) 뒤로 가장 긴 공개 기간만큼 달을 늘리고, 예측이 있는 달(3·6개월 뒤)에만 값을 둔다.
 * 그 사이 달은 비워 둔다(연구 모형은 3·6개월 뒤만 계산한다). 차트는 빈 달을 건너 잇는다(ChartSeries.sparse).
 */
export function forecastTail(region: ResearchRegion | null | undefined, basePeriod: string) {
  const shown = publishedOf(region)
  const months = shown.length ? Math.max(...shown.map((item) => item.h)) : 0
  const periods = Array.from({ length: months }, (_, index) => monthAfter(basePeriod, index + 1))
  const at = (pick: (item: ResearchHorizon) => number | null | undefined) =>
    periods.map((_, index) => {
      const found = shown.find((item) => item.h === index + 1)
      return found ? (pick(found) ?? null) : null
    })
  return { shown, periods, point: at((item) => item.point), lo: at((item) => item.lo), hi: at((item) => item.hi) }
}
