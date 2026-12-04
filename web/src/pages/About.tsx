// About: 사이트 소개, 목적별로 쓰는 화면, 데이터와 방법, 아키텍처, 품질과 보안, 개인정보 처리, 만든 사람과 주소.
// 기존 KHMI 의 About(사이트 소개 · 데이터·방법 · 개인정보 처리 안내)을 옮기고, 통합하면서 달라진 구성과 비기능 요구사항의 적용 결과를 더했다.
// 수집 상태와 챗봇 색인 상태는 서버에서 지금 값을 받아 보여 준다. '달라진 점'의 숫자는 docs/ai-log.md 와 docs/시나리오와-요구사항.md 의 측정값이다.
import { Link } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { ErrorBox, Loading } from '../components/States'
import { cachedJson, fetchIndicatorStatus, fetchPolicies } from '../lib/api'
import { kstText } from '../lib/format'
import { useApi } from '../lib/useApi'

// 무엇을 하려는지에 따라 볼 화면. 사용자를 유형으로 나누지 않고, 하려는 일에서 출발해 화면으로 간다 (docs/시나리오와-요구사항.md).
const TASKS: { task: string; screens: [string, string][] }[] = [
  { task: '지금 어느 지역, 어느 지표가 평소와 다르게 움직이는지 찾고 정책과 견주기',
    screens: [['시장 특이점', '/signals'], ['정책 기조와 대책', '/policy'], ['규제지역 지도', '/policy/zones'], ['KHMI에게 묻기', '/ask']] },
  { task: '한 지역의 시장 상황, 정책 현황, 주의할 점을 한 장으로 정리하기',
    screens: [['지역 검토 보고서', '/region/report'], ['지역 비교', '/region/compare'], ['지표 대시보드', '/dashboard'], ['부동산 기초 · 검토 틀', '/learn#investment']] },
  { task: '월세 수익 관점에서 지역의 여건과 앞으로 3개월을 살피기',
    screens: [['지역 비교 · 월세 수익', '/region/compare?view=rent'], ['지역별 동향', '/region'], ['예측 지표', '/forecast'], ['임대차 정책', `/policy?cat=${encodeURIComponent('임대차')}`]] },
  { task: '옮겨 갈 지역의 매매·전세·월세 흐름을 보고 주거비를 견주기',
    screens: [['지역별 동향', '/region'], ['주거비 계산', '/region#cost'], ['부동산 기초 · 계약 절차', '/learn#transactions'], ['KHMI에게 묻기', '/ask']] },
]

type RagStatus = { mode: string; chunks: number; by_kind: Record<string, number>; embedding_models: string[]; updated_at: string | null }
const fetchRagStatus = () => cachedJson<RagStatus>('/ai/rag/status', {}, 5 * 60_000, 30_000)

const PRINCIPLES = [
  ['숫자는 코드가 계산합니다', 'AI는 서버가 계산한 숫자로 문장만 씁니다. 표와 차트의 값, 순위, 특이점, 예측은 모두 코드가 만듭니다.'],
  ['문장은 검사를 통과해야 나갑니다', '문장 속 숫자·부호·비교·기준 시점을 근거와 대조합니다. 틀리면 한 번만 다시 쓰게 하고, 그래도 틀리면 근거를 그대로 옮긴 문장으로 대신하고 그 사실을 표시합니다.'],
  ['전망은 예측 모델 결과만 옮깁니다', '직전 값 유지보다 오차가 작다고 검증된 지역만 예측을 공개하고, 80% 범위와 검증 결과를 함께 보여 줍니다.'],
  ['사고팔 시점은 추천하지 않습니다', '판단에 쓸 지표와 정책 조건만 정리합니다. 어느 지역이 낫다는 순위도 매기지 않습니다.'],
  ['자료에 없으면 멈춥니다', '챗봇은 가까운 자료가 없으면 추측하지 않고 찾지 못했다고 답합니다. 모든 답에 근거 번호와 원문 주소를 붙입니다.'],
]

const SOURCES = [
  ['한국부동산원 R-ONE', '매매·전세·월세 가격지수, 수급동향, 전세가율, 전월세전환율, 미분양, 거래현황', 'Open API · 매일'],
  ['한국은행 ECOS', '기준금리, 시장금리, 대출금리, 통화량, 가계신용, 물가, 소비자동향조사', 'Open API · 매일'],
  ['통계청 KOSIS', '주민등록 인구·세대, 인구이동, 고용, 주택건설(인허가·착공·준공), 소득', 'Open API · 매일'],
  ['국토교통부 실거래가', '아파트 매매·전월세 실거래 건수 (시군구·월 → 시도 합계)', 'Open API · 매일'],
  ['국토교통부 · 금융위원회 · 행정안전부', '보도자료와 정책 발표 (자동 수집 · 원문 문장 발췌)', 'RSS·목록 · 6시간마다'],
  ['팀이 검토한 자료', '정책 원장(주요 대책 8건, 기조 지수), 규제지역 변경 이력 24건, 정책 히스토리 27건, 부동산 기초', '공식 발표를 읽고 정리 · 저장소에 보관'],
]

// 비기능 요구사항: 무엇을 했고 무엇이 달라졌나. 숫자는 2026-12-03 로컬·운영 자료로 잰 값이다 (docs/시나리오와-요구사항.md).
const QUALITY = [
  ['신뢰성', '숫자는 코드가 계산하고, AI 문장은 숫자·부호·비교·기준 시점·금지 표현 검사를 통과해야 내보냅니다. 모든 화면에 출처, 기준 월, 수집 시각을 적고, 잠정값은 점선으로 구분합니다.',
    '틀린 숫자가 든 문장은 화면에 나가지 않습니다. 미리 만드는 문장 77건은 모두 검사를 통과했고(2건은 다시 써서 통과), 통과한 문장을 다시 읽어 기준 월이 섞인 8건을 찾아 검사를 더한 뒤에는 0건입니다. 예측은 17개 시도 모두 검증 구간에서 직전 값 유지보다 오차가 작았습니다(0.28%p 대 0.52%p).'],
  ['속도', '지표는 CDN·서버 메모리·브라우저 세 곳에 보관하고, 검증을 통과한 AI 문장은 DB에 보관합니다. 화면은 숫자를 먼저 그리고 AI 문장을 나중에 붙이며, 화면 코드는 열 때 받습니다.',
    'AI 문장은 처음 한 번만 모델을 기다리고(수 초), 그 뒤에는 서버가 재시작돼도 보관한 문장을 바로 돌려줍니다. 받아 둔 지표가 있으면 서버가 쉬고 있어도 화면을 바로 그립니다.'],
  ['보안', 'AI 모델과 공공 API의 키, DB 주소는 서버 환경변수에만 둡니다. 화면은 같은 주소의 /api 만 부릅니다. 질문은 2~300자로 제한하고 1분에 한 사람 8번·전체 12번까지만 받으며, DB에 저장하지 않습니다.',
    '화면의 코드와 저장소에는 비밀 키가 없습니다. 근거나 질문 안에 규칙을 바꾸라는 말이 있어도 따르지 않도록 프롬프트에 적었고, 답은 근거와 대조한 뒤에만 나갑니다.'],
  ['사용성', '사용자 시나리오 네 가지로 필요한 기능을 정하고, 기능을 기존 메뉴 네 개 아래에 두었습니다. 홈에서 지역과 기간만 고르면 동향과 전망이 바로 보입니다. 모든 화면에 불러오는 중·오류·빈 결과·대체 문장 상태를 만들었고, 휴대전화 화면과 다크 모드, 키보드 조작을 지원합니다.',
    '기존 대시보드는 지표 51개를 동인별로 펼쳐 보여 줬습니다. 통합 뒤에는 목적에 맞는 지표만 먼저 보여 주고(지역 비교의 관점, 보고서, 특이점), 전체 지표는 대시보드에 남겼습니다.'],
  ['유지보수성', '화면을 React 한 벌로 합치고, 지역 비교·시장 특이점·보고서가 같은 계산 모듈 하나를 씁니다. 서버 기능마다 네트워크와 모델 없이 도는 테스트를 두었습니다.',
    '같은 숫자가 화면마다 다르게 나올 일이 없습니다. 모델·프롬프트·검사 규칙을 바꾼 이유와 틀렸던 사례를 저장소의 기록(docs/ai-log.md)에 남깁니다.'],
  ['지속가능성', '지표는 매일, 정책 발표는 6시간마다 GitHub Actions가 수집을 시작합니다. 수집에 실패하면 이전 자료를 유지하고 상태를 공개합니다. 검토 자료는 스크립트로 다시 만들 수 있습니다.',
    '사람이 손대지 않아도 자료가 갱신됩니다. 수집 상태는 누구나 /api/indicators/status 에서 확인할 수 있습니다.'],
]

function Architecture() {
  return (
    <div className="arch table-scroll">
      <svg viewBox="0 0 980 430" role="img" style={{ minWidth: 720 }}
           aria-label="서비스 구성도. 브라우저가 Vercel의 React 화면을 열고, 화면은 같은 주소의 /api 로 Render의 FastAPI 서버를 부른다. 서버는 Supabase의 PostgreSQL(pgvector 포함)을 읽고 쓰며, Google Gemini로 문장과 임베딩을 만들고, 공공 통계 Open API와 기관 보도자료를 수집한다. GitHub Actions가 매일, 그리고 6시간마다 수집을 시작한다.">
        <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="var(--ink-3)" /></marker></defs>
        <rect className="box" x="20" y="150" width="150" height="76" rx="10" /><text x="95" y="182" textAnchor="middle" fontSize="14" fontWeight="700">사용자 브라우저</text><text className="sub" x="95" y="202" textAnchor="middle">PC · 휴대전화</text>
        <rect className="box main" x="230" y="130" width="200" height="116" rx="10" /><text x="330" y="160" textAnchor="middle" fontSize="14" fontWeight="700">화면 · React</text>
        <text className="sub" x="330" y="180" textAnchor="middle">Vite · TypeScript</text><text className="sub" x="330" y="198" textAnchor="middle">Vercel (CDN · /api 전달·캐시)</text><text className="sub" x="330" y="216" textAnchor="middle">입력 · 로딩 · 오류 · 응답 · 출처</text>
        <rect className="box main" x="500" y="110" width="210" height="156" rx="10" /><text x="605" y="140" textAnchor="middle" fontSize="14" fontWeight="700">서버 · FastAPI</text>
        <text className="sub" x="605" y="160" textAnchor="middle">Render · Swagger (/api/docs)</text><text className="sub" x="605" y="182" textAnchor="middle">① 숫자 계산 (지표 · 특이점 · 예측)</text>
        <text className="sub" x="605" y="200" textAnchor="middle">② 근거 검색 (RAG)</text><text className="sub" x="605" y="218" textAnchor="middle">③ AI 문장 검증 · 보관</text><text className="sub" x="605" y="236" textAnchor="middle">④ 수집 (지표 · 정책 발표)</text>
        <rect className="box main" x="780" y="130" width="180" height="116" rx="10" /><text x="870" y="160" textAnchor="middle" fontSize="14" fontWeight="700">DB · PostgreSQL</text>
        <text className="sub" x="870" y="180" textAnchor="middle">Supabase · 행 수준 보안</text><text className="sub" x="870" y="198" textAnchor="middle">지표 · 정책 · 검토 자료</text><text className="sub" x="870" y="216" textAnchor="middle">pgvector (챗봇 검색) · AI 문장</text>
        <rect className="box" x="500" y="20" width="210" height="52" rx="10" /><text x="605" y="42" textAnchor="middle" fontSize="13" fontWeight="700">Google Gemini</text><text className="sub" x="605" y="60" textAnchor="middle">문장 작성 · 임베딩 (키는 서버에만)</text>
        <rect className="box" x="430" y="330" width="250" height="76" rx="10" /><text x="555" y="356" textAnchor="middle" fontSize="13" fontWeight="700">공공 통계 Open API · 기관 발표</text>
        <text className="sub" x="555" y="376" textAnchor="middle">R-ONE · ECOS · KOSIS · 국토부 실거래</text><text className="sub" x="555" y="394" textAnchor="middle">국토교통부 · 금융위원회 · 행정안전부</text>
        <rect className="box" x="740" y="330" width="220" height="76" rx="10" /><text x="850" y="356" textAnchor="middle" fontSize="13" fontWeight="700">GitHub Actions</text>
        <text className="sub" x="850" y="376" textAnchor="middle">지표: 매일 09:40</text><text className="sub" x="850" y="394" textAnchor="middle">정책 발표: 6시간마다</text>
        <path className="wire" d="M170 188H228" markerEnd="url(#arrow)" /><path className="wire" d="M430 188H498" markerEnd="url(#arrow)" /><text className="wire-label" x="464" y="180" textAnchor="middle">/api</text>
        <path className="wire" d="M710 188H778" markerEnd="url(#arrow)" markerStart="url(#arrow)" />
        <path className="wire" d="M605 110V74" markerEnd="url(#arrow)" markerStart="url(#arrow)" />
        <path className="wire" d="M575 266V328" markerEnd="url(#arrow)" /><text className="wire-label" x="568" y="302" textAnchor="end">수집</text>
        <path className="wire" d="M850 330V300H660V268" markerEnd="url(#arrow)" /><text className="wire-label" x="756" y="294" textAnchor="middle">수집 시작 (관리자 토큰)</text>
      </svg>
    </div>
  )
}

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
        {status.data && <><div className="tile-value">{ok} / {variables.length}개 성공</div><div className="tile-sub">마지막 수집 {kstText(last)} · 하루 넘게 갱신 안 된 지표 {stale}개</div></>}
      </div>
      <div className="tile">
        <div className="tile-label">정책 발표 수집</div>
        {policies.status === 'loading' && <Loading label="확인하는 중…" lines={1} />}
        {policies.status === 'error' && <div className="tile-sub">상태를 불러오지 못했습니다.</div>}
        {policies.data && <><div className="tile-value">{policies.data.policies.length}건 정리</div><div className="tile-sub">마지막 확인 {kstText(policies.data.last_checked_at)} · 6시간마다</div></>}
      </div>
      <div className="tile">
        <div className="tile-label">챗봇이 검색하는 자료</div>
        {rag.status === 'loading' && <Loading label="확인하는 중…" lines={1} />}
        {rag.status === 'error' && <div className="tile-sub">색인 상태를 불러오지 못했습니다. 챗봇은 색인이 준비돼야 답합니다.</div>}
        {rag.data && <><div className="tile-value">{rag.data.chunks}개 조각</div><div className="tile-sub">검색 방식 {rag.data.mode === 'pgvector' ? 'pgvector (DB에서 검색)' : '서버 계산'} · {rag.data.embedding_models.join(', ')}</div></>}
      </div>
    </div>
  )
}

export function About() {
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>사이트 소개</h1>
            <p>KHMI는 흩어져 있는 주택시장 공공 통계와 정책 발표를 한곳에 모아, 먼저 분석하고 물으면 답하는 서비스입니다. 누구나 같은 근거로 시장을 읽도록 돕습니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="about" />
      <div className="wrap section stack">
        <section className="card" id="intro" aria-labelledby="intro-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="intro-title">무엇을, 어떤 원칙으로</h2>
          <p className="prose" style={{ marginTop: 8 }}>
            전반기에 만든 KHMI(Korea Housing Market Intelligence)는 17개 시도와 서울 자치구의 임대시장 지표를 6개 동인으로 나눠 보여 주는 대시보드였습니다.
            여기에 지역별 동향, 시장 특이점, 예측 지표, 정책 기조와 대책, KHMI에게 묻기(AI)를 더해 하나의 서비스로 합쳤습니다. 메뉴는 그대로 네 개(Home · 부동산 데이터 · 부동산 정책 · About)이고, 새 기능은 성격에 맞는 메뉴 아래에 두었습니다. 통계는 기관마다 흩어져 있고 정책은 매주 나오며 앞뒤 맥락이 끊겨 있다는 문제에서 출발했습니다.
          </p>
          <div className="grid-auto" style={{ marginTop: 14 }}>
            {PRINCIPLES.map(([title, text], index) => <div key={title} className="tile"><div className="tile-label">원칙 {index + 1}</div><div className="tile-value" style={{ fontSize: 15 }}>{title}</div><div className="tile-sub">{text}</div></div>)}
          </div>
        </section>

        <section className="card" id="tasks" aria-labelledby="task-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="task-title">무엇을 하려는지에 따라</h2>
          <p className="card-sub">하려는 일마다 볼 화면을 순서대로 적었습니다. 어느 화면이든 메뉴에서 바로 갈 수 있습니다.</p>
          <div className="table-scroll">
            <table className="table">
              <thead><tr><th scope="col">하려는 일</th><th scope="col">볼 화면</th></tr></thead>
              <tbody>
                {TASKS.map((item) => (
                  <tr key={item.task}>
                    <th scope="row">{item.task}</th>
                    <td>{item.screens.map(([label, to], index) => <span key={to}>{index > 0 && ' → '}<Link to={to}>{label}</Link></span>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note" style={{ marginTop: 8 }}>자료가 없거나 서버·AI 모델에 문제가 있을 때 화면이 어떻게 바뀌는지(예외 흐름)는 저장소의 <a href="https://github.com/junoopark/realestate/blob/main/docs/시나리오와-요구사항.md" target="_blank" rel="noreferrer">시나리오와 요구사항 문서 ↗</a>에 정리했습니다.</p>
        </section>

        <section className="card" id="data" aria-labelledby="data-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="data-title">데이터와 방법</h2>
          <LiveStatus />
          <div className="table-scroll" style={{ marginTop: 6 }}>
            <table className="table">
              <thead><tr><th scope="col">출처</th><th scope="col">받는 자료</th><th scope="col">방법 · 주기</th></tr></thead>
              <tbody>{SOURCES.map(([name, what, how]) => <tr key={name}><th scope="row">{name}</th><td>{what}</td><td>{how}</td></tr>)}</tbody>
            </table>
          </div>
          <dl className="kv" style={{ marginTop: 14 }}>
            <dt>데이터사전</dt><dd>선행연구에서 반복해 쓰인 변수를 6개 동인으로 분류한 52개 변수입니다. 변수마다 예상 부호, 기대 선행성, 정보 누출 위험, 권장 가공 방법을 적었습니다. ①~④는 시도마다 다른 지역 구조, ⑤는 단기 신호, ⑥은 전국 공통 환경입니다.</dd>
            <dt>수집과 전처리</dt><dd>DFMBA 전처리본(2016년~)을 DB에 처음 적재한 뒤, Open API로 매일 다시 받아 갱신합니다. 기준 기간의 값을 그대로 쓰고 빈칸만 정해진 규칙으로 채웠으며, 보완 방법은 차트마다 ‘해설·출처’에 적었습니다.</dd>
            <dt>범위</dt><dd>시도는 17개 전체, 서울 구는 강남구·마포구·노원구, 2016년부터입니다. 실거래 신고 건수의 최근 3개월은 신고기한(계약 후 30일) 때문에 바뀌는 잠정값이라 점선으로 그리고, 계산에서는 뺍니다.</dd>
            <dt>해설 문장</dt><dd>대시보드의 헤드라인과 설명은 값에서 규칙으로 만듭니다(최신값, 전년동기 대비, 최근 3개월 방향, 최근 3년 범위에서의 위치). 원인이나 전망은 쓰지 않습니다.</dd>
            <dt>시장 특이점</dt><dd>지역·지표마다 2016년 이후 값들의 가운데(중앙값)와 흩어진 정도(중앙값 절대편차)를 구해, 지금 값이 그 2배 넘게 떨어져 있고 지난 값의 위·아래 5% 안에 들면 표시합니다.</dd>
            <dt>예측 지표</dt><dd>월세통합가격지수의 3개월 뒤 값입니다. 후보 모델을 2019~2022년 자료로 고르고 2023년 이후 자료로 검증해, 직전 값 유지보다 오차가 작은 지역만 공개합니다. <Link to="/forecast">검증 결과 보기 →</Link></dd>
            <dt>AI 모델</dt><dd>Google Gemini (문장 작성 gemini-3.5-flash-lite, 임베딩 gemini-embedding-2). 모델, 프롬프트, 검사 규칙, 틀렸던 사례는 저장소의 <a href="https://github.com/junoopark/realestate/blob/main/docs/ai-log.md" target="_blank" rel="noreferrer">AI 기록 ↗</a>에 남깁니다.</dd>
          </dl>
        </section>

        <section className="card" id="architecture" aria-labelledby="arch-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="arch-title">아키텍처</h2>
          <p className="card-sub">화면은 서버만 부르고, AI 모델과 외부 기관은 서버만 부릅니다. 화면·API·Swagger가 모두 www.khmi.kr 한 주소입니다.</p>
          <Architecture />
          <dl className="kv" style={{ marginTop: 10 }}>
            <dt>화면</dt><dd>React · Vite · TypeScript. Vercel이 정적 파일을 내보내고, <code>/api</code> 요청을 서버로 넘기며 응답을 CDN에 캐시합니다.</dd>
            <dt>서버</dt><dd>Python · FastAPI. 숫자 계산, 근거 검색, AI 문장 검증, 수집을 맡습니다. 명세는 <a href="/api/docs" target="_blank" rel="noreferrer">Swagger ↗</a>에서 볼 수 있습니다.</dd>
            <dt>데이터베이스</dt><dd>PostgreSQL(Supabase). 지표, 정책 발표, 검토 자료, 챗봇 검색용 임베딩(pgvector), 검증을 통과한 AI 문장을 보관합니다. 모든 테이블에 행 수준 보안을 켰습니다.</dd>
            <dt>수집</dt><dd>GitHub Actions가 정해진 시각에 서버의 수집 주소를 부릅니다(관리자 토큰). 외부 API 키와 DB 주소는 서버 환경변수에만 있습니다.</dd>
          </dl>
        </section>

        <section className="card" id="quality" aria-labelledby="q-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="q-title">품질과 보안</h2>
          <p className="card-sub">정보를 전달하는 서비스라 자료와 문장의 신뢰성을 가장 앞에 두었습니다. 항목마다 한 일과 그 결과입니다. 숫자는 2026년 12월 3일에 잰 값입니다.</p>
          <div style={{ marginTop: 8 }}>
            <div className="nfr-row head" aria-hidden="true"><span>항목</span><span>한 일</span><span>달라진 점</span></div>
            {QUALITY.map(([name, did, effect]) => <div key={name} className="nfr-row"><strong>{name}</strong><span>{did}</span><span>{effect}</span></div>)}
          </div>
        </section>

        <section className="card" id="privacy" aria-labelledby="p-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="p-title">개인정보 처리 안내</h2>
          <p className="card-sub">로그인하지 않아도 모든 화면을 볼 수 있습니다. 로그인은 데이터 내려받기에만 씁니다. (시행 2026-10-20 · AI 질문 항목 추가 2026-12-03)</p>
          <dl className="kv" style={{ marginTop: 12 }}>
            <dt>처리하는 정보</dt><dd>Google 계정의 이메일·이름·프로필 사진(로그인 확인용, Supabase Auth에 보관)과 이용 기록(로그인·로그아웃·데이터 내려받기 시각, 화면 위치, 내려받은 지표와 형식, 브라우저 종류). 이용 기록에는 이메일·이름을 넣지 않고 임의의 사용자 ID만 남깁니다.</dd>
            <dt>로그인 없이 기록되는 항목</dt><dd>지표 차트가 화면에 일정 시간 표시된 경우, 정책 상세를 펼친 경우, 정책 원문 링크를 누른 경우에 대상 ID와 시각을 기록합니다. 브라우저 탭마다 임의의 식별자를 만들며 계정·이메일·IP 주소·브라우저 종류는 저장하지 않습니다. 브라우저의 추적 거부(DNT) 또는 GPC 설정이 켜져 있으면 기록하지 않습니다.</dd>
            <dt>KHMI에게 묻기의 질문</dt><dd>질문은 답을 만들기 위해 Google Gemini로 보내집니다. 서버는 질문을 데이터베이스에 저장하지 않고, 같은 질문에 다시 답하기 위해 메모리에 최대 6시간 보관합니다. 주민등록번호·계좌번호 같은 개인정보는 입력하지 마세요. 전세·월세 비용 계산에 넣는 금액은 브라우저 안에서만 계산하고 서버로 보내지 않습니다.</dd>
            <dt>이용 목적</dt><dd>로그인 상태 유지와 서비스 이용 통계 산출에 씁니다. <Link to="/usage">이용 통계</Link>에는 개인을 식별하는 정보 없이 합계와 순위만 공개합니다. 광고나 제3자 제공에 쓰지 않습니다.</dd>
            <dt>보관과 삭제</dt><dd>서비스를 운영하는 동안 보관하고, 운영을 마치면 지웁니다. 삭제를 원하면 아래 문의처로 요청해 주시면 계정과 계정에 연결된 이용 기록을 지웁니다.</dd>
            <dt>처리를 맡긴 곳</dt><dd>Supabase(로그인·데이터베이스), Google(계정 인증, AI 모델), Vercel(웹 호스팅·방문 통계), Render(API 서버).</dd>
            <dt>문의</dt><dd><a href="https://github.com/junoopark/realestate/issues" target="_blank" rel="noreferrer">GitHub 저장소 Issues ↗</a></dd>
          </dl>
        </section>

        <section className="card" id="team" aria-labelledby="t-title" style={{ scrollMarginTop: 16 }}>
          <h2 id="t-title">만든 사람과 주소</h2>
          <dl className="kv" style={{ marginTop: 12 }}>
            <dt>만든 사람</dt><dd>KAIST 디지털금융MBA 금융빅데이터분석실습 4조 · 권태혁 · 노경수 · 박민영 · 박준우</dd>
            <dt>서비스</dt><dd><a href="https://www.khmi.kr" target="_blank" rel="noreferrer">www.khmi.kr ↗</a></dd>
            <dt>API 문서 (Swagger)</dt><dd><a href="/api/docs" target="_blank" rel="noreferrer">www.khmi.kr/api/docs ↗</a></dd>
            <dt>GitHub 저장소</dt><dd><a href="https://github.com/junoopark/realestate" target="_blank" rel="noreferrer">github.com/junoopark/realestate ↗</a> · 소스, 실행 방법, 모델·프롬프트·검증 기록</dd>
            <dt>이전 화면</dt><dd><a href="/classic/index.html">전반기 KHMI 대시보드</a> · <a href="/classic/presentation.html">전반기 발표 자료</a> · <a href="/classic/demo.html">API 연동 실습</a> · <a href="https://khmi-w5.vercel.app/pitch/" target="_blank" rel="noreferrer">5주차 중간발표 ↗</a></dd>
            <dt>더 보기</dt><dd><Link to="/learn">부동산 기초</Link> · <Link to="/usage">이용 통계</Link> · <Link to="/dashboard">부동산 데이터</Link></dd>
          </dl>
          <p className="note" style={{ marginTop: 10 }}>KHMI가 제공하는 정보는 공공 통계와 공식 발표를 정리한 참고 자료이며, 투자 권유나 확정된 가격 전망이 아닙니다. 각 통계의 저작권은 원 작성기관에 있습니다. 시도·시군구 경계는 통계청 SGIS(2018) 자료를 공공누리 제1유형에 따라 사용했습니다.</p>
        </section>
      </div>
    </>
  )
}
