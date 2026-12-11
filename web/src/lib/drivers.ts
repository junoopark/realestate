// 부동산 가격 동인(동인별 기여도) 그림이 함께 쓰는 이름·색·숫자 꼴.

/** 동인마다 색을 고정한다(색은 동인을 따른다). 6개 동인 · 지역 특성은 tokens.css 의 --drv-1…7.
 *  자기 추세(월세지수 자신의 과거 변화)는 몫이 가장 크지만 설명이 아니라 관성이라 무채색 슬레이트(--drv-momentum)로 두고,
 *  기준값(학습 기간 평균 예측)은 그보다 옅은 회색(--drv-base)으로 둔다. 색 있는 동인이 앞에, 무채색 둘이 뒤에 선다. */
const HUES = ['demand', 'supply', 'finance', 'rental', 'trigger', 'macro', 'region']
export const driverColor = (id: string) => (id === 'momentum' ? 'var(--drv-momentum)' : `var(--drv-${HUES.indexOf(id) + 1})`)
export const BASE_NAME = '기준값'
export const BASE_FILL = 'var(--drv-base)'

/** %p 꼴: +1.23 · −0.45 (빼기 기호는 U+2212) */
export const pp = (value: number | null | undefined, digits = 2) =>
  value == null ? '–' : `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value).toFixed(digits)}`
