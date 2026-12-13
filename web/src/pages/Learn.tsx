// 부동산 기초: 용어, 매매·전세·월세 계약 절차, 개발과 투자 검토의 틀. 기존 KHMI 의 학습 화면(frontend/js/learn.js)을 옮겼다.
// 공식 자료를 토대로 팀이 편집한 교육용 설명이며, 챗봇이 검색하는 자료이기도 하다.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchKnowledge, type Knowledge, type KnowledgeFlow, type KnowledgeSource } from '../lib/api'
import { matches } from '../lib/text'
import { useApi } from '../lib/useApi'

function SourceLinks({ ids, sources }: { ids: string[]; sources: KnowledgeSource[] }) {
  const list = ids.map((id) => sources.find((source) => source.id === id)).filter((source): source is KnowledgeSource => !!source)
  if (!list.length) return null
  return <p className="source-links">{list.map((source) => <a key={source.id} href={source.url} target="_blank" rel="noreferrer">{source.organization} ↗</a>)}</p>
}

function Flow({ flow, sources }: { flow: KnowledgeFlow; sources: KnowledgeSource[] }) {
  return (
    <>
      <p className="prose">{flow.intro}</p>
      <ol className="steps">
        {flow.steps.map((step) => (
          <li key={step.title}>
            <div>
              <strong>{step.title}</strong>
              {step.description}
              {step.checks.length > 0 && <ul>{step.checks.map((check) => <li key={check}>{check}</li>)}</ul>}
            </div>
          </li>
        ))}
      </ol>
      {flow.pitfalls && flow.pitfalls.length > 0 && (
        <div className="brief-note">
          <b>주의할 점</b>
          <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{flow.pitfalls.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
      )}
      {flow.metrics && (
        <div className="table-scroll">
          <table className="table table-stack">
            <caption className="sr-only">투자 평가 지표</caption>
            <thead><tr><th scope="col">지표</th><th scope="col">계산</th><th scope="col">뜻</th><th scope="col">주의</th></tr></thead>
            <tbody>{flow.metrics.map((metric) => <tr key={metric.name}><th scope="row">{metric.name}</th><td className="wide" data-label="계산">{metric.formula}</td><td className="wide" data-label="뜻">{metric.meaning}</td><td className="wide" data-label="주의">{metric.caution}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      <SourceLinks ids={flow.source_ids} sources={sources} />
    </>
  )
}

function Glossary({ data }: { data: Knowledge }) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('전체')
  const categories = ['전체', ...new Set(data.glossary.map((term) => term.category))]
  const shown = data.glossary.filter((term) => (category === '전체' || term.category === category) && matches(`${term.term} ${term.definition} ${term.why}`, query))
  return (
    <section className="card" id="glossary" aria-labelledby="glossary-title" style={{ scrollMarginTop: 16 }}>
      <h2 id="glossary-title">용어 {data.glossary.length}개</h2>
      <div className="filters" style={{ paddingTop: 12 }}>
        <label className="field"><span>검색</span><input type="search" value={query} placeholder="예: LTV, 전세가율, 확정일자" onChange={(event) => setQuery(event.target.value)} /></label>
        <div role="group" aria-label="분류">
          <span className="group-label">분류</span>
          <div className="pill-row">{categories.map((name) => <button key={name} type="button" className="pill small" aria-pressed={category === name} onClick={() => setCategory(name)}>{name}</button>)}</div>
        </div>
        <p className="filters-note" role="status">{shown.length}개</p>
      </div>
      <div className="glossary section">
        {shown.map((term) => (
          <div key={term.id} className="term">
            <span className="row"><strong>{term.term}</strong><span className="chip chip-plain">{term.category}</span></span>
            <span>{term.definition}</span>
            <span className="note">왜 중요한가: {term.why}</span>
            <SourceLinks ids={term.source_ids} sources={data.sources} />
          </div>
        ))}
      </div>
      {shown.length === 0 && <Empty message="일치하는 용어가 없습니다. 다른 낱말로 찾아 보세요." />}
    </section>
  )
}

export function Learn() {
  const knowledge = useApi('knowledge', () => fetchKnowledge())
  const [deal, setDeal] = useState(0)
  const data = knowledge.data
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>부동산 기초</h1>
            <p>용어, 매매·전세·월세 계약 절차, 개발과 투자 검토의 틀을 공식 자료를 토대로 정리했습니다. 궁금한 것은 <Link to="/ask">KHMI에게 묻기</Link>에서 물어볼 수도 있습니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="about" />
      <div className="wrap section stack">
        {knowledge.status === 'loading' && <div className="card"><Loading label="학습 자료를 불러오고 있습니다…" lines={5} /></div>}
        {knowledge.status === 'error' && <div className="card"><ErrorBox message={knowledge.message ?? ''} onRetry={knowledge.reload} /></div>}
        {data && (
          <>
            <p className="banner">{data.scope_note} 원문 확인일 {data.verified_at}.</p>
            <section className="card" id="transactions" aria-labelledby="deal-title" style={{ scrollMarginTop: 16 }}>
              <div className="card-head">
                <h2 id="deal-title">계약 절차</h2>
                <div className="seg" role="group" aria-label="거래 종류">
                  {data.transactions.map((flow, index) => <button key={flow.title} type="button" aria-pressed={deal === index} onClick={() => setDeal(index)}>{flow.title}</button>)}
                </div>
              </div>
              <Flow flow={data.transactions[deal]} sources={data.sources} />
            </section>
            <Glossary data={data} />
            <section className="card" id="development" aria-labelledby="dev-title" style={{ scrollMarginTop: 16 }}>
              <h2 id="dev-title">{data.development.title}</h2>
              <Flow flow={data.development} sources={data.sources} />
            </section>
            <section className="card" id="investment" aria-labelledby="inv-title" style={{ scrollMarginTop: 16 }}>
              <h2 id="inv-title">{data.investment.title}</h2>
              <Flow flow={data.investment} sources={data.sources} />
            </section>
            <details className="card fold-card">
              <summary>참고한 자료 {data.sources.length}건</summary>
              <ul className="source-list">{data.sources.map((source) => <li key={source.id}><a href={source.url} target="_blank" rel="noreferrer">{source.organization} · {source.name} ↗</a></li>)}</ul>
            </details>
          </>
        )}
      </div>
    </>
  )
}
