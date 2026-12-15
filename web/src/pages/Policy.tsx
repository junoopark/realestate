// 부동산 정책 › 정책 기조와 대책. 정책 기조 지수, 분야별 흐름, 대책별 브리핑과 점검 지표를 한 화면에 둔다.
// 자료는 팀이 공식 발표를 읽고 정리한 정책 원장(/policies/ledger)이다. 대책별 세 문장 브리핑만 AI 가 쓰고(원장을 근거로, 검증 후 제공),
// 정책이 옳은지·효과가 있었는지는 평가하지 않는다. '발표 뒤 지표'는 같은 기간을 나란히 놓은 것이며 정책의 효과를 뜻하지 않는다.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { LineChart } from '../components/LineChart'
import { Empty, ErrorBox, Loading } from '../components/States'
import {
  SIDO, fetchBundleVars, fetchLedger, fetchLedgerBrief, fetchZones, type Ledger, type LedgerNews, type LedgerPolicy, type LedgerBrief, type StanceEvent, type Zones,
} from '../lib/api'
import { dateDots, periodLabel, signed } from '../lib/format'
import type { Bundle } from '../lib/series'
import { matches } from '../lib/text'
import { useApi, type Loaded } from '../lib/useApi'

const KIND_CHIP: Record<string, string> = { tight: 'chip-tight', ease: 'chip-ease', supply: 'chip-supply', protect: 'chip-protect', hold: 'chip-plain', info: '' }
const TABS = [['sum', '세 줄 요약'], ['prev', '이전과 비교'], ['who', '상황별 영향'], ['when', '시행·주의']] as const
const AUDIENCE: Record<string, string> = { buy: '집을 사려는 사람', rent: '전월세로 사는 사람', supply: '집을 짓거나 공급하는 사람', flow: '정책 흐름으로 보면' }
// '같이 볼 지표'의 이름 → 지표 API 의 변수. pct: 변화율(%), diff: 차이(%p)
const WATCH: Record<string, { var: string; mode: 'pct' | 'diff'; unit: string; digits: number }> = {
  매매: { var: 'V002', mode: 'pct', unit: '', digits: 1 }, 전세: { var: 'V026', mode: 'pct', unit: '', digits: 1 }, 월세: { var: 'V001', mode: 'pct', unit: '', digits: 1 },
  전월세전환율: { var: 'V004', mode: 'diff', unit: '%', digits: 2 }, 미분양: { var: 'V038', mode: 'pct', unit: '호', digits: 0 },
}

type Item = { id: string; major: boolean; date: string; cats: string[]; title: string; short: string; policy?: LedgerPolicy; news?: LedgerNews }

const monthsBetween = (from: string, to: string) => (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12 + Number(to.slice(5, 7)) - Number(from.slice(5, 7))

function Stance({ ledger }: { ledger: Ledger }) {
  const stance = ledger.stance
  const counted = stance.events.filter((event) => event.counted)
  const last = counted[counted.length - 1]
  const quiet = last ? monthsBetween(last.date, ledger.as_of) : null
  const position = Math.max(0, Math.min(100, stance.now - 50))
  const recent = ledger.recent_12m ?? {}
  return (
    <div className="grid-3">
      <section className="card stance" aria-labelledby="stance-title">
        <p className="card-sub" id="stance-title">정책 기조 지수 · 기준선 100</p>
        <p className="stance-now"><strong>{stance.now}</strong><span className="chip chip-tight">{stance.label}</span><span>{stance.summary}</span></p>
        <div className="gauge" role="img" aria-label={`50부터 150까지의 눈금에서 지금은 ${stance.now}입니다. 100보다 높으면 강화, 낮으면 완화입니다.`}><i style={{ left: `${position}%` }} /></div>
        <div className="gauge-scale" aria-hidden="true"><span>50 · 완화</span><span>100</span><span>강화 · 150</span></div>
        {last && quiet != null && <p className="note">마지막으로 지수가 바뀐 대책은 {last.label ?? last.title.split(' · ')[0]}({dateDots(last.date)})이고, 그 뒤 {quiet}개월 동안 지수에 넣은 대책 중에는 대출·세금 규칙을 바꾼 것이 없습니다 ({dateDots(ledger.as_of)} 기준). 팀이 검토한 대책 {stance.events.length}건만 세므로, 새 발표는 검토를 거쳐 반영됩니다.</p>}
        <a href="#trend" className="more">2016년 이후 흐름 보기 ↓</a>
      </section>
      <section className="card" aria-labelledby="tools-title">
        <p className="card-sub" id="tools-title">수단별 지금 상태</p>
        <div className="tool-grid">
          {ledger.tools.map((tool) => <div key={tool.name} className="tool"><span>{tool.name}</span><span className={`chip ${KIND_CHIP[tool.kind] ?? 'chip-plain'}`}>{tool.state}</span></div>)}
        </div>
      </section>
      <section className="card" aria-labelledby="recent-title">
        <p className="card-sub" id="recent-title">최근 12개월 대책 · {dateDots(ledger.as_of)} 기준</p>
        <div className="tool-grid">
          <div className="tool"><span style={{ fontSize: 22 }}>{recent.tight ?? 0}</span><span className="chip chip-tight">강화</span></div>
          <div className="tool"><span style={{ fontSize: 22 }}>{recent.ease ?? 0}</span><span className="chip chip-ease">완화</span></div>
          <div className="tool"><span style={{ fontSize: 22 }}>{recent.supply ?? 0}</span><span className="chip chip-supply">공급 확대</span></div>
        </div>
        <p className="note" style={{ marginTop: 10 }}>{stance.scope_note} 지역별 지정은 <Link to="/policy/zones">규제지역 지도</Link>에서 봅니다.</p>
      </section>
    </div>
  )
}

function Flows({ ledger, pick }: { ledger: Ledger; pick: (cat: string) => void }) {
  return (
    <section aria-labelledby="flows-title">
      <div className="section-title"><h2 id="flows-title">분야별 흐름</h2><p>이전 → 전환점 → 지금 · 분야를 누르면 아래 목록이 그 분야로 좁혀집니다</p></div>
      <div className="flows">
        <div className="flow-row head" aria-hidden="true"><span>분야와 지금 방향</span><span>이전</span><span>전환점</span><span>지금</span></div>
        {ledger.flows.map((flow) => (
          <div key={flow.cat} className="flow-row">
            <button type="button" className="flow-cell lead" style={{ textAlign: 'left', cursor: 'pointer', font: 'inherit', color: 'inherit' }} onClick={() => pick(flow.cat)}>
              <strong><small style={{ color: 'var(--link)' }}>{flow.cat}</small>{flow.now}</strong>
              <span><span className="chip chip-warn">체크</span> {flow.check}</span>
            </button>
            {flow.steps.map((step, index) => (
              <div key={step.date + step.title} className={`flow-cell${index === flow.steps.length - 1 ? ' now' : ''}`} data-col={step.stage ?? ['이전', '전환점', '지금'][index]}>
                <strong><small>{step.date}</small>{step.title}</strong>
                <span>{step.sub}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}

/** 대책 하나의 세 문장 브리핑 (AI 작성 · 원장과 대조). */
function AiBrief({ brief, id }: { brief: Loaded<LedgerBrief>; id: string }) {
  const [cited, setCited] = useState<string[]>([])
  const [open, setOpen] = useState(false)
  const data = brief.data?.id === id ? brief.data : null
  return (
    <section className="ai-box" aria-label="AI 브리핑">
      <p className="ai-box-title">
        AI 브리핑{' '}
        {data?.source === 'llm' && <span className="chip chip-plain">AI 작성</span>}
      </p>
      {!data && brief.status !== 'error' && <Loading label="브리핑을 정리하고 있습니다…" lines={2} />}
      {brief.status === 'error' && !data && <ErrorBox message={brief.message ?? ''} onRetry={brief.reload} />}
      {data && (
        <>
          <ul className="sentences" style={{ marginTop: 0 }}>
            {data.sentences.map((sentence) => (
              <li key={sentence.text} style={{ fontSize: 14 }}>
                {sentence.text}
                {sentence.facts.map((fact) => <button key={fact} type="button" className="fact-ref" aria-label={`근거 ${fact} 보기`} onClick={() => { setCited(sentence.facts); setOpen(true) }}>{fact}</button>)}
              </li>
            ))}
          </ul>
          <details className="evidence" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
            <summary>근거로 쓴 원장 항목 {data.facts.length}개</summary>
            <ol>{data.facts.map((fact) => <li key={fact.id} className={cited.includes(fact.id) ? 'is-cited' : undefined}><b>{fact.id}</b><span>{fact.text}</span></li>)}</ol>
          </details>
        </>
      )}
    </section>
  )
}

/** 발표한 달, 석 달 뒤, 지금의 지표 값. 같은 기간을 나란히 놓은 것이며 정책의 효과를 뜻하지 않는다. */
function WatchTable({ policy, bundle, zones }: { policy: LedgerPolicy; bundle: Loaded<Bundle>; zones: Zones | null }) {
  const [region, setRegion] = useState('서울')
  const month = policy.date.slice(0, 7)
  const rows = policy.watch.flatMap((name) => {
    if (name === '규제지역 비중' && zones) {
      const periods = zones.shares.periods
      const series = zones.shares.series[region] ?? []
      const at = periods.indexOf(month)
      if (at < 0) return []
      const percent = (value: number | undefined) => (value == null ? '–' : `${Math.round(value * 100)}%`)
      const last = series.length - 1
      return [{ name, period: periods[last], then: percent(series[at]), later: percent(series[at + 3]), now: percent(series[last]), change: signed(((series[last] ?? 0) - (series[at] ?? 0)) * 100, 0, '%p') }]
    }
    const spec = WATCH[name]
    const metric = spec ? bundle.data?.metrics.find((item) => item.var === spec.var && item.scope === 'sido') : null
    const values = metric?.series[region]
    if (!spec || !metric || !values) return []
    const at = metric.periods.indexOf(month)
    const last = values.findLastIndex((value) => value != null)
    if (at < 0 || last < 0 || values[at] == null) return []
    const show = (value: number | null | undefined) => (value == null ? '–' : `${value.toLocaleString('ko-KR', { minimumFractionDigits: spec.digits, maximumFractionDigits: spec.digits })}${spec.unit}`)
    const then = values[at] as number
    const now = values[last] as number
    return [{ name, period: metric.periods[last], then: show(then), later: show(values[at + 3]), now: show(now), change: spec.mode === 'pct' ? signed((now / then - 1) * 100) : signed(now - then, 2, '%p') }]
  })
  return (
    <section aria-labelledby="watch-title">
      <div className="card-head">
        <h3 id="watch-title">발표 뒤 지표 <span className="note" style={{ fontWeight: 400 }}>· 같이 볼 지표: {policy.watch.join(', ')}</span></h3>
        <label className="field"><span className="sr-only">지역</span>
          <select value={region} aria-label="지역" onChange={(event) => setRegion(event.target.value)}>{SIDO.map((name) => <option key={name}>{name}</option>)}</select>
        </label>
      </div>
      {bundle.status === 'loading' && <Loading label="지표를 불러오고 있습니다…" lines={2} />}
      {bundle.status === 'error' && <ErrorBox message={bundle.message ?? ''} onRetry={bundle.reload} />}
      {bundle.data && (rows.length ? (
        <div className="table-scroll">
          <table className="table table-stack">
            <thead><tr><th scope="col">지표 · {region}</th><th scope="col" className="num">발표한 달 ({periodLabel(month)})</th><th scope="col" className="num">석 달 뒤</th><th scope="col" className="num">지금</th><th scope="col" className="num">발표 뒤 변화</th></tr></thead>
            <tbody>{rows.map((row) => <tr key={row.name}><th scope="row">{row.name}</th><td className="num" data-label={`발표한 달 (${periodLabel(month)})`}>{row.then}</td><td className="num" data-label="석 달 뒤">{row.later}</td><td className="num" data-label="지금">{row.now} <span className="note">({periodLabel(row.period)})</span></td><td className="num" data-label="발표 뒤 변화">{row.change}</td></tr>)}</tbody>
          </table>
        </div>
      ) : <Empty message="이 대책의 발표 달부터 견줄 수 있는 지표 자료가 없습니다." />)}
      <p className="note" style={{ marginTop: 6 }}>같은 기간의 움직임을 나란히 놓은 것입니다. 다른 요인이 함께 작용하므로 정책의 효과를 뜻하지 않습니다. 평소와 다른 움직임은 <Link to="/signals">시장 특이점</Link>에서 확인할 수 있습니다.</p>
    </section>
  )
}

/** 대책급이 아닌 새 발표: 요약과 대상·적용 시점만 보여 준다. */
function NewsDetail({ news, ledger }: { news: LedgerNews; ledger: Ledger }) {
  return (
    <article className="card policy-detail stack" style={{ gap: 12 }} id="policy-detail" aria-labelledby="detail-title">
      <p className="row"><span className="chip">{news.cat}</span><span className={`chip ${KIND_CHIP[news.kind ?? ''] ?? 'chip-plain'}`}>{news.direction ?? news.status}</span><span className="chip chip-plain">{news.status}</span></p>
      <div><h2 id="detail-title">{news.title}</h2><p className="card-sub">{dateDots(news.date)} 발표 · {news.agency} · <a href={news.url} target="_blank" rel="noreferrer">원문 보기 ↗</a></p></div>
      <p className="prose">{news.body ?? news.line}</p>
      <dl className="kv"><dt>대상</dt><dd>{news.who}</dd><dt>적용</dt><dd>{news.when}</dd>{news.checkpoint && <><dt>체크포인트</dt><dd>{news.checkpoint}</dd></>}</dl>
      <p className="note">{ledger.notes?.news ?? '대책급 발표가 아니어서 정책 기조 지수와 기준별 검토에는 넣지 않습니다.'}</p>
    </article>
  )
}

function PolicyDetail({ policy, ledger, bundle, zones }: { policy: LedgerPolicy; ledger: Ledger; bundle: Loaded<Bundle>; zones: Zones | null }) {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>('sum')
  const brief = useApi(`policy-brief:${policy.id}`, (signal) => fetchLedgerBrief(policy.id, signal))
  return (
    <article className="card policy-detail stack" style={{ gap: 14 }} id="policy-detail" aria-labelledby="detail-title">
      <p className="row">
        {policy.cats.map((cat) => <span key={cat} className="chip">{cat}</span>)}
        <span className={`chip ${KIND_CHIP[policy.kind] ?? 'chip-plain'}`}>{policy.direction}</span><span className="chip chip-plain">{policy.status}</span>
      </p>
      <div>
        <h2 id="detail-title">{policy.name}</h2>
        <p className="card-sub">{dateDots(policy.date)} 발표 · {policy.agency} · {policy.sources.map((source) => <a key={source.url} href={source.url} target="_blank" rel="noreferrer" style={{ marginRight: 8 }}>{source.org} 원문 ↗</a>)}</p>
      </div>
      <AiBrief brief={brief} id={policy.id} />
      <p className="prose"><span><b>체크포인트</b> {policy.checkpoint}</span></p>

      <div>
        <div className="tabs" role="tablist" aria-label="상세 보기">
          {TABS.map(([id, label]) => <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
        </div>
        <div className="panel-rows" role="tabpanel">
          {tab === 'sum' && policy.highlights.map((line, index) => <div key={line} className="panel-row"><span>핵심 {index + 1}</span><span>{line}</span></div>)}
          {tab === 'prev' && <div className="panel-row"><span>달라진 점</span><span>{policy.change}</span></div>}
          {tab === 'who' && Object.entries(policy.audience).map(([who, text]) => <div key={who} className="panel-row"><span>{ledger.labels?.audience?.[who] ?? AUDIENCE[who] ?? who}</span><span>{text}</span></div>)}
          {tab === 'when' && <><div className="panel-row"><span>언제부터</span><span>{policy.timing}</span></div><div className="panel-row"><span>주의</span><span>{policy.reading}</span></div></>}
        </div>
      </div>

      <WatchTable key={policy.id} policy={policy} bundle={bundle} zones={zones} />

      <section aria-labelledby="review-title">
        <h3 id="review-title">기준별 검토 <span className="chip chip-plain">중간발표 때 쓴 예시 평가</span></h3>
        <p className="note">{ledger.notes?.review ?? '총점 없이, 원문에 근거가 있는지만 봅니다. 정책이 옳은지·효과가 있었는지는 평가하지 않습니다.'}</p>
        {policy.review.map((row) => (
          <div key={row.name} className="review-row">
            <span><strong>{row.name}</strong><span className="q">{row.question}</span></span>
            <span><span className={`chip ${row.grade === '높음' ? 'chip-ok' : row.grade === '낮음' ? 'chip-warn' : 'chip-plain'}`}>{row.grade}</span></span>
            <span>{row.why}</span>
          </div>
        ))}
      </section>
      <p className="row no-print">
        <Link to={`/ask?q=${encodeURIComponent(policy.ask)}`} className="button primary">KHMI에게 묻기: {policy.ask}</Link>
        {policy.zone && <Link to="/policy/zones" className="button">규제지역 지도에서 보기 →</Link>}
      </p>
    </article>
  )
}

function Trend({ ledger, pick }: { ledger: Ledger; pick: (id: string) => void }) {
  const [shown, setShown] = useState<StanceEvent | null>(null)
  const stance = ledger.stance
  const start = 2016 * 12
  const count = monthsBetween('2016-01', ledger.as_of.slice(0, 7)) + 1
  const periods = Array.from({ length: count }, (_, index) => `${Math.floor((start + index) / 12)}-${String(((start + index) % 12) + 1).padStart(2, '0')}`)
  const values = periods.map((period) => [...stance.points].reverse().find((point) => point.date.slice(0, 7) <= period)?.value ?? null)
  const indexOf = (date: string) => periods.indexOf(date.slice(0, 7))
  const labelled = stance.events.filter((event) => event.counted && event.label).map((event) => ({ index: indexOf(event.date), label: event.label ?? undefined })).filter((event) => event.index >= 0)
  const events = [...stance.events].sort((a, b) => b.date.localeCompare(a.date))
  return (
    <section className="card" id="trend" aria-labelledby="trend-title" style={{ scrollMarginTop: 16 }}>
      <h2 id="trend-title">2016년 이후 정책 기조</h2>
      <p className="card-sub">팀이 공식 발표에서 대출·세제·청약·임대차 규칙의 변화를 확인합니다. 2016년 1월 50점에서 시작해 규칙 하나를 강화하면 5점을 더하고 완화하면 5점을 뺍니다. 예를 들어 2017년 8·2 대책은 규칙 세 개를 강화해 65점에서 80점이 됐습니다.</p>
      <LineChart periods={periods} series={[{ key: 'stance', name: '정책 기조 지수 (전국)', color: 'var(--title)', values }]} stepped height={280}
                 format={(value) => String(Math.round(value))} reference={{ value: 100, label: '기준선 100' }} events={labelled}
                 label="2016년 1월부터의 전국 정책 기조 지수. 시작값은 50, 비교 기준선은 100입니다."
                 tooltipNote={(index) => stance.events.filter((event) => indexOf(event.date) === index).map((event) => event.title).join(' / ') || null} />
      <p className="chart-note">100은 강화·완화 수준을 비교하기 위해 정한 기준선입니다. 공급 확대와 임차인 보호는 사건 목록에 따로 표시하고, 규제지역 지정·해제는 규제지역 지도에서 다룹니다.</p>
      <details className="fold" open>
        <summary>대책 {events.length}건 (최신순) · 눌러서 내용 보기</summary>
        <div className="pill-row">
          {events.map((event) => (
            <button key={event.id} type="button" className="pill small" aria-pressed={shown?.id === event.id} onClick={() => setShown(shown?.id === event.id ? null : event)}>
              <span className={`pill-dot`} style={{ background: event.kind === 'tight' ? 'var(--tight-ink)' : event.kind === 'ease' ? 'var(--ease-ink)' : event.kind === 'supply' ? 'var(--supply-ink)' : 'var(--muted)' }} />
              {dateDots(event.date).slice(2)} {event.label ?? event.title.split(' · ')[0]}
            </button>
          ))}
        </div>
        {shown && (
          <div className="event-tip" role="status">
            <p className="row">{(shown.chips ?? [{ name: shown.kind, kind: shown.kind }]).map((chip) => <span key={chip.name} className={`chip ${KIND_CHIP[chip.kind] ?? 'chip-plain'}`}>{chip.name}</span>)}<span className="note">{dateDots(shown.date)} 발표</span></p>
            <strong>{shown.title}</strong>
            <span>{shown.summary}</span>
            <span className="note">{shown.change}</span>
            <p className="source-links">
              <a href={shown.url} target="_blank" rel="noreferrer">원문 보기 · {shown.org} ↗</a>
              {shown.policy_id && <a href="#policy-detail" onClick={() => pick(shown.policy_id as string)}>위 목록에서 자세히 보기 ↑</a>}
            </p>
          </div>
        )}
        <p className="map-legend">
          <span><i style={{ background: 'var(--tight-ink)' }} />강화 (+)</span><span><i style={{ background: 'var(--ease-ink)' }} />완화 (−)</span>
          <span><i style={{ background: 'var(--supply-ink)' }} />공급 확대 (지수에 넣지 않음)</span><span><i style={{ background: 'var(--muted)' }} />임차인 보호·시장 안정 (지수에 넣지 않음)</span>
        </p>
      </details>
    </section>
  )
}

export function Policy() {
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')
  const ledger = useApi('ledger', () => fetchLedger())
  const zones = useApi('zones', () => fetchZones())
  const bundle = useApi('policy-series', () => fetchBundleVars(['V001', 'V002', 'V026', 'V004', 'V038'], '2016-01'))
  const data = ledger.data
  const items: Item[] = data ? [
    ...data.policies.map((policy) => ({ id: policy.id, major: true, date: policy.date, cats: policy.cats, title: policy.name, short: policy.short, policy })),
    ...data.news.map((news) => ({ id: news.id, major: false, date: news.date, cats: [news.cat], title: news.title, short: news.title, news })),
  ].sort((a, b) => b.date.localeCompare(a.date)) : []
  const categories = ['전체', ...(data?.labels?.categories ?? [...new Set(items.flatMap((item) => item.cats))])]
  const cat = categories.includes(params.get('cat') ?? '') ? (params.get('cat') as string) : '전체'
  const list = items.filter((item) => (cat === '전체' || item.cats.includes(cat)) && matches(`${item.title} ${item.short} ${item.policy?.summary ?? item.news?.line ?? ''}`, query))
  const current = items.find((item) => item.id === params.get('id')) ?? list.find((item) => item.major) ?? list[0] ?? items[0]
  const update = (next: { id?: string; cat?: string }) => {
    const id = next.id ?? (next.cat ? undefined : current?.id)
    const category = next.cat ?? cat
    setParams({ ...(id ? { id } : {}), ...(category !== '전체' ? { cat: category } : {}) }, { replace: true })
  }
  const majors = items.filter((item) => item.major).sort((a, b) => a.date.localeCompare(b.date))

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>정책 기조와 대책 <small>with AI</small></h1>
            <p>2016년 이후 주택정책의 기조와 최근 대책을 정리했습니다. 대책을 고르면 세 문장 브리핑, 앞뒤 정책과의 연결, 발표 뒤 지표를 함께 봅니다.</p>
          </div>
          <Link to="/policy/zones" className="button">시기별 규제지역 지도 →</Link>
        </div>
      </div>
      <SubNav of="policy" />
      <div className="wrap section stack">
        {ledger.status === 'loading' && <div className="card"><Loading label="정책 원장을 불러오고 있습니다…" lines={5} /></div>}
        {ledger.status === 'error' && <div className="card"><ErrorBox message={ledger.message ?? ''} onRetry={ledger.reload} /></div>}
        {data && (
          <>
            <Stance ledger={data} />
            <Flows ledger={data} pick={(category) => { update({ cat: category }); document.getElementById('policy-list')?.scrollIntoView({ block: 'start' }) }} />
            <section aria-labelledby="list-title" id="policy-list" style={{ scrollMarginTop: 16 }}>
              <div className="section-title"><h2 id="list-title">대책과 새 발표</h2><p>주요 대책 {data.policies.length}건 · 새 발표 {data.news.length}건 · {dateDots(data.as_of)}까지</p></div>
              <div className="filters" style={{ paddingTop: 0, marginBottom: 14 }}>
                <div role="group" aria-label="분류">
                  <div className="pill-row">{categories.map((name) => <button key={name} type="button" className="pill small" aria-pressed={cat === name} onClick={() => update({ cat: name })}>{name}</button>)}</div>
                </div>
                <label className="field"><span className="sr-only">정책 검색</span><input type="search" value={query} placeholder="예: 청년, 대출" aria-label="정책 검색" onChange={(event) => setQuery(event.target.value)} /></label>
              </div>
              <div className="policy-layout">
                <nav className="policy-list" aria-label="정책 목록">
                  {list.map((item) => (
                    <button key={item.id} type="button" className="policy-pick" aria-current={current?.id === item.id} onClick={() => update({ id: item.id })}>
                      <small>{item.cats[0]} · {dateDots(item.date)}{item.major ? '' : ' · 새 발표'}</small>
                      <span>{item.title}</span>
                    </button>
                  ))}
                  {list.length === 0 && <p className="note">찾는 정책이 없습니다. 다른 낱말로 검색하거나 분류를 ‘전체’로 바꿔 보세요.</p>}
                </nav>
                {current?.policy ? <PolicyDetail key={current.id} policy={current.policy} ledger={data} bundle={bundle} zones={zones.data} />
                  : current?.news ? <NewsDetail key={current.id} news={current.news} ledger={data} />
                  : <div className="card"><Empty message="보여 드릴 정책이 없습니다." /></div>}
                <aside className="card flow-aside" aria-labelledby="flow-title">
                  <h2 id="flow-title">정책 흐름</h2>
                  {majors.map((item) => (
                    <div key={item.id} style={{ display: 'contents' }}>
                      {item.policy?.relation && <span className="rel">{item.policy.relation} ↓</span>}
                      <button type="button" className="flow-step" aria-current={current?.id === item.id} onClick={() => update({ id: item.id })}>
                        <small>{dateDots(item.date)}</small><span>{item.short}</span>
                        <small><span className={`chip ${KIND_CHIP[item.policy?.kind ?? ''] ?? 'chip-plain'}`}>{item.policy?.direction}</span></small>
                      </button>
                    </div>
                  ))}
                  <Link to="/policy/history" className="more" style={{ marginTop: 8 }}>최근 10년 정책 히스토리 →</Link>
                </aside>
              </div>
            </section>
            <Trend ledger={data} pick={(id) => update({ id })} />
            <p className="note">{data.source_note} 정책 발표는 {dateDots(data.as_of)}까지 반영했습니다. 그 뒤의 발표는 <Link to="/policy/news?tab=monitor">자동 수집 원문 (미검토)</Link>에서 자동으로 수집합니다.</p>
          </>
        )}
      </div>
    </>
  )
}
