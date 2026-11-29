import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Empty, ErrorBox, Loading } from '../components/States'
import { TrendChart } from '../components/TrendChart'
import { SIDO, WINDOWS, fetchRegionBrief, fetchRegionFacts, fetchSeries, type RegionBrief, type RegionFacts } from '../lib/api'
import { useApi, type Loaded } from '../lib/useApi'

const CHART_VARS = [
  { var: 'V001', key: 'rent', name: '월세', color: 'var(--series-rent)' },
  { var: 'V026', key: 'jeonse', name: '전세', color: 'var(--series-jeonse)' },
  { var: 'V002', key: 'sale', name: '매매', color: 'var(--series-sale)' },
]

const monthLong = (period: string) => `${period.slice(0, 4)}년 ${Number(period.slice(5, 7))}월`

/** 지금부터 months 개월 전의 'YYYY-MM'. 차트에 보일 기간의 시작이다. */
function monthsAgo(months: number): string {
  const now = new Date()
  const total = now.getFullYear() * 12 + now.getMonth() - months
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

function BriefCard({ facts, brief }: { facts: RegionFacts; brief: Loaded<RegionBrief> }) {
  const [cited, setCited] = useState<string[]>([])
  const [open, setOpen] = useState(false)
  const head = facts.headline
  // 조건을 바꾼 직후에는 brief 가 아직 이전 조건의 문장일 수 있다. 숫자와 조건이 같은 문장만 보여 준다.
  const result = brief.data?.region === facts.region && brief.data.window_months === facts.window_months ? brief.data : null

  return (
    <section className="card" aria-labelledby="brief-title">
      <div className="brief-head">
        <div>
          <h2 id="brief-title">{facts.region} · 최근 {facts.window_months}개월 동향</h2>
          <p className="card-sub">{monthLong(facts.period)} 기준 · 숫자는 코드가 계산하고 문장만 AI가 씁니다</p>
        </div>
        {result && (result.source === 'llm'
          ? <span className="chip chip-ok">AI 작성 · 숫자 검증 통과{result.attempts > 1 ? ' (한 번 다시 씀)' : ''}</span>
          : <span className="chip chip-warn">규칙으로 만든 문장</span>)}
      </div>

      <div className="tiles">
        <div className="tile">
          <div className="tile-label">동향 평가 · 월세통합가격지수</div>
          <div className="tile-value">{head.word} {head.change}</div>
          <div className="tile-sub">월평균 {head.monthly} · {head.of}개 시도 중 {head.rank}위</div>
        </div>
        <div className="tile">
          <div className="tile-label">현재 지수 · {monthLong(facts.period)}</div>
          <div className="tile-value">{head.now}</div>
          <div className="tile-sub">{head.of}개 시도 평균 변화율 {head.average}</div>
        </div>
      </div>

      {!result && brief.status !== 'error' && brief.status !== 'empty' && <Loading label="AI가 문장을 쓰고 있습니다. 숫자를 대조한 뒤 보여 드립니다…" />}
      {brief.status === 'error' && <ErrorBox message={brief.message ?? ''} onRetry={brief.reload} />}
      {brief.status === 'empty' && <Empty message={brief.message ?? ''} />}
      {result && (
        <div>
          <ul className="sentences">
            {result.sentences.map((sentence) => (
              <li key={sentence.text}>
                {sentence.text}
                {sentence.facts.map((id) => (
                  <button key={id} type="button" className="fact-ref" aria-label={`근거 ${id} 보기`}
                          onClick={() => { setCited(sentence.facts); setOpen(true) }}>{id}</button>
                ))}
              </li>
            ))}
          </ul>
          {result.note && <p className="brief-note">{result.note}</p>}
          <p className="brief-meta">
            {result.source === 'llm'
              ? `${result.model} · ${result.usage?.seconds ?? '—'}초 · 문장 속 숫자, 부호, 1년 전 비교를 사실 목록과 대조했습니다.`
              : '사실 목록의 표기를 그대로 이어 붙인 문장입니다.'}
          </p>
        </div>
      )}

      <details className="evidence" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary>근거 숫자 {facts.facts.length}개와 출처</summary>
        <ol>
          {facts.facts.map((fact) => (
            <li key={fact.id} className={cited.includes(fact.id) ? 'is-cited' : undefined}>
              <b>{fact.id}</b>
              <span>{fact.text}</span>
            </li>
          ))}
        </ol>
        <h3>출처</h3>
        <ul className="source-list">
          {facts.sources.map((source) => (
            <li key={source.var}>
              {source.label} ({source.source}){source.period ? ` · ${monthLong(source.period)}까지` : ''}
            </li>
          ))}
        </ul>
        {facts.sources[0]?.url && (
          <p className="chart-note">
            <a href={facts.sources[0].url} target="_blank" rel="noreferrer">{facts.sources[0].source_name} ↗</a>
          </p>
        )}
      </details>
    </section>
  )
}

export function Region() {
  const [params, setParams] = useSearchParams()
  const asked = params.get('region') ?? ''
  const region = (SIDO as readonly string[]).includes(asked) ? asked : '서울'
  const months = WINDOWS.find((value) => String(value) === params.get('months')) ?? 3
  const choose = (next: { region?: string; months?: number }) =>
    setParams({ region: next.region ?? region, months: String(next.months ?? months) }, { replace: true })

  const facts = useApi(`facts:${region}:${months}`, (signal) => fetchRegionFacts(region, months, signal))
  const brief = useApi(`brief:${region}:${months}`, (signal) => fetchRegionBrief(region, months, signal))
  const chart = useApi(`chart:${region}`, (signal) => fetchSeries(CHART_VARS.map((item) => item.var), region, monthsAgo(24), signal))

  const series = CHART_VARS.flatMap((item) => {
    const values = chart.data?.values[item.var]
    return values ? [{ key: item.key, name: item.name, color: item.color, values }] : []
  })

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <h1>지역 브리핑 with AI</h1>
          <p>
            지역을 고르면 주요 지표의 현재 값과 변화, 17개 시도 중 순위를 한 화면에서 봅니다. <Link to="/forecast">예측 지표 →</Link>
          </p>
        </div>
      </div>
      <div className="wrap">
        <div className="filters">
          <div>
            <label htmlFor="region">지역</label>
            <select id="region" value={region} onChange={(event) => choose({ region: event.target.value })}>
              {SIDO.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </div>
          <div role="group" aria-labelledby="window-label">
            <span id="window-label" className="group-label">동향을 볼 기간</span>
            <div className="button-row">
              {WINDOWS.map((value) => (
                <button key={value} type="button" className="button" aria-pressed={value === months} onClick={() => choose({ months: value })}>
                  {value}개월
                </button>
              ))}
            </div>
          </div>
          <p className="filters-note">기간은 동향 평가와 AI 문장에 적용됩니다. 표의 변화는 1년 전과 비교합니다.</p>
        </div>

        <div className="section grid-2">
          <div className="stack">
            {facts.status === 'loading' && <div className="card"><Loading label="지표를 받아 숫자를 계산하고 있습니다…" lines={4} /></div>}
            {facts.status === 'error' && <div className="card"><ErrorBox message={facts.message ?? ''} onRetry={() => { facts.reload(); brief.reload() }} /></div>}
            {facts.status === 'empty' && <div className="card"><Empty message={facts.message ?? ''} /></div>}
            {facts.data && (
              <div className={facts.refreshing ? 'refreshing' : undefined}>
                <BriefCard key={`${facts.data.region}:${facts.data.window_months}`} facts={facts.data} brief={brief} />
              </div>
            )}

            <section className="card" aria-labelledby="chart-title">
              <h2 id="chart-title">가격지수 흐름</h2>
              <p className="card-sub">{chart.data?.region ?? region} · 월세·전세·매매 · 최근 24개월 · 한국부동산원</p>
              {chart.status === 'loading' && <Loading label="지수를 불러오고 있습니다…" lines={4} />}
              {chart.status === 'error' && <ErrorBox message={chart.message ?? ''} onRetry={chart.reload} />}
              {(chart.status === 'empty' || (chart.status === 'ok' && series.length === 0)) && <Empty message="이 지역의 가격지수 자료가 없습니다." />}
              {chart.data && series.length > 0 && (
                <div className={chart.refreshing ? 'refreshing' : undefined}>
                  <TrendChart periods={chart.data.periods} series={series} label={`${chart.data.region} 월세·전세·매매 가격지수`} />
                  <p className="chart-note">한국부동산원 지수(2026년 6월 = 100)입니다. 월세는 월세통합가격지수, 전세와 매매는 아파트 가격지수입니다. 같은 기간을 나란히 놓은 것이며, 서로의 원인이라는 뜻은 아닙니다.</p>
                </div>
              )}
            </section>
          </div>

          <section className="card" aria-labelledby="table-title">
            <h2 id="table-title">{facts.data?.region ?? region} 주요 지표</h2>
            <p className="card-sub">현재 값, 1년 변화, 17개 시도 중 순위</p>
            {facts.status === 'loading' && <Loading label="지표를 불러오고 있습니다…" lines={6} />}
            {facts.status === 'error' && <ErrorBox message={facts.message ?? ''} onRetry={facts.reload} />}
            {facts.status === 'empty' && <Empty message={facts.message ?? ''} />}
            {facts.data && (
              <div className={facts.refreshing ? 'refreshing' : undefined}>
                <div className="table-scroll">
                  <table className="table">
                    <thead>
                      <tr>
                        <th scope="col">지표</th>
                        <th scope="col">기준 월</th>
                        <th scope="col" className="num">현재</th>
                        <th scope="col" className="num">1년 변화</th>
                        <th scope="col" className="num">순위</th>
                      </tr>
                    </thead>
                    <tbody>
                      {facts.data.rows.map((row) => (
                        <tr key={row.key}>
                          <th scope="row" title={row.label}>{row.name}</th>
                          <td className="period">{row.period.replace('-', '.')}</td>
                          <td className="num">{row.now}</td>
                          <td className="num">{row.change}</td>
                          <td className="num">{row.rank && row.of ? `${row.rank}/${row.of}` : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <ul className="table-note">
                  {facts.data.notes.map((note) => <li key={note}>{note}</li>)}
                </ul>
              </div>
            )}
          </section>
        </div>
      </div>
    </>
  )
}
