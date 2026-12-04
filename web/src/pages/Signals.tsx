// 부동산 데이터 › 시장 특이점. 지역 × 지표에서 평소 범위를 벗어난 값을 한 화면에 모은다.
// '평소'는 그 지역·그 지표의 2016년 이후 값들이다. 좋고 나쁨이나 방향의 판단이 아니며, 원인도 말하지 않는다.
// 목록과 열지도는 서버 코드가 만들고(/ai/signals), 맨 위 요약 세 문장만 AI 가 쓴다(/ai/signals/brief, 검증 후 제공).
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { Sparkline } from '../components/LineChart'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchSignals, fetchSignalsBrief, type Signal, type Signals as SignalsData, type SignalsBrief } from '../lib/api'
import { kstText, periodLabel } from '../lib/format'
import { stepColor, zStep } from '../lib/scale'
import { useApi, type Loaded } from '../lib/useApi'

const DRIVER_PATH: Record<string, string> = { demand: 'demand', supply: 'supply', finance: 'finance', rental: 'rental', trigger: 'trigger', macro: 'macro' }
const LEGEND = [[-4, '4배 이상 낮음'], [-3, '3배'], [-2, '2배'], [0, '평소 범위'], [2, '2배'], [3, '3배'], [4, '4배 이상 높음']] as const

function Brief({ brief }: { brief: Loaded<SignalsBrief> }) {
  const [cited, setCited] = useState<string[]>([])
  const [open, setOpen] = useState(false)
  const data = brief.data
  return (
    <section className="card" aria-labelledby="brief-title">
      <div className="brief-head">
        <div>
          <h2 id="brief-title">이달의 특이점 요약</h2>
          <p className="card-sub">가장 크게 벗어난 사실만 AI에 보내 세 문장으로 묶었습니다. 문장 속 숫자는 사실 목록과 대조했습니다.</p>
        </div>
        {data && (data.source === 'llm' ? <span className="chip chip-ok">AI 작성 · 숫자 검증 통과{data.attempts > 1 ? ' (한 번 다시 씀)' : ''}</span> : <span className="chip chip-warn">규칙으로 만든 문장</span>)}
      </div>
      {brief.status === 'loading' && <Loading label="AI가 요약을 쓰고 있습니다. 숫자를 대조한 뒤 보여 드립니다…" />}
      {brief.status === 'error' && <ErrorBox message={brief.message ?? ''} onRetry={brief.reload} />}
      {data && (
        <>
          <ul className="sentences">
            {data.sentences.map((sentence) => (
              <li key={sentence.text}>
                {sentence.text}
                {sentence.facts.map((id) => <button key={id} type="button" className="fact-ref" aria-label={`근거 ${id} 보기`} onClick={() => { setCited(sentence.facts); setOpen(true) }}>{id}</button>)}
              </li>
            ))}
          </ul>
          {data.note && <p className="brief-note">{data.note}</p>}
          <details className="evidence" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
            <summary>요약의 근거 {data.facts.length}개</summary>
            <ol>{data.facts.map((fact) => <li key={fact.id} className={cited.includes(fact.id) ? 'is-cited' : undefined}><b>{fact.id}</b><span>{fact.text}</span></li>)}</ol>
          </details>
        </>
      )}
    </section>
  )
}

function Heatmap({ data, driver, selected, onSelect }: { data: SignalsData; driver: string; selected: string | null; onSelect: (id: string) => void }) {
  const [tip, setTip] = useState<{ region: string; key: string } | null>(null)
  const indicators = data.indicators.filter((indicator) => driver === 'all' || indicator.driver === driver)
  const flagged = new Set(data.signals.map((signal) => signal.id))
  const cell = tip ? data.matrix[tip.region]?.[tip.key] : null
  const indicator = tip ? data.indicators.find((item) => item.key === tip.key) : null
  return (
    <>
      <div className="heat-wrap">
        {/* 칸마다 지역·지표·값을 읽어 주는 이름을 달았다. 머리글 줄은 눈으로 보는 용도라 화면낭독기에서는 건너뛴다. */}
        <div className="heat" role="group" aria-label="지역과 지표별로 평소와 얼마나 다른지 나타낸 열지도. 같은 값은 아래 목록과 지역 비교 표에 있습니다." style={{ gridTemplateColumns: `52px repeat(${indicators.length}, minmax(34px, 1fr))` }}>
          <div aria-hidden="true" style={{ display: 'contents' }}>
            <span className="heat-head">지역</span>
            {indicators.map((item) => <span key={item.key} className="heat-head" title={`${item.label} (${item.driver_name})`}>{item.short}</span>)}
          </div>
          {data.regions.map((region) => (
            <div key={region} style={{ display: 'contents' }}>
              <span className="heat-name" aria-hidden="true">{region}</span>
              {indicators.map((item) => {
                const value = data.matrix[region]?.[item.key]
                const id = `${region}:${item.key}`
                if (!value || value.z == null) return <span key={item.key} className="heat-cell is-empty" aria-hidden="true" />
                const step = zStep(value.z)
                return (
                  <button key={item.key} type="button" data-step={Math.abs(step)} className={`heat-cell${flagged.has(id) ? ' is-flag' : ''}${selected === id ? ' is-on' : ''}`}
                          style={{ background: stepColor(step) }} aria-label={`${region} ${item.label} ${value.display}, 평소보다 ${Math.abs(value.z).toFixed(1)}배 ${value.z > 0 ? '높음' : '낮음'}${flagged.has(id) ? ', 평소 범위 밖' : ''}`}
                          onClick={() => flagged.has(id) && onSelect(id)} onPointerEnter={() => setTip({ region, key: item.key })} onPointerLeave={() => setTip(null)}
                          onFocus={() => setTip({ region, key: item.key })} onBlur={() => setTip(null)}>
                    {flagged.has(id) ? (value.z > 0 ? '▲' : '▼') : ''}
                  </button>
                )
              })}
            </div>
          ))}
        </div>
      </div>
      <p className="heat-tip" role="status">
        {tip && cell && indicator
          ? <><b>{tip.region} · {indicator.label}</b> {cell.display} ({cell.period ? periodLabel(cell.period, true) : ''}) · 평소보다 {Math.abs(cell.z ?? 0).toFixed(1)}배 {(cell.z ?? 0) > 0 ? '높음' : '낮음'}{flagged.has(`${tip.region}:${tip.key}`) ? ' · 평소 범위 밖' : ''}</>
          : '칸에 마우스를 올리거나 Tab 으로 옮기면 값이 나옵니다. ▲▼ 표시가 있는 칸을 누르면 아래 목록에서 그 항목을 보여 줍니다.'}
      </p>
      <div className="map-legend" aria-hidden="true">
        {LEGEND.map(([step, label]) => <span key={step}><i style={{ background: stepColor(step) }} />{label}</span>)}
        <span><i style={{ background: 'var(--surface)', boxShadow: 'inset 0 0 0 2px var(--ink)' }} />평소 범위 밖 (▲ 높음 · ▼ 낮음)</span>
      </div>
    </>
  )
}

function SignalCard({ signal, driverName, on }: { signal: Signal; driverName: string; on: boolean }) {
  return (
    <li className={`signal-item${on ? ' is-on' : ''}`} id={`signal-${signal.id}`}>
      <div>
        <p className="row">
          <strong>{signal.region} · {signal.label}</strong>
          <span className={`chip ${signal.level === 'strong' ? 'chip-solid' : ''}`}>{signal.direction > 0 ? '▲ 평소보다 높음' : '▼ 평소보다 낮음'}{signal.level === 'strong' ? ' · 크게 벗어남' : ''}</span>
          <span className="chip chip-plain">{driverName}</span>
        </p>
        <p>{signal.sentence}</p>
        <p className="source-links" style={{ marginTop: 4 }}>
          {signal.region !== '전국' && <Link to={`/region?region=${encodeURIComponent(signal.region)}`}>{signal.region} 지역별 동향 →</Link>}
          <Link to={`/dashboard/${DRIVER_PATH[signal.driver] ?? ''}#card-${signal.var}`}>대시보드에서 전체 흐름 →</Link>
        </p>
      </div>
      <Sparkline values={signal.history.values} color="var(--series-1)" label={`${signal.region} ${signal.label} 최근 5년 흐름`} />
    </li>
  )
}

export function Signals() {
  const signals = useApi('signals', () => fetchSignals())
  const brief = useApi('signals-brief', (signal) => fetchSignalsBrief(signal))
  const [driver, setDriver] = useState('all')
  const [region, setRegion] = useState('all')
  const [selected, setSelected] = useState<string | null>(null)
  const data = signals.data
  const drivers = data ? [...new Map(data.indicators.map((item) => [item.driver, item.driver_name])).entries()] : []
  const shown = (data?.signals ?? []).filter((signal) => (driver === 'all' || signal.driver === driver) && (region === 'all' || signal.region === region))
  const busiest = data ? Object.entries(data.counts.by_region).sort((a, b) => b[1] - a[1])[0] : null
  const select = (id: string) => {
    setSelected(id)
    setRegion('all')
    setTimeout(() => document.getElementById(`signal-${id}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 50)
  }

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>시장 특이점</h1>
            <p>지역과 지표마다 2016년 이후의 값들과 견주어, 지금 값이 평소 범위를 벗어난 곳을 찾습니다. 평소와 다르다는 뜻이며 좋다·나쁘다의 판단이 아닙니다.</p>
          </div>
          <Link to="/policy" className="button">정책 기조와 대책에서 점검 →</Link>
        </div>
      </div>
      <SubNav of="data" />
      <div className="wrap section stack">
        {signals.status === 'loading' && <div className="card"><Loading label="17개 시도 × 17개 지표를 지난 값들과 견주고 있습니다…" lines={6} /></div>}
        {signals.status === 'error' && <div className="card"><ErrorBox message={signals.message ?? ''} onRetry={signals.reload} /></div>}
        {data && (
          <>
            <div className="tiles" style={{ marginTop: 0 }}>
              <div className="tile"><div className="tile-label">평소 범위 밖</div><div className="tile-value">{data.counts.total}건</div><div className="tile-sub">17개 시도 × 지표 {data.indicators.length}개 가운데{data.baseline ? ` · 지난 ${data.baseline.months}개월은 달마다 평균 ${data.baseline.mean}건 (${data.baseline.low}~${data.baseline.high}건)` : ''}</div></div>
              <div className="tile"><div className="tile-label">크게 벗어남</div><div className="tile-value">{data.counts.strong}건</div><div className="tile-sub">흩어진 정도의 3배 이상</div></div>
              <div className="tile"><div className="tile-label">가장 많은 지역</div><div className="tile-value">{busiest && busiest[1] > 0 ? `${busiest[0]} ${busiest[1]}건` : '없음'}</div><div className="tile-sub">지역별 건수는 아래 열지도에서</div></div>
              <div className="tile"><div className="tile-label">전국 공통 지표</div><div className="tile-value">{data.national.length ? `${data.national.length}건` : '평소 범위 안'}</div><div className="tile-sub">기준금리 · 대출금리 · 가계대출 · 물가</div></div>
            </div>
            <Brief brief={brief} />
            <section className="card" aria-labelledby="heat-title">
              <div className="card-head">
                <div>
                  <h2 id="heat-title">한눈에 보기</h2>
                  <p className="card-sub">색이 진할수록 평소와 다릅니다 · 파랑 = 평소보다 높음 · 빨강 = 평소보다 낮음 · {data.period ? periodLabel(data.period, true) : ''} 기준(지표마다 다름)</p>
                </div>
                <div className="pill-row" role="group" aria-label="동인">
                  <button type="button" className="pill small" aria-pressed={driver === 'all'} onClick={() => setDriver('all')}>전체</button>
                  {drivers.map(([id, name]) => <button key={id} type="button" className="pill small" aria-pressed={driver === id} onClick={() => setDriver(id)}>{name}</button>)}
                </div>
              </div>
              <Heatmap data={data} driver={driver} selected={selected} onSelect={select} />
            </section>
            <section className="card" aria-labelledby="list-title">
              <div className="card-head">
                <div>
                  <h2 id="list-title">평소 범위를 벗어난 지표 {shown.length}건</h2>
                  <p className="card-sub">크게 벗어난 순서 · 오른쪽 선은 최근 5년의 흐름</p>
                </div>
                <label className="field"><span className="sr-only">지역</span>
                  <select value={region} onChange={(event) => setRegion(event.target.value)} aria-label="지역">
                    <option value="all">모든 지역</option>
                    {data.regions.filter((name) => data.counts.by_region[name] > 0).map((name) => <option key={name} value={name}>{name} ({data.counts.by_region[name]})</option>)}
                  </select>
                </label>
              </div>
              {shown.length ? <ul className="signal-list" style={{ marginTop: 12 }}>{shown.map((signal) => <SignalCard key={signal.id} signal={signal} on={selected === signal.id} driverName={data.indicators.find((item) => item.key === signal.key)?.driver_name ?? ''} />)}</ul>
                : <Empty message="이 조건에서는 평소 범위를 벗어난 지표가 없습니다." />}
              {data.national.length > 0 && (
                <>
                  <h3 style={{ marginTop: 16 }}>전국 공통 지표</h3>
                  <ul className="signal-list" style={{ marginTop: 8 }}>{data.national.map((signal) => <SignalCard key={signal.id} signal={signal} on={false} driverName="금리·거시" />)}</ul>
                </>
              )}
            </section>
            <section className="card prose">
              <h2>어떻게 재나</h2>
              <ul>{data.method.map((line) => <li key={line}>{line}</li>)}</ul>
              <p className="stamp"><span>지표를 기관에서 받은 시각 <b>{kstText(data.data_fetched_at)}</b> (한국 시간)</span><span>자료 한국부동산원 · 통계청 · 국토교통부 · 국토연구원 · 한국은행</span></p>
            </section>
          </>
        )}
      </div>
    </>
  )
}
