import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

const FEATURES = [
  {
    to: '/region', title: '지역 브리핑 with AI', ready: true, go: '지역 브리핑 열기 →',
    text: '17개 시도의 월세·전세·매매와 수급 지표를 한 화면에서 봅니다. 숫자는 코드가 계산하고, 동향 문장만 AI가 씁니다.',
  },
  {
    to: '/forecast', title: '예측 지표', ready: false, go: '계획 보기 →',
    text: '아파트 월세 3개월 전망을 범위, 신뢰도, 급등·급락 경보와 함께 보여 줍니다. 검증을 통과한 지역만 공개합니다.',
  },
  {
    to: '/policy', title: '정책 브리핑 with AI', ready: false, go: '계획 보기 →',
    text: '정책 하나를 열면 요약, 체크포인트, 앞뒤 정책이 함께 나옵니다. 정책 기조 지수와 시기별 규제지역 지도를 포함합니다.',
  },
  {
    to: '/ask', title: 'AI 챗봇', ready: true, go: '질문하러 가기 →',
    text: '지표와 정책을 섞어 물으면 검토한 정책 자료를 근거로 답합니다. 답 옆의 번호로 근거와 원문을 확인할 수 있습니다.',
  },
]

export function Home() {
  const [question, setQuestion] = useState('')
  const navigate = useNavigate()
  const ask = (event: FormEvent) => {
    event.preventDefault()
    if (question.trim().length >= 2) navigate(`/ask?q=${encodeURIComponent(question.trim())}`)
  }

  return (
    <>
      <section className="hero">
        <div className="wrap hero-grid">
          <div>
            <h1>시장의 숫자와 정책의 흐름을<br />한 번에 읽습니다.</h1>
            <p>집을 사거나 빌리거나 짓는 사람, 정책 흐름을 보는 사람을 위한 주거시장 AI</p>
          </div>
          <form className="hero-ask" onSubmit={ask}>
            <label htmlFor="home-question">KHMI에게 물어보세요</label>
            <div>
              <input id="home-question" type="text" maxLength={300} value={question} placeholder="예: 서울에서 집 살 때 대출은 얼마까지 돼?"
                     onChange={(event) => setQuestion(event.target.value)} />
              <button type="submit" className="button send">AI에게 질문</button>
            </div>
            <p>검토한 정책 자료를 근거로 답하고, 근거 번호를 함께 보여 드립니다.</p>
          </form>
        </div>
      </section>
      <div className="wrap section">
        <div className="feature-grid">
          {FEATURES.map((feature) => (
            <Link key={feature.to} to={feature.to} className="card feature">
              <h2>
                {feature.title}
                <span className={feature.ready ? 'chip chip-ok' : 'chip chip-plain'}>{feature.ready ? '동작' : '준비 중'}</span>
              </h2>
              <p>{feature.text}</p>
              <span className="go">{feature.go}</span>
            </Link>
          ))}
        </div>
      </div>
    </>
  )
}
