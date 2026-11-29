import { Link } from 'react-router-dom'

const STATUS = [
  { name: '지역 브리핑 with AI', state: '동작', detail: '운영 지표 API의 실제 자료로 숫자를 계산하고, AI 문장은 숫자 검증을 통과한 것만 보여 줍니다.' },
  { name: '예측 지표', state: '준비 중', detail: '모델과 검증을 만드는 중입니다.' },
  { name: '정책 브리핑 with AI', state: '준비 중', detail: '정책 원장과 정책 기조 지수를 DB로 옮기는 중입니다.' },
  { name: 'AI 챗봇', state: '동작', detail: '검토한 정책 자료 134개 조각에서 근거를 찾아 답하고(RAG), 답의 숫자와 근거 번호를 대조한 뒤 보여 줍니다.' },
]

export function About() {
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <h1>프로젝트 소개</h1>
          <p>KHMI AI는 공공 통계와 정책 원문을 근거로 주거시장을 먼저 분석하고, 물으면 답하는 서비스입니다.</p>
        </div>
      </div>
      <div className="wrap section stack">
        <section className="card prose">
          <h2>어떻게 답을 만드나</h2>
          <ul>
            <li>숫자는 서버 코드가 계산합니다. AI는 그 숫자로 문장만 씁니다.</li>
            <li>문장을 보여 주기 전에 문장 속 숫자, 부호, 1년 전과의 비교를 계산값과 대조합니다. 틀리면 한 번만 다시 요청합니다.</li>
            <li>그래도 틀리거나 AI 모델을 부를 수 없으면, 계산값을 그대로 이어 붙인 문장으로 대신하고 그 사실을 표시합니다.</li>
            <li>챗봇은 질문과 가까운 자료를 먼저 찾아 그 안에서만 답합니다. 가까운 자료가 없으면 추측하지 않고 찾지 못했다고 답합니다.</li>
            <li>원인 분석, 가격 전망, 사고팔 시점 추천은 쓰지 않습니다.</li>
          </ul>
        </section>

        <section className="card">
          <h2>지금 동작하는 것</h2>
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">기능</th>
                  <th scope="col">상태</th>
                  <th scope="col">내용</th>
                </tr>
              </thead>
              <tbody>
                {STATUS.map((row) => (
                  <tr key={row.name}>
                    <th scope="row">{row.name}</th>
                    <td><span className={row.state === '동작' ? 'chip chip-ok' : 'chip chip-plain'}>{row.state}</span></td>
                    <td>{row.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card">
          <h2>구성과 주소</h2>
          <dl className="kv" style={{ marginTop: 12 }}>
            <dt>화면</dt>
            <dd>React (Vite, TypeScript). 지금 보는 화면입니다. <Link to="/region">지역 브리핑</Link></dd>
            <dt>서버</dt>
            <dd>FastAPI. AI 모델은 서버에서만 부르고, 키는 화면에 두지 않습니다.</dd>
            <dt>AI 모델</dt>
            <dd>Google Gemini (gemini-3.5-flash-lite)</dd>
            <dt>자료</dt>
            <dd>한국부동산원 R-ONE, 한국은행 ECOS, 통계청 KOSIS, 국토교통부 실거래 (지표 51개, 매일 수집)</dd>
            <dt>GitHub 저장소</dt>
            <dd><a href="https://github.com/junoopark/realestate" target="_blank" rel="noreferrer">github.com/junoopark/realestate ↗</a></dd>
            <dt>API 문서 (Swagger)</dt>
            <dd><a href="https://www.khmi.kr/api/docs" target="_blank" rel="noreferrer">www.khmi.kr/api/docs ↗</a> · AI 주소(/ai)는 아직 운영 서버에 올리지 않았습니다.</dd>
            <dt>기존 대시보드</dt>
            <dd><a href="https://www.khmi.kr" target="_blank" rel="noreferrer">www.khmi.kr ↗</a></dd>
            <dt>중간발표 자료</dt>
            <dd><a href="https://khmi-w5.vercel.app/pitch/" target="_blank" rel="noreferrer">khmi-w5.vercel.app/pitch ↗</a></dd>
            <dt>만든 사람</dt>
            <dd>KAIST 디지털금융MBA 금융빅데이터분석실습 4조 · 권태혁 · 노경수 · 박민영 · 박준우</dd>
          </dl>
        </section>
      </div>
    </>
  )
}
