// About(사이트 소개): 왜 만들었나 → 어떻게 쓰나 → 어떤 자료를 쓰나 → 구조와 AI → 개인정보와 보안 → 만든 사람.
// 처음 온 사람이 읽는 화면이다. 서비스를 쓰는 데 필요한 것만 짧게 적고, 만든 과정의 기록(설계 판단, 측정값, 고친 것, 한계)은
// 개발 기록(/about/notes, 메뉴에는 없고 이 화면 맨 아래에서만 간다)에 따로 둔다. 화면에는 사용자 유형을 적지 않고 '하려는 일'로 적는다.
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Architecture, Flow, Part, Points, Rows, StackTable } from '../components/AboutParts'
import { SubNav } from '../components/Layout'
import { ErrorBox, Loading } from '../components/States'
import { cachedJson, fetchIndicatorStatus, fetchPolicies, type PolicySource } from '../lib/api'
import { kstText } from '../lib/format'
import { useApi } from '../lib/useApi'

const REPO = 'https://github.com/junoopark/realestate'

const TOC: [string, string, string][] = [
  ['intro', '왜 만들었나', '풀려는 문제, 다른 서비스와 다른 점, 지키는 원칙과 비기능 요구사항'],
  ['ux', '어떻게 쓰나', '메뉴 네 개, 하려는 일에 따라 볼 화면, 보여 주는 방식, 막혔을 때'],
  ['data', '어떤 자료를 쓰나', '출처, 끊기지 않게 갱신하는 법, 정책 발표를 고르는 기준, 품질'],
  ['ai', '구조와 AI', '전체 구조, AI가 하는 일, 틀린 문장을 막는 방법'],
  ['privacy', '개인정보와 보안', '무엇을 기록하고 어떻게 지키는지'],
  ['team', '만든 사람과 주소', '팀, 서비스, API 문서, 저장소'],
]

// ── 1. 왜 만들었나 ─────────────────────────────────────────
const PROBLEMS = [
  ['통계가 흩어져 있습니다', '가격과 수급은 한국부동산원, 금리는 한국은행, 인구와 공급은 통계청에 있습니다. 기관마다 지역 구분, 단위, 발표 주기가 달라 직접 맞춰야 비교할 수 있습니다.'],
  ['정책이 자주 나옵니다', '국토교통부, 금융위원회, 행정안전부가 수시로 발표합니다. 뉴스 제목만으로는 누구에게, 언제부터, 어떤 조건으로 적용되는지 알기 어렵습니다.'],
  ['앞뒤 맥락이 끊겨 있습니다', '새 대책이 이전 대책과 어떻게 이어지는지, 그 무렵 지표가 어떻게 움직였는지를 한곳에서 보기 어렵습니다.'],
]

const IDEA: [string, string][] = [
  ['모읍니다', '공공 통계는 매일, 정책 발표는 6시간마다 자동으로 받습니다.'],
  ['먼저 분석합니다', '지역별 동향, 3·6개월 예측, 정책 기조를 미리 계산해 첫 화면에 보여 줍니다. 평소와 다른 움직임은 ‘시장 특이점’에 모읍니다.'],
  ['물으면 답합니다', '정책, 용어, 지역 지표를 물으면 모아 둔 자료에서 근거를 찾아 번호를 붙여 답합니다.'],
]

const COMPARE: ReactNode[][] = [
  [<>공공 통계 사이트<small>R-ONE · ECOS · KOSIS</small></>, '원자료가 정확하고 자세합니다.', '기관마다 따로 찾아 지역과 기간을 직접 맞춰야 하고, 정책과 이어 보기 어렵습니다.'],
  [<>시세 · 매물 서비스<small>포털, 부동산 앱</small></>, '단지별 시세와 매물을 빠르게 봅니다.', '단지와 매물이 중심입니다. 지역 전체의 흐름과 정책을 함께 읽는 용도와는 다릅니다.'],
  [<>범용 AI 챗봇</>, '무엇이든 자연스러운 문장으로 답합니다.', '답 속 숫자가 어느 기관의 몇 월 자료인지 확인하기 어렵고, 틀린 숫자를 그럴듯하게 말할 수 있습니다.'],
  [<>KHMI</>, '공공 통계와 공식 발표를 한곳에서 같은 기준으로 봅니다. 숫자는 코드가 계산하고, AI 문장은 검사를 통과해야 나갑니다.', '단지별 시세와 매물은 다루지 않습니다. 통계는 시도 단위까지 봅니다(서울은 구 3곳). 규제지역은 시군구로 봅니다.'],
]

const PRINCIPLES = [
  ['숫자는 코드가 계산합니다', 'AI는 서버가 계산한 숫자로 문장만 씁니다. 표와 차트의 값, 순위, 특이점, 예측은 모두 코드가 만듭니다.'],
  ['문장은 검사를 통과해야 나갑니다', '문장 속 숫자·부호·비교·기준 시점을 근거와 대조합니다. 틀리면 한 번만 다시 쓰게 하고, 그래도 틀리면 AI 문장 대신 근거를 그대로 보여 주고 그 사실을 표시합니다.'],
  ['전망은 예측 모델 결과만 옮깁니다', '연구 모형의 결과만 보여 줍니다. 백테스트에서 직전 값 유지보다 오차가 작았던 지역·기간만 공개하고, 80% 범위와 지난 성적을 함께 보여 줍니다.'],
  ['사고팔 시점은 추천하지 않습니다', '판단에 쓸 지표와 정책 조건만 정리합니다. 어느 지역이 낫다는 순위도 매기지 않습니다.'],
  ['자료에 없으면 멈춥니다', '‘KHMI에게 묻기’는 가까운 자료가 없으면 추측하지 않고 찾지 못했다고 답합니다. 답에는 근거 번호를 붙이고, 원문이 있는 근거에는 주소도 붙입니다.'],
]

// ── 2. 어떻게 쓰나 ─────────────────────────────────────────
const MENUS: { name: string; text: string; links: [string, string][] }[] = [
  { name: 'Home', text: '지역과 기간을 고르면 동향과 전망이 바로 나옵니다. 가격·금리·정책 동향, 예측, 가격 동인, 정책 기조, 시도별 상승률 지도와 질문 칸이 한 화면에 있습니다.', links: [['첫 화면', '/']] },
  { name: '부동산 데이터', text: '지표를 직접 보는 화면과, 지역을 분석해 주는 화면이 있습니다.', links: [['지표 대시보드', '/dashboard'], ['지역별 동향', '/region'], ['지역 비교', '/region/compare'], ['지역 검토 보고서', '/region/report'], ['시장 특이점', '/signals'], ['예측 지표', '/forecast']] },
  { name: '부동산 정책', text: '공식 발표를 모아 둔 화면과, 정책을 분석해 주는 화면이 있습니다.', links: [['주요 정책 정리', '/policy/news'], ['자동 수집 원문 (미검토)', '/policy/news?tab=monitor'], ['정책 히스토리', '/policy/history'], ['정책 기조와 대책', '/policy'], ['규제지역 지도', '/policy/zones'], ['KHMI에게 묻기', '/ask']] },
  { name: 'About', text: '서비스 설명과 배움 자료입니다.', links: [['부동산 기초', '/learn'], ['이용 통계', '/usage']] },
]

// 무엇을 하려는지에 따라 볼 화면. 사용자를 유형으로 나누지 않고, 하려는 일에서 출발해 화면으로 간다.
const TASKS: { task: string; screens: [string, string][] }[] = [
  { task: '지금 어느 지역, 어느 지표가 평소와 다르게 움직이는지 찾고 정책과 견주기',
    screens: [['시장 특이점', '/signals'], ['정책 기조와 대책', '/policy'], ['규제지역 지도', '/policy/zones'], ['KHMI에게 묻기', '/ask']] },
  { task: '한 지역의 시장 상황, 정책 현황, 주의할 점을 한 장으로 정리하기',
    screens: [['지역 검토 보고서', '/region/report'], ['지역 비교', '/region/compare'], ['지표 대시보드', '/dashboard'], ['부동산 기초 · 검토 틀', '/learn#investment']] },
  { task: '월세 수익 관점에서 지역의 여건과 앞으로 3·6개월을 살피기',
    screens: [['지역 비교 · 월세 수익', '/region/compare?view=rent'], ['지역별 동향', '/region'], ['예측 지표', '/forecast'], ['임대차 정책', `/policy?cat=${encodeURIComponent('임대차')}`]] },
  { task: '옮겨 갈 지역의 매매·전세·월세 흐름과 계약 절차를 살피기',
    screens: [['지역별 동향', '/region'], ['지역 비교 · 거주 결정', '/region/compare?view=live'], ['부동산 기초 · 계약 절차', '/learn#transactions'], ['KHMI에게 묻기', '/ask']] },
]

// ── 3. 어떤 자료를 쓰나 ─────────────────────────────────────
const SOURCES: ReactNode[][] = [
  ['한국부동산원 R-ONE', '매매·전세·월세 가격지수, 수급동향, 전세가율, 전월세전환율, 미분양, 거래현황', '가격 변화와 임대시장의 수급', 'Open API · 매일'],
  ['한국은행 ECOS', '기준금리, 시장금리, 대출금리, 통화량, 가계신용, 물가, 소비자동향조사', '자금을 빌리는 여건과 경제 환경', 'Open API · 매일'],
  ['통계청 KOSIS', '주민등록 인구·세대, 인구이동, 고용, 주택건설(인허가·착공·준공), 소득', '지역의 수요와 공급 기반', 'Open API · 매일'],
  ['국토교통부 · 금융위원회 · 행정안전부', '보도자료와 정책 발표 (원문 문장 발췌)', '정책의 대상, 시점, 조건을 원문으로 확인', '공식 RSS·공개 목록 · 6시간마다'],
  ['팀이 검토한 자료', '정책 원장(주요 대책 8건, 기조 지수), 규제지역 변경 이력 24건, 정책 히스토리 27건, 부동산 기초', '정책의 흐름과 맥락, KHMI에게 묻기의 근거', '공식 발표를 읽고 정리'],
]

const COLLECT: [string, string][] = [
  ['정해진 시각에 시작', '지표는 매일 09:40, 정책 발표는 6시간마다 시작하도록 예약합니다. GitHub의 예약 실행은 몇 시간 밀리거나 건너뛸 수 있어, 최근 일주일은 지표가 하루 1번, 정책 발표가 하루 1~2번 돌았습니다. 실제 마지막 수집 시각은 위 ‘지금 수집 상태’에 나옵니다.'],
  ['받아서 같은 기준으로', '서버가 기관의 Open API를 불러 새 자료를 받고, 지역·기간·단위를 같은 기준으로 정리합니다.'],
  ['바뀐 값만 저장', '이미 있는 값과 견주어 바뀐 것만 저장합니다. 화면은 저장된 자료로 그립니다.'],
]

// 데이터 지속가능성: 사람 손 없이 도는 것과 사람이 검토하는 것. 수집 시각은 위 '받는 순서', 실패 처리는 '품질을 지키는 방법'에 있어 여기서는 되풀이하지 않는다.
// (.github/workflows, routers/qualitative.index_collected, data/*.json 의 as_of·verified_at)
const UPKEEP: ReactNode[][] = [
  ['사람 손 없이', '공공 통계 지표, 정책 발표와 자동 요약, KHMI에게 묻기의 검색 자료, 예측', '검색 자료는 정책 수집이 끝날 때마다 바뀐 것만 다시 색인합니다. 예측은 지표가 바뀐 날만 다시 학습합니다. 사람이 없어도 자료가 계속 새로워집니다.'],
  ['팀이 검토해서', '정책 원장 · 기조 지수 · 규제지역 이력 (2026-11-21 확인), 정책 히스토리 (2026-10-05 확인)', '새 대출·세제 대책은 팀이 원문을 읽고 넣기 전까지 기조 지수에 반영되지 않습니다. 그 사이의 발표는 자동 요약으로 먼저 보입니다.'],
]

// 막혔을 때: 시나리오의 예외 흐름 (web lib/api.ts 20초·429, components/States 다시 시도, 지표 수집 실패 시 이전 값 유지,
// llm.py 5xx 1회 재시도, ForecastResearch 공개 안 함, ask.py NOTE_NO_EVIDENCE·NOTE_RULES_ELSEWHERE).
const ALT_FLOWS = [
  ['서버가 답하지 않거나 20초를 넘길 때', '그 부분에만 이유와 ‘다시 시도’를 띄웁니다. 나머지 화면은 그대로 둡니다.'],
  ['공공기관 자료를 받지 못했을 때', '마지막으로 받은 자료를 그대로 보여 주고, 수집 상태를 이 화면에 공개합니다.'],
  ['AI 모델이 잠시 오류를 낼 때', '한 번 다시 부르고, 그래도 안 되면 브리핑은 숫자를 옮긴 규칙 문장으로, ‘KHMI에게 묻기’는 찾은 근거만 보여 줍니다.'],
  ['예측이 검증을 통과하지 못한 지역', '숫자를 내지 않고 ‘정확도가 충분하지 않아 공개하지 않습니다’라고 적습니다.'],
  ['자료에 없는 것을 물을 때', '추측하지 않고 찾지 못했다고 답합니다. 세율·청약은 홈택스·청약홈을 안내합니다.'],
  ['1분에 너무 많이 물을 때', '잠시 뒤에 다시 물어 달라고 안내합니다.'],
]

// 비기능 요구사항: 고른 순서와 달라진 점 (docs/시나리오와-요구사항.md 5절, 12-03 측정. 지표 묶음 속도는 12-15 운영에서 다시 잼).
const NFR: ReactNode[][] = [
  [<><span className="row-no">1</span>신뢰성</>, '숫자는 코드가, 문장은 검사를 통과해야 (위 원칙 다섯 가지)', 'AI 문장 중 기준 월이 다른 숫자를 섞은 문장 8건 → 0건'],
  [<><span className="row-no">2</span>지속가능성</>, '지표는 매일, 정책은 6시간마다 자동 수집. 실패하면 이전 자료 유지', '예시 숫자를 손으로 고치던 프로토타입 → 사람 손 없이 매일 갱신'],
  [<><span className="row-no">3</span>사용성</>, '하려는 일에 맞는 화면, 막혔을 때의 안내, 휴대전화·다크 모드', '휴대전화 폭(390px)에서 17개 화면 모두 가로 넘침 없음'],
  [<><span className="row-no">4</span>속도</>, '지표 묶음은 CDN에, 검사를 통과한 AI 문장은 DB에 보관', '지표 묶음 4.5초 → 0.1초, AI 문장 1.5~2.6초 → 0.01초 안팎'],
  [<><span className="row-no">5</span>보안</>, '키는 서버에만, 질문은 저장하지 않음, 1분 한도, 규칙을 바꾸라는 말은 따르지 않음', '규칙을 바꾸라는 질문 6건 중 시킨 내용이 답에 나온 것 0건'],
]

// 보여 주는 방식: 다 펼치지 않고 핵심부터 (지역 비교의 관점별 지표는 backend services/market_scan.VIEWS, 9~10개).
const FOCUS = [
  ['결론부터 보여 줍니다', '홈은 질문 칸 아래, 고른 지역의 최근 3개월 동향과 6개월 월세 전망부터 보여 줍니다. 차트와 세부 지표는 그다음입니다.'],
  ['관점에 맞는 지표만 추립니다', '지역 비교에서 ‘월세 수익’, ‘거주 결정’, ‘공급·수요’ 가운데 하나를 고르면, 그 판단에 필요한 9~10개 지표만 표로 나옵니다. 전체 51개는 지표 대시보드에 있습니다.'],
  ['숫자보다 말이 먼저', '‘큰 폭 상승’처럼 뜻을 먼저 보여 주고 숫자를 곁들입니다. 한 달 평균 변화율이 기준이라, 기간을 바꿔도 같은 말은 같은 정도를 뜻합니다.'],
]

// 부동산 정책 메뉴의 화면마다 자료를 모으는 기준이 다르다 (backend: policy_collector · policy_briefs · data/policy-history.json · policy-ledger.json).
const POLICY_SCREENS: ReactNode[][] = [
  [<Link key="monitor" to="/policy/news?tab=monitor">자동 수집 원문 (미검토)</Link>,
    '주택과 관련돼 보이는 새 발표의 후보 목록',
    '기관의 발표 목록에서 제목이나 설명에 대출·세제·임대차·공급·주택 낱말이 있는 것을 자동으로 모읍니다. 내용은 검토하지 않았고, 빠진 발표가 있을 수 있습니다.',
    '6시간마다 자동'],
  [<Link key="briefs" to="/policy/news">주요 정책 정리</Link>,
    '발표 한 건의 핵심 문장',
    '자동 수집 원문 가운데 제목에 정책 분야와 조치(대책·방안·시행·개정 등)가 함께 있는 발표만 골라, 원문에서 핵심 문장을 최대 3개 그대로 발췌합니다(‘자동 요약’, AI를 쓰지 않습니다). 해명 자료, 통계 발표, 회의 소식은 뺍니다. 팀이 원문을 읽고 정리한 것은 ‘검토 자료’로 구분합니다.',
    '6시간마다 자동 · 일부는 팀 검토'],
  [<Link key="history" to="/policy/history">정책 히스토리</Link>,
    '최근 10년의 정책 전환점 27건',
    '팀이 공식 발표를 읽고 시장의 규칙을 바꾼 대책을 발표일 순으로 정리합니다. 검토 기간 이후에 나온 발표 중 제도 변경을 언급한 자동 요약은 연혁 후보로 따로 보여 줍니다.',
    '전환점은 팀 검토 · 최근 후보는 자동'],
  [<Link key="ledger" to="/policy">정책 기조와 대책</Link>,
    '주요 대책 8건의 내용과 정책 기조 지수',
    '팀이 대책마다 대상·시점·조건을 원문으로 확인해 정리한 정책 원장입니다. 홈과 지역별 동향의 정책 문장도 이 원장에서 가져옵니다.',
    '팀이 직접 정리'],
]

// 예측 지표의 모형: 연구 모형(model/, docs/연구모형-이식-설계.md). 예전 서비스 모형(backend/app/services/forecast.py, 3개월)은 2026-12-07 화면에서 내렸다.
const FORECASTS: ReactNode[][] = [
  [<Link key="research" to="/forecast">연구 모형</Link>,
    '향후 3·6개월 변화율과 급등·급락(±1%) 확률. 인구·공급·거래·금융·금리·심리·거시·대출규제 지표 47개로 랜덤포레스트 · 엑스트라트리 · XGBoost를 학습하고 단순 추세와 반씩 섞습니다.',
    'GitHub Actions · 매일 10:30, 지표가 바뀐 날만 다시 학습해 서버에 저장',
    '2021년부터 달마다, 그 달에 이미 발표돼 있던 지표만 써서 다시 학습한 백테스트. 직전 값 유지보다 나은 지역만 공개'],
]

const DATA_QUALITY = [
  ['출처와 기준 월을 적습니다', '모든 화면에 출처, 기준 월, 수집 시각이 있습니다. 숫자마다 어느 기관의 몇 월 자료인지 확인할 수 있습니다.'],
  ['값을 고치지 않습니다', '기관이 공표한 값을 그대로 씁니다. 빈칸만 정해 둔 규칙으로 채우고, 채운 방법은 차트마다 ‘해설·출처’에 적습니다.'],
  ['실패하면 이전 자료를 지킵니다', '수집에 실패하면 마지막으로 받은 자료를 그대로 두고, 수집 상태를 누구나 볼 수 있게 공개합니다.'],
  ['사람이 정리한 자료는 표시합니다', '자동으로 발췌한 요약과 팀이 검토한 자료를 구분하고, 공식 고시가 아니라 언론 보도로 확인한 규제지역 변경에는 그 사실을 붙입니다.'],
  ['기관 사이트에 부담을 주지 않습니다', '정책 발표는 공식 RSS와 공개 목록에서만 받습니다. 6시간에 한 번 목록을 확인하고, 원문은 한 번에 6건까지만 읽습니다.'],
]

// ── 4. 구조와 AI ─────────────────────────────────────
const AI_ROLE: ReactNode[][] = [
  ['지역별 동향 · 지역 검토 보고서 · 시장 특이점 요약', '변화율, 순위, 평소 범위를 계산합니다. 지역별 동향에는 정책 원장의 최근 대책도 사실로 더합니다.', '계산된 숫자와 사실을 2~4개의 문장으로 옮깁니다.'],
  ['정책 기조와 대책', '사람이 검토한 정책 원장에서 사실을 추립니다.', '대책 하나를 세 문장으로 정리합니다.'],
  ['KHMI에게 묻기', '질문을 분류하고, 가까운 자료 5개와 지역 지표 값에서 근거를 찾고, 답을 검사합니다.', '찾은 근거만으로 답을 씁니다.'],
  ['예측 지표', '연구 모형(경제변수 47개 머신러닝 앙상블, 3·6개월)을 GitHub Actions가 매일 계산하고, 지난 자료로 다시 학습한 백테스트로 검증합니다. 홈·지역별 동향·보고서·묻기의 예측도 모두 이 결과입니다.', '쓰지 않습니다. 전망 문장은 AI가 쓰지 않습니다.'],
  ['표 · 차트 · 지도 · 순위', '모두 코드가 만듭니다.', '쓰지 않습니다.'],
]

const VERIFY: [string, string][] = [
  ['AI가 문장을 씁니다', '코드가 계산한 사실 목록만 보고 씁니다.'],
  ['코드가 검사합니다', '문장의 숫자, 부호, 기준 시점, 표현을 사실 목록과 대조합니다.'],
  ['틀리면 한 번만 다시', '어디가 틀렸는지 붙여서 다시 쓰게 합니다.'],
  ['그래도 틀리면 대신합니다', '브리핑은 숫자를 그대로 옮긴 문장으로, ‘KHMI에게 묻기’는 찾은 근거만 보여 주고, 화면에 그 사실을 표시합니다.'],
]

// ── 5. 개인정보와 보안 ───────────────────────────────────────
const SAFE = [
  ['로그인 없이 봅니다', '모든 화면은 로그인 없이 볼 수 있습니다. 로그인은 데이터를 내려받을 때만 씁니다.'],
  ['질문을 저장하지 않습니다', 'KHMI에게 묻기의 질문은 2~300자만 받고 데이터베이스에 저장하지 않습니다. 같은 질문에 다시 답하려고 메모리에 최대 6시간만 둡니다.'],
  ['조회 기록에 계정이 없습니다', '로그인 없이 남는 조회 기록에는 계정·이메일·IP 주소를 저장하지 않고, 브라우저의 추적 거부 설정을 따릅니다.'],
  ['비밀 키는 서버에만 둡니다', 'AI 모델과 공공 API의 키는 서버에만 있습니다. 화면은 이들을 같은 주소의 /api 로만 부르므로 키가 브라우저로 나가지 않습니다. 로그인만 Supabase에 공개용 키로 연결합니다.'],
]

type RagStatus = { mode: string; chunks: number; by_kind: Record<string, number>; embedding_models: string[]; updated_at: string | null }
const fetchRagStatus = () => cachedJson<RagStatus>('/ai/rag/status', {}, 5 * 60_000, 30_000)

function LiveStatus() {
  const status = useApi('indicator-status', () => fetchIndicatorStatus())
  const policies = useApi('policies', () => fetchPolicies())
  const rag = useApi('rag-status', () => fetchRagStatus())
  const variables = status.data?.variables.filter((item) => item.enabled) ?? []
  const ok = variables.filter((item) => item.last_status === 'ok').length
  const last = variables.reduce((latest, item) => (item.last_fetched_at && item.last_fetched_at > latest ? item.last_fetched_at : latest), '')
  const stale = variables.filter((item) => item.stale).length
  return (
    <div className="tiles">
      <div className="tile">
        <div className="tile-label">매일 수집하는 지표</div>
        {status.status === 'loading' && <Loading label="수집 상태를 확인하고 있습니다…" lines={1} />}
        {status.status === 'error' && <ErrorBox message={status.message ?? ''} onRetry={status.reload} />}
        {status.data && <><div className="tile-value">{ok} / {variables.length}개 성공</div><div className="tile-sub">마지막 수집 {kstText(last)} · {stale === 0 ? '모두 24시간 안에 받은 자료입니다' : `${stale}개는 받은 지 24시간이 지나 다음 수집 때 다시 받습니다`}</div></>}
      </div>
      <div className="tile">
        <div className="tile-label">정책 발표 수집</div>
        {policies.status === 'loading' && <Loading label="확인하는 중…" lines={1} />}
        {policies.status === 'error' && <div className="tile-sub">상태를 불러오지 못했습니다.</div>}
        {policies.data && <><div className="tile-value">{policies.data.policies.length}건 정리</div><div className="tile-sub">마지막 확인 {kstText(policies.data.last_checked_at)} · 6시간마다</div></>}
      </div>
      <div className="tile">
        <div className="tile-label">‘KHMI에게 묻기’가 검색하는 자료</div>
        {rag.status === 'loading' && <Loading label="확인하는 중…" lines={1} />}
        {rag.status === 'error' && <div className="tile-sub">색인 상태를 불러오지 못했습니다. ‘KHMI에게 묻기’는 색인이 준비돼야 답합니다.</div>}
        {rag.data && <><div className="tile-value">{rag.data.chunks}개 조각</div><div className="tile-sub">주요 정책과 자동 요약, 정책 원장, 규제지역, 정책 히스토리, 용어와 절차 안내를 나눠 담은 검색용 자료</div></>}
      </div>
    </div>
  )
}

/** 정책 발표를 받는 기관 목록. 서버가 주는 수집원 정보를 그대로 보여 준다 (예전 '수집 출처 · 방법' 화면의 내용). */
function PolicySources() {
  const policies = useApi('policies', () => fetchPolicies())
  if (policies.status === 'loading') return <Loading label="수집 출처를 불러오고 있습니다…" lines={2} />
  if (!policies.data) return <p className="note">수집 출처 목록을 불러오지 못했습니다. <button type="button" className="text-button" onClick={policies.reload}>다시 시도</button></p>
  const row = (source: PolicySource): ReactNode[] => [
    <a key={source.id} href={source.url} target="_blank" rel="noreferrer">{source.organization} ↗</a>,
    <>{source.name}<small className="note" style={{ display: 'block' }}>{source.collection_method}</small></>,
    source.monitor_topics ?? '',
  ]
  return (
    <details className="fold">
      <summary>정책 발표를 확인하는 기관 {policies.data.sources.length}곳과 받는 방법</summary>
      <StackTable head={['기관', '받는 목록 · 방법', '살피는 주제']} widths={['24%', '36%', undefined]} rows={policies.data.sources.map(row)} />
      {policies.data.reviewed_coverage_note && <p className="note">{policies.data.reviewed_coverage_note}</p>}
    </details>
  )
}

export function About() {
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>사이트 소개</h1>
            <p>KHMI(Korea Housing Market Intelligence)는 흩어져 있는 주택시장 공공 통계와 정책 발표를 한곳에 모아, 먼저 분석해 보여 주고 물으면 근거를 붙여 답하는 서비스입니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="about" />
      <div className="wrap section about">
        <nav className="about-toc" aria-label="이 화면의 차례">
          <ol>
            {TOC.map(([id, title, sub], index) => (
              <li key={id}><Link to={`#${id}`}><span className="about-no small" aria-hidden="true">{index + 1}</span><span><strong>{title}</strong><small>{sub}</small></span></Link></li>
            ))}
          </ol>
        </nav>

        <Part id="intro" no={1} title="왜 만들었나"
              lead="집을 구하거나 지역을 비교하려면 가격만 봐서는 부족합니다. 금리, 인구, 공급, 거래, 정책을 함께 봐야 하는데 이 자료들은 여러 기관에 흩어져 있습니다. KHMI는 자료를 찾고 맞추는 시간을 줄이고, 읽는 데 집중할 수 있게 하려고 만들었습니다.">
          <div className="card">
            <h3>풀려는 문제</h3>
            <Points items={PROBLEMS} cols={3} />
            <h4 className="about-h4">그래서 KHMI는</h4>
            <Flow steps={IDEA} />
          </div>

          <div className="card">
            <h3>다른 서비스와 다른 점</h3>
            <StackTable head={['방법', '좋은 점', '한계']} widths={['24%', '34%', undefined]} rows={COMPARE} />
          </div>

          <div className="card">
            <h3>지키는 원칙 다섯 가지 · 신뢰성</h3>
            <Rows items={PRINCIPLES} />
          </div>

          <div className="card">
            <h3>비기능 요구사항: 무엇을 먼저 두었나</h3>
            <p className="card-sub">KHMI는 거래가 아니라 정보를 전달합니다. 틀린 숫자 하나가 가장 큰 사고이고, 자료가 낡는 것이 그다음입니다. 그래서 이 순서로 두었습니다.</p>
            <StackTable head={['요구사항', '한 일', '달라진 점']} widths={['16%', '44%', undefined]} rows={NFR} />
            <p className="note about-gap">속도의 지표 묶음은 2026-12-15 운영 주소에서, 나머지는 2026-12-03에 쟀습니다. 동시 접속이 많은 서비스가 아니어서 대규모 부하 대응(확장성)은 앞에 두지 않았습니다.</p>
          </div>
        </Part>

        <Part id="ux" no={2} title="어떻게 쓰나"
              lead="메뉴는 네 개입니다. 첫 화면에서 지역과 기간만 고르면 동향과 전망이 나오고, 거기서 더 자세한 화면으로 이어집니다. 로그인하지 않아도 모든 화면을 볼 수 있습니다.">
          <div className="card">
            <h3>메뉴 네 개</h3>
            <div className="menu-list">
              {MENUS.map((menu) => (
                <div key={menu.name} className="menu-row">
                  <strong>{menu.name}</strong>
                  <div>
                    <p>{menu.text}</p>
                    <p className="menu-links">{menu.links.map(([label, to]) => <Link key={to} to={to}>{label}</Link>)}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="card">
            <h3>하려는 일에 따라</h3>
            <table className="table stack-sm">
              <thead><tr><th scope="col" style={{ width: '42%' }}>하려는 일</th><th scope="col">볼 화면</th></tr></thead>
              <tbody>
                {TASKS.map((item) => (
                  <tr key={item.task}>
                    <th scope="row">{item.task}</th>
                    <td>{item.screens.map(([label, to], index) => <span key={to}>{index > 0 && ' → '}<Link to={to}>{label}</Link></span>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h4 className="about-h4">보여 주는 방식</h4>
            <Points items={FOCUS} cols={3} />
            <p className="note about-gap">휴대전화 화면과 다크 모드, 키보드 조작, 인쇄용 배치를 지원합니다.</p>
          </div>

          <div className="card">
            <h3>막혔을 때</h3>
            <p className="card-sub">위는 잘 풀릴 때의 흐름입니다. 일이 막히면 화면이 비거나 틀린 답을 내지 않고 이렇게 합니다.</p>
            <StackTable head={['상황', '화면이 하는 일']} widths={['34%', undefined]} rows={ALT_FLOWS} />
          </div>
        </Part>

        <Part id="data" no={3} title="어떤 자료를 쓰나"
              lead="모든 숫자는 공공기관이 공개한 통계에서 오고, 정책은 기관의 공식 발표에서 옵니다. 서버가 정해진 시각에 새 자료를 받아 오므로 통계와 발표는 사람이 손대지 않아도 갱신됩니다.">
          <div className="card">
            <h3>지금 수집 상태</h3>
            <p className="card-sub">서버에서 방금 받은 값입니다. 자세한 상태는 <a href="/api/indicators/status" target="_blank" rel="noreferrer">/api/indicators/status ↗</a>에서 누구나 볼 수 있습니다.</p>
            <LiveStatus />
          </div>

          <div className="card">
            <h3>출처와 받는 방법</h3>
            <StackTable head={['출처', '받는 자료', '무엇을 보려고', '방법 · 주기']} widths={['19%', '37%', '24%', undefined]} rows={SOURCES} />
            <Flow steps={COLLECT} />
          </div>

          <div className="card">
            <h3>자료가 끊기지 않게</h3>
            <p className="card-sub">사람이 손대지 않아도 도는 것과, 팀이 검토해야 하는 것을 나눠 적습니다.</p>
            <StackTable head={['누가', '무엇을', '어떻게 이어 가나']} widths={['14%', '36%', undefined]} rows={UPKEEP} />
          </div>

          <div className="card" id="policy-sources" style={{ scrollMarginTop: 16 }}>
            <h3>정책 발표를 모으고 고르는 기준</h3>
            <p className="card-sub">부동산 정책 메뉴의 화면은 자료를 모으는 기준이 서로 다릅니다. 자동으로 모은 것과 팀이 읽고 정리한 것을 구분해 보여 줍니다.</p>
            <StackTable head={['화면', '담는 것', '고르는 기준', '갱신']} widths={['17%', '21%', undefined, '16%']} rows={POLICY_SCREENS} />
            <p className="note about-gap">자동 요약의 문장은 모두 원문에 있는 문장입니다. 원문을 읽지 못하면 이전에 수집한 요약을 그대로 두고 그 사실을 표시합니다. 발표 내용이 실제로 시행됐는지는 원문과 현행 법령에서 다시 확인해야 합니다.</p>
            <PolicySources />
          </div>

          <div className="card">
            <h3>예측은 어떻게 계산하나</h3>
            <p className="card-sub">모든 화면의 예측은 연구 모형 하나에서 옵니다. 지표 47개 중 44개는 이 서비스가 매일 모으는 지표이고, 3개는 연구 자료와 팀이 관리하는 대출규제 변경 표에서 옵니다. 계산은 코드가 합니다.</p>
            <StackTable head={['모형', '무엇을 어떻게', '계산하는 곳 · 주기', '검증과 공개']} widths={['14%', '40%', '22%', undefined]} rows={FORECASTS} />
            <p className="note about-gap">광주와 전남은 2026년 7월 통합 뒤 주택건설 통계가 하나로 발표됩니다. 연구 모형은 그 값을 통합 전 1년의 두 지역 비중으로 나눠 씁니다. 아직 발표되지 않은 지표는 최근 값(최대 3개월 전)을 그대로 쓰고, 예측 화면에 그 목록을 적습니다.</p>
            <h4 className="about-h4">과거 예측은 얼마나 맞았나</h4>
            <p className="card-sub">2026년 12월 14일 실행 기준, 2021년부터 17개 시도의 과거 아파트 월세지수로 예측을 재현해 실제 변화율과 비교했습니다.</p>
            <StackTable head={['예측 기간', '변화율의 평균 절대 오차', '직전 값 유지의 오차', '실제값이 80% 예측 범위에 든 비율']} rows={[
              ['3개월', '0.27%p', '0.64%p', '81.0%'],
              ['6개월', '0.66%p', '1.22%p', '73.7%'],
            ]} />
            <p className="note about-gap">직전 값 유지는 ‘앞으로도 지금 값 그대로’라고 보는 가장 단순한 예측입니다. 연구 모형의 오차는 그보다 3개월은 절반 아래, 6개월은 절반 정도입니다. 예측 범위의 적중률은 지역마다 다릅니다. <Link to="/forecast">지역별 예측과 과거 성적 보기</Link></p>
          </div>

          <div className="card">
            <h3>품질을 지키는 방법</h3>
            <Points items={DATA_QUALITY} cols={3} />
          </div>
        </Part>

        <Part id="ai" no={4} title="구조와 AI"
              lead="AI는 글을 잘 쓰지만 숫자를 틀릴 수 있습니다. 그래서 계산은 코드에, 문장은 AI에 맡기고, AI가 쓴 문장은 코드가 다시 검사한 뒤에 보여 줍니다.">
          <div className="card">
            <h3>전체 구조</h3>
            <p className="card-sub">화면, 서버, DB, AI 모델, 수집이 어떻게 이어지는지입니다.</p>
            <Architecture />
            <p className="note about-gap">저장소의 main에 올리면 화면(Vercel)과 서버(Render)가 자동으로 다시 배포됩니다. 수집과 예측은 GitHub Actions가 정해진 시각에 시작합니다.</p>
          </div>

          <div className="card">
            <h3>AI가 하는 일과 하지 않는 일</h3>
            <StackTable head={['기능', '코드가 하는 일', 'AI가 하는 일']} widths={['30%', '38%', undefined]} rows={AI_ROLE} />
          </div>

          <div className="card">
            <h3>틀린 문장을 막는 방법</h3>
            <Flow steps={VERIFY} />
            <p className="prose about-gap">
              통계 문장은 근거에 없는 숫자, 사실과 다른 부호와 방향, 1년 전과의 비교가 뒤집힌 문장, 기준 월이 다른 숫자를 한 시점으로 묶은 문장, 근거 번호, 지역 이름, 원인·전망·사라·팔라는 표현을 검사합니다. ‘KHMI에게 묻기’의 답은 근거에 없는 숫자, 근거 번호, 사라·팔라는 권유와 가격 단정, 웹 주소를 검사합니다.
              지역별 동향과 ‘KHMI에게 묻기’에서는 문장 옆의 번호를 누르면 근거가 된 숫자와 원문을 볼 수 있습니다. 검사는 숫자가 없는 문장의 내용까지는 확인하지 못하므로, 중요한 판단을 하기 전에는 근거를 함께 확인해 주세요.
            </p>
          </div>
        </Part>

        <Part id="privacy" no={5} title="개인정보와 보안"
              lead="로그인하지 않아도 모든 화면을 볼 수 있고, 로그인은 데이터 내려받기에만 씁니다. 아래는 개인정보 처리 안내입니다. (시행 2026-10-20 · AI 질문 항목 추가 2026-12-03)">
          <div className="card">
            <Points items={SAFE} cols={2} />
            <h4 className="about-h4">개인정보 처리 안내</h4>
            <dl className="kv about-gap">
              <dt>처리하는 정보</dt><dd>Google 계정의 이메일·이름·프로필 사진(로그인 확인용, Supabase Auth에 보관)과 이용 기록(로그인·로그아웃·데이터 내려받기 시각, 화면 위치, 내려받은 지표와 형식, 브라우저 종류). 이용 기록에는 이메일·이름을 넣지 않고 임의의 사용자 ID만 남깁니다.</dd>
              <dt>로그인 없이 기록되는 항목</dt><dd>지표 차트가 화면에 일정 시간 표시된 경우, 정책 상세를 펼친 경우, 정책 원문 링크를 누른 경우에 대상 ID와 시각을 기록합니다. 브라우저 탭마다 임의의 식별자를 만들며 계정·이메일·IP 주소·브라우저 종류는 저장하지 않습니다. 브라우저의 추적 거부(DNT) 또는 GPC 설정이 켜져 있으면 기록하지 않습니다.</dd>
              <dt>KHMI에게 묻기의 질문</dt><dd>질문은 답을 만들기 위해 Google Gemini로 보내집니다. 서버는 질문을 데이터베이스에 저장하지 않고, 같은 질문에 다시 답하기 위해 메모리에 최대 6시간 보관합니다. 주민등록번호·계좌번호 같은 개인정보는 입력하지 마세요.</dd>
              <dt>이용 목적</dt><dd>로그인 상태 유지와 서비스 이용 통계 산출에 씁니다. <Link to="/usage">이용 통계</Link>에는 개인을 식별하는 정보 없이 합계와 순위만 공개합니다. 광고나 제3자 제공에 쓰지 않습니다.</dd>
              <dt>보관과 삭제</dt><dd>서비스를 운영하는 동안 보관하고, 운영을 마치면 지웁니다. 삭제를 원하면 아래 문의처로 요청해 주시면 계정과 계정에 연결된 이용 기록을 지웁니다.</dd>
              <dt>처리를 맡긴 곳</dt><dd>Supabase(로그인·데이터베이스), Google(계정 인증, AI 모델), Vercel(웹 호스팅·방문 통계), Render(API 서버).</dd>
              <dt>문의</dt><dd><a href={`${REPO}/issues`} target="_blank" rel="noreferrer">GitHub 저장소 Issues ↗</a></dd>
            </dl>
          </div>
        </Part>

        <Part id="team" no={6} title="만든 사람과 주소"
              lead="KAIST 디지털금융MBA 4조가 만들었습니다. 소스와 실행 방법은 저장소에 공개합니다.">
          <div className="card">
            <dl className="kv">
              <dt>만든 사람</dt><dd>권태혁 · 노경수 · 박민영 · 박준우</dd>
              <dt>연구 모형</dt><dd>월세 예측 연구. 서비스로 옮긴 코드는 저장소의 <code>model/</code>에 있습니다.</dd>
              <dt>서비스</dt><dd><a href="https://www.khmi.kr" target="_blank" rel="noreferrer">www.khmi.kr ↗</a></dd>
              <dt>API 문서</dt><dd><a href="/api/docs" target="_blank" rel="noreferrer">www.khmi.kr/api/docs ↗</a> · 이 사이트의 화면이 쓰는 자료를 누구나 같은 주소로 받아 갈 수 있습니다.</dd>
              <dt>GitHub 저장소</dt><dd><a href={REPO} target="_blank" rel="noreferrer">github.com/junoopark/realestate ↗</a></dd>
              <dt>더 보기</dt><dd><Link to="/learn">부동산 기초</Link> · <Link to="/usage">이용 통계</Link> · <Link to="/dashboard">부동산 데이터</Link></dd>
            </dl>
            <p className="note about-gap">KHMI가 제공하는 정보는 공공 통계와 공식 발표를 정리한 참고 자료이며, 투자 권유나 확정된 가격 전망이 아닙니다. 각 통계의 저작권은 원 작성기관에 있습니다. 시도·시군구 경계는 통계청 SGIS(2018) 자료를 공공누리 제1유형에 따라 사용했습니다.</p>
            <p className="note about-more">서비스를 만든 과정이 궁금하다면: 구조와 설계 판단, 측정한 값, 고친 것과 남은 한계를 <Link to="/about/notes">개발 기록</Link>에 따로 모았습니다.</p>
          </div>
        </Part>
      </div>
    </>
  )
}
