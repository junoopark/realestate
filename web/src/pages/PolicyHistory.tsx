// 정책 브리핑 › 정책 히스토리. 최근 10년 주요 주택정책 전환점을 시기별로 최신순으로 읽는다.
// 기존 KHMI 의 정책 연혁 화면(frontend/js/policy-history.js)을 옮겼다. 자료는 팀이 공식 발표를 검토해 정리한 것이다.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchHistory, type HistoryEvent } from '../lib/api'
import { recordUsage } from '../lib/telemetry'
import { matches } from '../lib/text'
import { useApi } from '../lib/useApi'

const TOPICS: Record<string, string> = { finance: '대출·금융', tax: '세금', supply: '공급·정비', rental: '임대차', market: '거래·청약' }
const DIRECTIONS: Record<string, [string, string]> = {
  tighten: ['규제 강화', 'chip-tight'], ease: ['규제 완화', 'chip-ease'], supply: ['공급 확대', 'chip-supply'], protect: ['주거·임차인 보호', 'chip-protect'], stabilize: ['금융 안정', 'chip-plain'],
}
const dots = (date: string) => date.replaceAll('-', '.')

function EventCard({ event }: { event: HistoryEvent }) {
  const target = `history:${event.id}`
  const opened = () => recordUsage('policy_open', target, 'history')
  return (
    <details className="item-card" onToggle={(toggle) => toggle.currentTarget.open && recordUsage('policy_view', target, 'history')}>
      <summary>
        <span className="row">
          {event.directions.map((direction) => <span key={direction} className={`chip ${DIRECTIONS[direction]?.[1] ?? 'chip-plain'}`}>{DIRECTIONS[direction]?.[0] ?? direction}</span>)}
          {event.topics.map((topic) => <span key={topic} className="chip chip-plain">{TOPICS[topic] ?? topic}</span>)}
          <span className="note">{event.agency}</span>
        </span>
        <strong>{event.title}</strong>
        <span className="sum">{event.summary}</span>
      </summary>
      <div className="body">
        <p><b>달라진 점</b> {event.change}</p>
        <p><b>배경</b> {event.context}</p>
        <ul>{event.highlights.map((item) => <li key={item}>{item}</li>)}</ul>
        <p className="note">적용 시점: {event.timing_note}</p>
        <p className="note">읽을 때 유의: {event.reading_note}</p>
        <p className="source-links">
          {event.sources.map((source) => <a key={source.url} href={source.url} target="_blank" rel="noreferrer" onClick={opened} onAuxClick={opened}>{source.organization} · {source.title} ↗</a>)}
        </p>
      </div>
    </details>
  )
}

export function PolicyHistory() {
  const history = useApi('history', () => fetchHistory())
  const [era, setEra] = useState('all')
  const [topic, setTopic] = useState('all')
  const [query, setQuery] = useState('')
  const data = history.data
  const events = (data?.events ?? []).filter((event) => (era === 'all' || event.era === era) && (topic === 'all' || event.topics.includes(topic))
    && matches([event.title, event.short_title, event.date, dots(event.date), event.date.slice(5).split('-').map(Number).join('.'), event.summary, event.change, event.agency, ...event.highlights].join(' '), query))
    .sort((a, b) => b.date.localeCompare(a.date) || b.id.localeCompare(a.id))
  const eras = [...(data?.eras ?? [])].reverse() // 자료는 과거 → 현재 순서라 뒤집어 최신순으로 본다
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>정책 히스토리</h1>
            <p>2016년 이후 주요 주택정책의 전환점을 공식 발표로 확인해 정리했습니다. 발표일 기준이며, 지금 적용되는 규정의 목록은 아닙니다.</p>
          </div>
          <Link to="/policy" className="button">정책 기조 지수로 보기 →</Link>
        </div>
      </div>
      <SubNav of="/policy" />
      <div className="wrap">
        {history.status === 'loading' && <div className="card section"><Loading label="정책 연혁을 불러오고 있습니다…" lines={5} /></div>}
        {history.status === 'error' && <div className="card section"><ErrorBox message={history.message ?? ''} onRetry={history.reload} /></div>}
        {data && (
          <>
            <div className="filters">
              <div role="group" aria-label="시기">
                <span className="group-label">시기</span>
                <div className="pill-row">
                  <button type="button" className="pill small" aria-pressed={era === 'all'} onClick={() => setEra('all')}>전체</button>
                  {eras.map((item) => <button key={item.id} type="button" className="pill small" aria-pressed={era === item.id} onClick={() => setEra(item.id)}>{item.period}</button>)}
                </div>
              </div>
              <label className="field"><span>분야</span>
                <select value={topic} onChange={(event) => setTopic(event.target.value)}>
                  <option value="all">전체</option>
                  {Object.entries(TOPICS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                </select>
              </label>
              <label className="field"><span>검색</span><input type="search" value={query} placeholder="예: 8·2, DSR, 갱신청구권" onChange={(event) => setQuery(event.target.value)} /></label>
              <p className="filters-note" role="status">{events.length}건 · 최신순</p>
            </div>
            <div className="section stack">
              {eras.filter((item) => era === 'all' || item.id === era).map((item) => {
                const list = events.filter((event) => event.era === item.id)
                if (!list.length) return null
                return (
                  <section key={item.id} aria-labelledby={`era-${item.id}`} className="stack" style={{ gap: 12 }}>
                    <div className="era">
                      <h2 id={`era-${item.id}`}>{item.period} · {item.title}</h2>
                      <p>{item.summary} {item.shift}</p>
                    </div>
                    <ol className="timeline">
                      {list.map((event) => (
                        <li key={event.id}>
                          <time dateTime={event.date}>{dots(event.date)}{event.date_kind && event.date_kind !== '발표' ? ` ${event.date_kind}` : ''}</time>
                          <EventCard event={event} />
                        </li>
                      ))}
                    </ol>
                  </section>
                )
              })}
              {events.length === 0 && <div className="card"><Empty message="조건에 맞는 정책이 없습니다. 시기나 분야를 ‘전체’로 바꿔 보세요." /></div>}
              <p className="note">{data.coverage_note} 원문 확인일 {data.verified_at}.</p>
            </div>
          </>
        )}
      </div>
    </>
  )
}
