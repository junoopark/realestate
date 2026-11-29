import { Link } from 'react-router-dom'

const PROTOTYPE = 'https://khmi-w5.vercel.app'

// 아직 만들지 않은 화면. 무엇을 만들지와, 중간발표 때의 정적 화면 주소를 적어 둔다.
const PLANS = {
  forecast: {
    title: '예측 지표', lead: '17개 시도의 아파트 월세가 3개월 뒤 어느 수준일지를 예측 모델 결과로 보여 줍니다.', prototype: '/forecast.html',
    items: [
      '한 숫자 대신 80% 범위와 신뢰도를 함께 표시합니다.',
      '3개월 변화가 +1.5% 이상이면 급등 경계, −1.0% 이하이면 급락 경계로 알립니다.',
      '직전 값 유지보다 오차가 작다고 검증된 지역만 예측을 공개하고, 아닌 지역은 지금까지의 흐름만 보여 줍니다.',
      'AI는 숫자를 만들지 않습니다. 모델 결과를 문장으로 옮기기만 합니다.',
    ],
  },
  policy: {
    title: '정책 브리핑 with AI', lead: '정책 하나를 열면 요약과 체크포인트, 앞뒤로 이어진 정책이 함께 나옵니다.', prototype: '/policy.html',
    items: [
      '새 발표를 확정, 시행, 계획, 확정 아님으로 구분합니다.',
      '정책 기조 지수: 대출·세제·청약·임대차 규칙을 강화하면 +5, 완화하면 −5로 쌓아 2016년 이후 흐름을 보여 줍니다.',
      '요약과 체크포인트는 정책 원문을 근거로 쓰고, 총점 없이 원문에 근거가 있는지만 표시합니다.',
      '시기별 규제지역 지도와 연결합니다.',
    ],
  },
  zone: {
    title: '시기별 규제지역 지도', lead: '조정대상지역, 투기과열지구, 투기지역, 토지거래허가구역이 언제 어디에 걸려 있었는지 봅니다.', prototype: '/zone.html',
    items: [
      '2016년 11월부터의 변경일을 슬라이더로 넘겨 봅니다.',
      '시군구를 누르면 그 지역의 지정·해제 이력이 나옵니다.',
      '시도별 규제지역 비중은 예측 지표의 입력으로 씁니다.',
    ],
  },
  ask: {
    title: 'AI 챗봇', lead: '지표와 정책을 한 문장으로 섞어 물으면, 정책 원문을 근거로 답합니다.', prototype: '/ask.html',
    items: [
      '답의 문장마다 근거 번호를 붙이고, 번호를 누르면 원문이 열립니다.',
      '답을 돌려주기 전에 숫자와 날짜, 근거 번호를 원문과 대조합니다. 틀리면 한 번만 다시 요청합니다.',
      '자료에서 답을 찾지 못하면 추측하지 않고 멈춥니다.',
      '가격 전망 질문에는 예측 모델 결과만 옮기고, 사고팔지에 대한 판단은 하지 않습니다.',
    ],
  },
}

export function Planned({ page }: { page: keyof typeof PLANS }) {
  const plan = PLANS[page]
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <h1>{plan.title} <span className="chip chip-plain">준비 중</span></h1>
          <p>{plan.lead}</p>
        </div>
      </div>
      <div className="wrap section">
        <section className="card prose">
          <h2>만들 것</h2>
          <ul>
            {plan.items.map((item) => <li key={item}>{item}</li>)}
          </ul>
          <p>
            화면 구성은 중간발표 프로토타입에서 볼 수 있습니다. 프로토타입의 AI 문장과 예측값은 시연용 예시입니다.{' '}
            <a href={PROTOTYPE + plan.prototype} target="_blank" rel="noreferrer">프로토타입 화면 열기 ↗</a>
          </p>
          <p>
            지금 동작하는 화면은 <Link to="/region">지역 브리핑</Link>입니다.
          </p>
        </section>
      </div>
    </>
  )
}
