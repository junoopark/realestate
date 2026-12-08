export const PRICE_INDICES = [
  { var: 'V001', key: 'rent', column: 'rent_yoy', name: '월세', title: '아파트 월세통합가격지수', color: 'var(--series-rent)' },
  { var: 'V026', key: 'jeonse', column: 'jeonse_yoy', name: '전세', title: '아파트 전세가격지수', color: 'var(--series-jeonse)' },
  { var: 'V002', key: 'sale', column: 'sale_yoy', name: '매매', title: '아파트 매매가격지수', color: 'var(--series-sale)' },
] as const

export type PriceFocus = (typeof PRICE_INDICES)[number]['key']
