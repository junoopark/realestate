// 홈. 질문창, 사용자 시나리오 네 가지, 이달의 시장(지도 · 특이점 · 정책)을 둔다.
// 시나리오를 고르면 그 순서를 따라가는 안내 줄이 모든 화면 위에 생긴다. 구역마다 따로 불러오므로 하나가 실패해도 나머지는 보인다.
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Sparkline } from '../components/LineChart'
import { SidoMap } from '../components/SidoMap'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchForecast, fetchLedger, fetchRegionsTable, fetchSignals } from '../lib/api'
import { dateDots, periodLabel } from '../lib/format'
import { divergingScale } from '../lib/scale'
import { SCENARIOS, setScenario, useScenario } from '../lib/scenarios'
import { useApi } from '../lib/useApi'

const MEASURES = [['rent_yoy', '월세'], ['jeonse_yoy', '전세'], ['sale_yoy', '매매']] as const
const KEYS = [['rent_supply', '월세 수급'], ['conversion', '전월세전환율'], ['unsold', '미분양']] as const
const NEWS_CHIP: Record<string, string> = { 확정: 'chip-solid', 시행: 'chip-solid', 계획: '', 발표: '', '확정 아님': 'chip-warn' }
const DEFAULT_ASKS = ['서울에서 집 살 때 대출은 얼마까지 돼?', '10·15 대책은 앞선 대책과 어떻게 이어져?', '전월세전환율이 뭐야?', '세종 전세는 요즘 어때?']

function Scenarios() {
  const active = useScenario()
  const navigate = useNavigate()
  const start = (id: (typeof SCENARIOS)[number]['id']) => {
    const scenario = SCENARIOS.find((item) => item.id === id)
    if (!scenario) return
    setScenario(id)
    navigate(scenario.steps[0].to)
  }
  return (
    <section aria-labelledby="who-title">
      <div className="section-title">
        <h2 id="who-title">어떤 일로 오셨나요?</h2>
        <p>상황을 고르면 볼 화면을 순서대로 안내합니다. 안내는 언제든 끌 수 있습니다.</p>
      </div>
      <div className="scenarios">
        {SCENARIOS.map((scenario) => (
          <article key={scenario.id} className={`scenario${active?.id === scenario.id ? ' is-on' : ''}`} aria-labelledby={`sc-${scenario.id}`}>
            <span className="scenario-who">{scenario.who}</span>
            <h3 id={`sc-${scenario.id}`}>{scenario.goal}</h3>
            <ol>
              {scenario.steps.map((step, index) => <li key={step.to}><b>{index + 1}</b><span><Link to={step.to} onClick={() => setScenario(scenario.id)}>{step.label}</Link> · {step.hint}</span></li>)}
            </ol>
            <button type="button" className={`button${active?.id === scenario.id ? '' : ' primary'}`} onClick={() => start(scenario.id)}>
              {active?.id === scenario.id ? '처음 단계로 가기 →' : '이 순서로 보기 →'}
            </button>
          </article>
        ))}
      </div>
    </section>
  )
}

/** 이달의 시장: 17개 시도 지도와 고른 지역의 숫자. */
function Market() {
  const [region, setRegion] = useState('서울')
  const [measure, setMeasure] = useState<(typeof MEASURES)[number][0]>('rent_yoy')
  const table = useApi('regions-table', () => fetchRegionsTable())
  const forecast = useApi('forecast', () => fetchForecast())
  const data = table.data
  const values = Object.fromEntries((data?.rows ?? []).map((row) => [row.region, row.values[measure]]))
  const row = data?.rows.find((item) => item.region === region)
  const scale = divergingScale(Object.values(values))
  const name = MEASURES.find(([key]) => key === measure)?.[1] ?? ''
  const period = data?.columns.find((column) => column.key === measure)?.period
  const display = (value: number, where: string) => data?.rows.find((item) => item.region === where)?.display[measure] ?? String(value)
  return (
    <section aria-labelledby="market-title">
      <div className="section-title">
        <h2 id="market-title">이달의 시장 <small>with AI</small></h2>
        <p>{period ? `${periodLabel(period, true)} · ` : ''}1년 전 대비 · 한국부동산원 · 지도에서 시도를 누르면 오른쪽이 바뀝니다</p>
      </div>
      {table.status === 'loading' && <div className="card"><Loading label="17개 시도의 지표를 불러오고 있습니다…" lines={5} /></div>}
      {table.status === 'error' && <div className="card"><ErrorBox message={table.message ?? ''} onRetry={table.reload} /></div>}
      {data && row && (
        <div className="grid-2 market-grid">
          <div className="card">
            <div className="seg" role="group" aria-label="지도에 칠할 지표">
              {MEASURES.map(([key, label]) => <button key={key} type="button" aria-pressed={measure === key} onClick={() => setMeasure(key)}>{label}</button>)}
            </div>
            <SidoMap values={values} colorOf={scale.colorOf} format={display} caption={`${name} 가격지수 1년 변화`} selected={region} onSelect={setRegion} legend={scale.legend}
                     label={`17개 시도 ${name} 가격지수 1년 변화 지도. ${region} ${row.display[measure]}. 값은 지역 비교 표에서 볼 수 있습니다.`} />
          </div>
          <div className="stack" style={{ gap: 12 }}>
            <p className="headline-bar">{region} · 1년 동안 월세 {row.display.rent_yoy}, 전세 {row.display.jeonse_yoy}, 매매 {row.display.sale_yoy}</p>
            <div className="mini-grid">
              {MEASURES.map(([key, label]) => (
                <div key={key} className="mini">
                  <div className="mini-head"><span>{label}</span><strong>{row.display[key]}</strong></div>
                  <small>17개 시도 중 {row.ranks[key] ?? '–'}위</small>
                </div>
              ))}
            </div>
            <div className="mini-grid">
              {KEYS.map(([key, label]) => (
                <div key={key} className="mini">
                  <div className="mini-head"><span>{label}</span><strong>{row.display[key]}</strong></div>
                  <small>{row.periods[key] ? periodLabel(row.periods[key] as string) : ''}{row.ranks[key] ? ` · ${row.ranks[key]}위` : ''}</small>
                </div>
              ))}
            </div>
            {forecast.data && (
              <Link to="/forecast" className="mini" style={{ textDecoration: 'none', color: 'inherit', borderStyle: 'dashed' }}>
                <div className="mini-head"><span>예측 지표 · 아파트 월세 3개월</span><strong style={{ fontSize: 15 }}>급등 경계 {forecast.data.summary.up.length}곳{forecast.data.summary.up.length ? ` (${forecast.data.summary.up.join('·')})` : ''} →</strong></div>
                <small>모델 결과만 보여 드리고, 80% 범위와 신뢰도를 함께 표시합니다. 공개 {forecast.data.summary.published}곳 / 17곳</small>
              </Link>
            )}
            <p className="row">
              <Link to={`/region?region=${encodeURIComponent(region)}`} className="button primary">{region} 지역 브리핑 →</Link>
              <Link to="/region/compare" className="button">17개 시도 비교</Link>
              <Link to={`/region/report?region=${encodeURIComponent(region)}`} className="button">검토 보고서</Link>
            </p>
          </div>
        </div>
      )}
    </section>
  )
}

function SignalsCard() {
  const signals = useApi('signals', () => fetchSignals())
  const top = signals.data?.signals.slice(0, 3) ?? []
  return (
    <section className="card" aria-labelledby="sig-title">
      <div className="card-head">
        <h2 id="sig-title">평소와 다른 움직임</h2>
        {signals.data && <span className="chip">{signals.data.counts.total}건</span>}
      </div>
      <p className="card-sub">지역·지표마다 2016년 이후 값들과 견주어 드문 값을 찾습니다</p>
      {signals.status === 'loading' && <Loading label="지표를 지난 값들과 견주고 있습니다…" lines={3} />}
      {signals.status === 'error' && <ErrorBox message={signals.message ?? ''} onRetry={signals.reload} />}
      {signals.data && (top.length ? (
        <ul className="signal-list" style={{ marginTop: 12 }}>
          {top.map((signal) => (
            <li key={signal.id} className="signal-item">
              <div>
                <p className="row"><strong>{signal.region} · {signal.label}</strong><span className="chip chip-plain">{signal.direction > 0 ? '▲ 평소보다 높음' : '▼ 평소보다 낮음'}</span></p>
                <p>{signal.sentence}</p>
              </div>
              <Sparkline values={signal.history.values} label={`${signal.region} ${signal.label} 최근 5년 흐름`} />
            </li>
          ))}
        </ul>
      ) : <Empty message="이번 달에는 평소 범위를 벗어난 지표가 없습니다." />)}
      <p style={{ marginTop: 12 }}><Link to="/signals" className="more">시장 특이점 전체 보기 →</Link></p>
    </section>
  )
}

function PolicyCard() {
  const ledger = useApi('ledger', () => fetchLedger())
  const data = ledger.data
  return (
    <section className="card" aria-labelledby="pol-title">
      <div className="card-head">
        <h2 id="pol-title">정책 브리핑 <small style={{ fontSize: 11, color: 'var(--link)', fontWeight: 500 }}>with AI</small></h2>
        {data && <span className="note">{dateDots(data.as_of)} 기준</span>}
      </div>
      {ledger.status === 'loading' && <Loading label="정책 원장을 불러오고 있습니다…" lines={3} />}
      {ledger.status === 'error' && <ErrorBox message={ledger.message ?? ''} onRetry={ledger.reload} />}
      {data && (
        <>
          <div className="stance" style={{ marginTop: 10 }}>
            <p className="card-sub">정책 기조 지수 · {data.stance.base_note}</p>
            <p className="stance-now"><strong>{data.stance.now}</strong><span className="chip chip-tight">{data.stance.label}</span><span>{data.stance.summary}</span></p>
            <div className="gauge" role="img" aria-label={`50부터 150까지의 눈금에서 지금은 ${data.stance.now}입니다.`}><i style={{ left: `${Math.max(0, Math.min(100, data.stance.now - 50))}%` }} /></div>
            <div className="gauge-scale" aria-hidden="true"><span>50 · 완화</span><span>100</span><span>강화 · 150</span></div>
          </div>
          <div className="pill-row" style={{ marginTop: 10 }}>
            {data.tools.map((tool) => <span key={tool.name} className="chip chip-plain">{tool.name} · {tool.state}</span>)}
          </div>
          <ul className="news-list" style={{ marginTop: 8 }}>
            {data.news.slice(0, 3).map((news) => (
              <li key={news.id}>
                <span className="meta">{dateDots(news.date)} <span className={`chip ${NEWS_CHIP[news.status] ?? ''}`}>{news.status}</span></span>
                <Link to={`/policy?id=${news.id}`}>{news.title}</Link>
                <p>{news.line}</p>
              </li>
            ))}
          </ul>
        </>
      )}
      <p style={{ marginTop: 12 }} className="row"><Link to="/policy" className="more">정책 브리핑에서 전체 흐름 보기 →</Link><Link to="/policy/news">자동 수집한 새 발표</Link></p>
    </section>
  )
}

export function Home() {
  const [question, setQuestion] = useState('')
  const navigate = useNavigate()
  const scenario = useScenario()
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
            <p>정책을 만드는 사람, 지역을 검토하는 투자자, 살 집을 고르는 사람을 위한 주거시장 AI. 공공 통계와 공식 발표만 근거로 씁니다.</p>
          </div>
          <form className="hero-ask" onSubmit={ask}>
            <label htmlFor="home-question">KHMI에게 물어보세요</label>
            <div>
              <input id="home-question" type="text" maxLength={300} value={question} placeholder="지표와 정책을 함께 물어보세요 (예: 서울 월세 요즘 어때?)" onChange={(event) => setQuestion(event.target.value)} />
              <button type="submit" className="button send">AI에게 질문</button>
            </div>
            <div className="pill-row">
              {(scenario?.asks ?? DEFAULT_ASKS).slice(0, 4).map((text) => <Link key={text} to={`/ask?q=${encodeURIComponent(text)}`} className="pill small">{text}</Link>)}
            </div>
            <p>검토한 정책 자료를 근거로 답하고, 근거 번호를 함께 보여 드립니다. 사고팔 시점은 추천하지 않습니다.</p>
          </form>
        </div>
      </section>
      <div className="wrap section stack" style={{ gap: 32 }}>
        <Scenarios />
        <Market />
        <div className="grid-even">
          <SignalsCard />
          <PolicyCard />
        </div>
        <p className="note">
          자료는 한국부동산원·한국은행·통계청·국토교통부의 Open API에서 매일 받고, 정책 발표는 6시간마다 수집합니다. 숫자는 서버 코드가 계산하고 AI는 문장만 씁니다.{' '}
          <Link to="/about#data">데이터와 방법 →</Link> <Link to="/dashboard">전체 지표 51개 →</Link>
        </p>
      </div>
    </>
  )
}
