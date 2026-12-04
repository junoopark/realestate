// 정책 브리핑 › 새 발표. 공식 발표를 6시간마다 수집해 자동으로 추린 요약, 수집 후보, 수집 출처를 보여 준다.
// 기존 KHMI 의 '부동산 정책' 화면(frontend/js/policies.js)을 옮겼다. 자동 요약은 원문 문장을 발췌한 것이며 AI 를 쓰지 않는다.
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchMonitor, fetchPolicies, type Monitor, type Policies, type PolicyBrief, type PolicySource } from '../lib/api'
import { kstText } from '../lib/format'
import { recordUsage } from '../lib/telemetry'
import { matches } from '../lib/text'
import { useApi } from '../lib/useApi'

const TABS = [['briefs', '주요 정책 정리'], ['monitor', '새 발표 모니터링'], ['sources', '수집 출처와 방법']] as const
const SOURCE_KIND: Record<string, string> = { official_html: '공식 발표 본문', official_pdf: '공식 첨부 PDF', rss_excerpt: '기관 RSS에 제공된 설명문' }
const STATUS: Record<string, string> = {
  ok: '수집 성공', success: '수집 성공', error: '수집 실패 · 이전 자료 유지', failed: '수집 실패 · 이전 자료 유지', pending: '수집 전', never: '수집 전', never_collected: '수집 전',
  storage_unavailable: '저장소 연결 실패',
}

function BriefCard({ policy, verifiedAt }: { policy: PolicyBrief; verifiedAt: string }) {
  const automatic = policy.review_status === 'automatic'
  const target = `brief:${policy.id}`
  const opened = () => recordUsage('policy_open', target, 'policies')
  const path = Array.isArray(policy.impact_path) ? policy.impact_path.join(' → ') : policy.impact_path
  return (
    <details className="item-card" onToggle={(event) => event.currentTarget.open && recordUsage('policy_view', target, 'policies')}>
      <summary>
        <span className="row">
          <span className="chip">{policy.category}</span>
          <span className={automatic ? 'chip chip-plain' : 'chip chip-ok'}>{automatic ? '자동 요약' : '검토 자료'}</span>
          <span className="note">{policy.agency} · 발표 {policy.published_at}</span>
        </span>
        <strong>{policy.title}</strong>
        <span className="sum">{policy.summary}</span>
      </summary>
      <div className="body">
        <div>
          <h3>{automatic ? '원문에서 추린 핵심 문장' : '발표의 핵심'}</h3>
          <ul>{policy.highlights.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
        {automatic ? (
          <div>
            <h3>자동 선정 기준</h3>
            <p>{policy.selection_reason}</p>
            <p className="note">{SOURCE_KIND[policy.source_kind ?? ''] ?? '공식 원문'}에서 문장을 발췌했습니다.{policy.source_stale ? ' 최근 원문 연결에 실패해 이전에 수집한 요약을 표시합니다.' : ''}</p>
          </div>
        ) : policy.risk_points.length > 0 && (
          <div>
            <h3>점검할 리스크 · 학습용 해석</h3>
            <ul>{policy.risk_points.map((item) => <li key={item}>{item}</li>)}</ul>
          </div>
        )}
        {path && <p className="note">영향 경로: {path}</p>}
        <p><b>{policy.status} · 원문에 제시된 일정: {policy.effective_date ?? '원문·후속 공고 확인'}</b>{policy.effective_note ? ` — ${policy.effective_note}` : ''}</p>
        {policy.status_note && <p className="note">{policy.status_note}</p>}
        <p className="source-links">
          <a href={policy.source_url} target="_blank" rel="noreferrer" onClick={opened} onAuxClick={opened}>{policy.source_name || '공식 발표'} 원문 ↗</a>
          {policy.original_source_url && policy.original_source_url !== policy.source_url && <a href={policy.original_source_url} target="_blank" rel="noreferrer" onClick={opened} onAuxClick={opened}>소관 기관 자료 ↗</a>}
          {automatic && policy.excerpt_url && policy.excerpt_url !== policy.source_url && <a href={policy.excerpt_url} target="_blank" rel="noreferrer" onClick={opened} onAuxClick={opened}>발췌한 문서 ↗</a>}
          <span className="note">{automatic ? `자동 요약 ${kstText(policy.generated_at)} · 원문 수집 ${kstText(policy.source_checked_at)}` : `원문 검토 ${policy.verified_at ?? verifiedAt}`}</span>
        </p>
      </div>
    </details>
  )
}

function Briefs({ data }: { data: Policies }) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('전체')
  const policies = [...data.policies].sort((a, b) => b.published_at.localeCompare(a.published_at))
  const categories = ['전체', ...new Set(policies.map((policy) => policy.category))]
  const shown = policies.filter((policy) => (category === '전체' || category === policy.category)
    && matches([policy.title, policy.summary, policy.agency, ...policy.highlights, ...policy.risk_points].join(' '), query))
  const automatic = policies.filter((policy) => policy.review_status === 'automatic').length
  return (
    <>
      <div className="tiles">
        <div className="tile"><div className="tile-label">수록 정책</div><div className="tile-value">{policies.length}건</div><div className="tile-sub">자동 요약 {automatic}건 · 검토 자료 {policies.length - automatic}건</div></div>
        <div className="tile"><div className="tile-label">가장 최근 발표일</div><div className="tile-value">{policies[0]?.published_at ?? '없음'}</div><div className="tile-sub">발표일 최신순으로 보여 드립니다</div></div>
        <div className="tile"><div className="tile-label">자동 수집 확인</div><div className="tile-value">{data.last_checked_at ? kstText(data.last_checked_at).slice(5) : '대기'}</div><div className="tile-sub">6시간마다 · 한국 시간</div></div>
      </div>
      <p className="note" style={{ marginTop: 10 }}>{data.coverage_note}</p>
      {!!data.automation?.failed && <p className="banner" style={{ marginTop: 10 }}>이번 수집에서 원문을 읽지 못한 후보 {data.automation.failed}건은 다음 수집에서 다시 확인합니다.</p>}
      <div className="filters">
        <label className="field"><span>검색</span><input type="search" value={query} placeholder="예: 대출, 공급, 전세, PF" onChange={(event) => setQuery(event.target.value)} /></label>
        <label className="field"><span>주제</span>
          <select value={category} onChange={(event) => setCategory(event.target.value)}>{categories.map((name) => <option key={name}>{name}</option>)}</select>
        </label>
        <p className="filters-note" role="status">{shown.length}건 · 발표일 최신순</p>
      </div>
      <div className="stack section" style={{ gap: 10 }}>
        {shown.map((policy) => <BriefCard key={policy.id} policy={policy} verifiedAt={data.verified_at} />)}
        {shown.length === 0 && <div className="card"><Empty message="일치하는 정책이 없습니다. 검색어나 주제를 바꿔 보세요." /></div>}
      </div>
    </>
  )
}

function SourceStatus({ sources }: { sources: PolicySource[] }) {
  return (
    <div className="grid-auto">
      {sources.map((source) => (
        <div key={source.id} className="tile">
          <div className="tile-label">{source.name}</div>
          <div className="tile-value" style={{ fontSize: 16 }}>{STATUS[source.status ?? ''] ?? source.status}</div>
          <div className="tile-sub">최근 성공 {kstText(source.last_success_at) || '기록 없음'}{source.status === 'ok' ? ` · 키워드 일치 ${source.item_count ?? 0}건` : ''}</div>
          {source.error && <div className="tile-sub">{source.error}</div>}
        </div>
      ))}
    </div>
  )
}

function MonitorList({ data }: { data: Monitor }) {
  const [query, setQuery] = useState('')
  const shown = data.items.filter((item) => matches(`${item.title} ${item.agency} ${item.summary ?? ''} ${(item.matched_keywords ?? []).join(' ')}`, query))
  return (
    <>
      <p className="note">{data.coverage_note}</p>
      <div className="section"><SourceStatus sources={data.sources} /></div>
      <div className="filters">
        <label className="field"><span>검색</span><input type="search" value={query} placeholder="제목·기관·키워드" onChange={(event) => setQuery(event.target.value)} /></label>
        <p className="filters-note" role="status">수집 후보 {shown.length}건 · 정책 내용은 검토하지 않은 목록입니다</p>
      </div>
      <ul className="news-list section">
        {shown.map((item) => {
          const opened = () => recordUsage('policy_open', `monitor:${item.id}`, 'policies')
          return (
            <li key={item.id}>
              <span className="meta"><span className="chip chip-warn">원문 확인 필요</span>{item.agency} · {item.published_at?.slice(0, 10) || '발표일 미확인'} · 키워드 {(item.matched_keywords ?? []).join('·') || '없음'}</span>
              <a href={item.source_url} target="_blank" rel="noreferrer" onClick={opened} onAuxClick={opened}>{item.title} ↗</a>
              {item.summary && <p>원문 발췌: {item.summary}</p>}
              {(item.revision_count ?? 1) > 1 && <p>수집한 제목·개요 변경 {(item.revision_count ?? 1) - 1}회 · 정책 내용이 바뀌었는지는 원문에서 확인해 주세요.</p>}
            </li>
          )
        })}
      </ul>
      {shown.length === 0 && <div className="card"><Empty message="조건에 맞는 수집 후보가 없습니다. 기관별 수집 상태를 함께 확인해 주세요." /></div>}
    </>
  )
}

function Sources({ data }: { data: Policies }) {
  return (
    <div className="stack">
      <section className="card prose">
        <h2>어떻게 모으고 고르나</h2>
        <ul>
          <li>GitHub Actions가 6시간마다 서버의 수집 주소를 부릅니다. 서버가 기관의 RSS와 보도자료 목록을 읽어 주택·임대차·대출 관련 발표를 고릅니다.</li>
          <li>고른 발표는 본문이나 첨부 PDF를 읽어 핵심 문장을 그대로 발췌합니다. 이 단계에는 AI를 쓰지 않으므로, 요약 문장은 모두 원문에 있는 문장입니다.</li>
          <li>사람이 원문을 읽고 정리한 자료는 ‘검토 자료’로, 자동으로 발췌한 자료는 ‘자동 요약’으로 구분해 표시합니다.</li>
          <li>한 번에 읽는 원문 수에 한도가 있어, 밀린 발표는 다음 수집에서 이어서 처리합니다. 원문을 읽지 못하면 이전에 수집한 요약을 그대로 두고 그 사실을 표시합니다.</li>
        </ul>
        <p className="note">{data.reviewed_coverage_note}</p>
      </section>
      <div className="grid-auto">
        {data.sources.map((source) => (
          <section key={source.id} className="card prose">
            <h2>{source.organization}</h2>
            <p>{source.name} · {source.collection_method}</p>
            {source.monitor_topics && <p className="note">살피는 주제: {source.monitor_topics}</p>}
            {source.note && <p className="note">{source.note}</p>}
            <p><a href={source.url} target="_blank" rel="noreferrer">발표 목록 ↗</a></p>
          </section>
        ))}
      </div>
    </div>
  )
}

export function PolicyNews() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.find(([id]) => id === params.get('tab'))?.[0] ?? 'briefs'
  const policies = useApi('policies', () => fetchPolicies())
  const monitor = useApi('monitor', () => fetchMonitor())
  const current = tab === 'monitor' ? monitor : policies
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>새 발표</h1>
            <p>국토교통부·금융위원회·행정안전부의 공식 발표를 6시간마다 수집해 주택 관련 발표를 고르고, 원문의 핵심 문장을 발췌합니다.</p>
          </div>
          <div className="seg" role="group" aria-label="보기">
            {TABS.map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => setParams(id === 'briefs' ? {} : { tab: id }, { replace: true })}>{label}</button>)}
          </div>
        </div>
      </div>
      <SubNav of="/policy" />
      <div className="wrap section">
        {current.status === 'loading' && <div className="card"><Loading label="정책 자료를 불러오고 있습니다…" lines={5} /></div>}
        {current.status === 'error' && <div className="card"><ErrorBox message={current.message ?? ''} onRetry={current.reload} /></div>}
        {tab === 'briefs' && policies.data && <Briefs data={policies.data} />}
        {tab === 'monitor' && monitor.data && <MonitorList data={monitor.data} />}
        {tab === 'sources' && policies.data && <Sources data={policies.data} />}
      </div>
    </>
  )
}
