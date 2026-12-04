// 사용자 시나리오. 홈에서 하나를 고르면 그 순서를 화면 위의 안내 줄로 따라갈 수 있다.
// 고른 시나리오는 이 탭에만 기억한다(sessionStorage). 서버로 보내지 않는다.
import { useSyncExternalStore } from 'react'

export type ScenarioStep = { to: string; match: string; label: string; hint: string }
export type Scenario = {
  id: 'policy' | 'fund' | 'rent' | 'move'
  who: string
  goal: string
  question: string
  steps: ScenarioStep[]
  asks: string[]
}

export const SCENARIOS: Scenario[] = [
  {
    id: 'policy', who: '정책 담당자', goal: '시장의 특이점을 찾고 정책 리스크를 점검합니다',
    question: '지금 어느 지역, 어느 지표가 평소와 다르게 움직이고 있나요?',
    steps: [
      { to: '/signals', match: '/signals', label: '시장 특이점', hint: '평소 범위를 벗어난 지표와 지역을 한 표로 봅니다' },
      { to: '/policy', match: '/policy', label: '정책 점검', hint: '대책별 체크포인트와 발표 뒤 지표 움직임을 봅니다' },
      { to: '/policy/zones', match: '/policy/zones', label: '규제지역', hint: '지정·해제 이력을 지도에서 확인합니다' },
      { to: '/ask?q=' + encodeURIComponent('10·15 대책은 앞선 대책과 어떻게 이어져?'), match: '/ask', label: 'AI에 확인', hint: '정책의 앞뒤 연결을 원문 근거로 확인합니다' },
    ],
    asks: ['10·15 대책은 앞선 대책과 어떻게 이어져?', '최근 1년 사이 공급 정책은 어떻게 바뀌었어?', '계약갱신청구권은 언제 시행됐어?'],
  },
  {
    id: 'fund', who: '기관 투자자', goal: '검토할 지역의 보고서 초안을 만듭니다',
    question: 'RFP를 받은 지역의 상황, 정책 현황, 주의할 점은 무엇인가요?',
    steps: [
      { to: '/region/report', match: '/region/report', label: '지역 검토 보고서', hint: '상황·정책·주의할 점을 한 장으로 정리합니다' },
      { to: '/region/compare', match: '/region/compare', label: '다른 지역과 비교', hint: '17개 시도 가운데 어디쯤인지 봅니다' },
      { to: '/dashboard', match: '/dashboard', label: '원자료', hint: '지표별 시계열을 보고 내려받습니다' },
      { to: '/learn#investment', match: '/learn', label: '검토 틀', hint: '개발·투자 검토 단계와 평가 지표를 확인합니다' },
    ],
    asks: ['PF 지원은 얼마나 늘었어?', '8·13 대책 내용이 뭐야?', 'DSCR이 뭐야?'],
  },
  {
    id: 'rent', who: '월세 투자자', goal: '월세 수익 관점에서 지역과 정책을 살핍니다',
    question: '월세를 받으려면 어느 지역이 어떤 상황이고, 어떤 정책을 알아야 하나요?',
    steps: [
      { to: '/region/compare?view=rent', match: '/region/compare', label: '지역 비교', hint: '전월세전환율, 월세 수급, 월세 흐름을 나란히 봅니다' },
      { to: '/region', match: '/region', label: '지역 브리핑', hint: '관심 지역의 흐름을 자세히 봅니다' },
      { to: '/forecast', match: '/forecast', label: '월세 예측', hint: '3개월 뒤 범위와 경보 단계를 봅니다' },
      { to: '/policy?cat=' + encodeURIComponent('임대차'), match: '/policy', label: '임대 정책', hint: '임대차와 대출 규칙을 확인합니다' },
    ],
    asks: ['전월세전환율이 뭐야?', '서울 월세는 요즘 어떻고 관련 정책은 뭐가 있어?', '전세사기 피해자 지원은 어떻게 돼?'],
  },
  {
    id: 'move', who: '이사를 앞둔 분', goal: '옮겨 갈 지역의 흐름을 보고 거주 형태를 정합니다',
    question: '세종으로 옮긴다면 매매·전세·월세는 어떻게 움직였고, 무엇을 비교해야 하나요?',
    steps: [
      { to: '/region?region=' + encodeURIComponent('세종'), match: '/region', label: '지역 흐름', hint: '매매·전세·월세가 2016년부터 어떻게 움직였는지 봅니다' },
      { to: '/region?region=' + encodeURIComponent('세종') + '#cost', match: '/region', label: '전세·월세 비교', hint: '같은 집을 전세와 월세로 살 때의 한 달 비용을 계산합니다' },
      { to: '/learn#transactions', match: '/learn', label: '계약 절차', hint: '매매·전세·월세 계약에서 확인할 것을 봅니다' },
      { to: '/ask?q=' + encodeURIComponent('세종 전세는 요즘 어때?'), match: '/ask', label: 'AI에 묻기', hint: '지표와 정책을 함께 물어봅니다' },
    ],
    asks: ['세종 전세는 요즘 어때?', '전세가율이 뭐야?', '전세 계약할 때 뭘 확인해야 해?'],
  },
]

const KEY = 'khmi_scenario'
const listeners = new Set<() => void>()

function read(): Scenario['id'] | null {
  try {
    const value = sessionStorage.getItem(KEY)
    return SCENARIOS.some((scenario) => scenario.id === value) ? (value as Scenario['id']) : null
  } catch {
    return null
  }
}

export function setScenario(id: Scenario['id'] | null) {
  try {
    if (id) sessionStorage.setItem(KEY, id)
    else sessionStorage.removeItem(KEY)
  } catch {
    // 저장소가 막혀 있으면 안내 줄 없이 그대로 쓴다.
  }
  listeners.forEach((listener) => listener())
}

const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** 지금 따라가는 시나리오 (없으면 null). */
export function useScenario(): Scenario | null {
  const id = useSyncExternalStore(subscribe, read, () => null)
  return SCENARIOS.find((scenario) => scenario.id === id) ?? null
}

/** 지금 주소가 시나리오의 몇 번째 단계인지. 주소가 가장 길게 맞는 단계를 고른다. */
export function currentStep(scenario: Scenario, pathname: string): number {
  let best = -1
  let length = -1
  scenario.steps.forEach((step, index) => {
    const hit = pathname === step.match || pathname.startsWith(step.match + '/')
    if (hit && step.match.length > length) {
      best = index
      length = step.match.length
    }
  })
  return best
}
