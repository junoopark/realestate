// 부동산 데이터 › 지역별 동향. 한 지역의 숫자(코드 계산), 검증한 AI 문장, 2016년 이후 흐름과 정책 시점, 다른 지역과의 비교,
// 전세·월세·매매의 한 달 비용 비교를 한 화면에 모았다. 구역마다 따로 불러오므로 하나가 실패해도 나머지는 보인다.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { LineChart } from '../components/LineChart'
import { RankList, SidoMap } from '../components/SidoMap'
import { Empty, ErrorBox, Loading } from '../components/States'
import {
  SIDO, WINDOWS, fetchBundleVars, fetchForecast, fetchLedger, fetchRegionBrief, fetchRegionFacts, fetchRegionsTable, fetchZones, isSido,
  type Forecast, type RegionBrief, type RegionFacts, type RegionsTable,
} from '../lib/api'
import { fmtNumber, periodLabel, signed } from '../lib/format'
import { divergingScale } from '../lib/scale'
import { latestOf, sliceYears, type Bundle } from '../lib/series'
import { useApi, type Loaded } from '../lib/useApi'

const MEASURES = [
  { var: 'V001', key: 'rent', column: 'rent_yoy', name: '월세', color: 'var(--series-rent)' },
  { var: 'V026', key: 'jeonse', column: 'jeonse_yoy', name: '전세', color: 'var(--series-jeonse)' },
  { var: 'V002', key: 'sale', column: 'sale_yoy', name: '매매', color: 'var(--series-sale)' },
] as const
const RANGES = [['2', '2년'], ['5', '5년'], ['all', '2016년부터']] as const

const monthLong = (period: string) => periodLabel(period, true)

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
                  <button key={id} type="button" className="fact-ref" aria-label={`근거 ${id} 보기`} onClick={() => { setCited(sentence.facts); setOpen(true) }}>{id}</button>
                ))}
              </li>
            ))}
          </ul>
          {result.note && <p className="brief-note">{result.note}</p>}
          <p className="brief-meta">
            {result.source === 'llm'
              ? `${result.model} · ${result.usage?.seconds ?? '—'}초 · 문장 속 숫자, 부호, 1년 전 비교, 기준 시점을 사실 목록과 대조했습니다.`
              : '사실 목록의 표기를 그대로 이어 붙인 문장입니다.'}
          </p>
        </div>
      )}

      <details className="evidence" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary>근거 숫자 {facts.facts.length}개와 출처</summary>
        <ol>
          {facts.facts.map((fact) => (
            <li key={fact.id} className={cited.includes(fact.id) ? 'is-cited' : undefined}><b>{fact.id}</b><span>{fact.text}</span></li>
          ))}
        </ol>
        <h3>출처</h3>
        <ul className="source-list">
          {facts.sources.map((source) => <li key={source.var}>{source.label} ({source.source}){source.period ? ` · ${monthLong(source.period)}까지` : ''}</li>)}
        </ul>
        {facts.sources[0]?.url && <p className="chart-note"><a href={facts.sources[0].url} target="_blank" rel="noreferrer">{facts.sources[0].source_name} ↗</a></p>}
      </details>
    </section>
  )
}

/** 향후 3개월 전망: 예측 모델 결과만 옮긴다. 검증을 통과하지 못한 지역은 숫자 대신 그 사실을 보여 준다. */
function ForecastCard({ region, forecast }: { region: string; forecast: Loaded<Forecast> }) {
  const item = forecast.data?.regions.find((entry) => entry.region === region)
  return (
    <section className="card" aria-labelledby="fc-title">
      <div className="card-head">
        <h2 id="fc-title">향후 3개월 · 아파트 월세</h2>
        {item?.published && item.alert && <span className={`chip ${item.alert === 'up' ? 'chip-tight' : item.alert === 'down' ? 'chip-ease' : 'chip-plain'}`}>{item.alert === 'up' ? '▲ 급등 경계' : item.alert === 'down' ? '▼ 급락 경계' : '보통'}</span>}
      </div>
      <p className="card-sub">예측 모델 결과입니다. AI가 숫자를 만들지 않습니다.</p>
      {forecast.status === 'loading' && <Loading label="예측 결과를 불러오고 있습니다…" lines={2} />}
      {forecast.status === 'error' && <ErrorBox message={forecast.message ?? ''} onRetry={forecast.reload} />}
      {forecast.data && !item && <Empty message="이 지역의 예측 자료가 없습니다." />}
      {forecast.data && item && (item.published ? (
        <>
          <div className="tiles">
            <div className="tile">
              <div className="tile-label">{monthLong(forecast.data.target_period)} 예측</div>
              <div className="tile-value">{item.point?.toFixed(1)} <small style={{ fontSize: 14 }}>({signed(item.change_pct)})</small></div>
              <div className="tile-sub">지금 {item.now?.toFixed(1) ?? '–'} · {monthLong(forecast.data.base_period)}</div>
            </div>
            <div className="tile">
              <div className="tile-label">80% 범위 · 신뢰도</div>
              <div className="tile-value">{item.lo?.toFixed(1)}~{item.hi?.toFixed(1)}</div>
              <div className="tile-sub">신뢰도 {item.confidence} · 검증 오차 {item.backtest.mae?.toFixed(2)}%p (직전 값 유지 {item.backtest.baseline_mae?.toFixed(2)}%p)</div>
            </div>
          </div>
          <p className="brief-meta">모델 결과이며 확정된 전망이 아닙니다. 사고팔 시점은 추천하지 않습니다.</p>
        </>
      ) : (
        <p className="brief-note">이 지역은 예측을 공개하지 않습니다. {item.reason} 지금까지의 흐름만 아래 차트에서 보여 드립니다.</p>
      ))}
      <p style={{ marginTop: 10 }}><Link to={`/forecast?region=${encodeURIComponent(region)}`} className="more">예측 지표에서 범위·검증 결과 보기 →</Link></p>
    </section>
  )
}

/** 2016년 이후 매매·전세·월세 흐름. 세로선은 정책 기조가 바뀐 주요 대책, 음영은 규제지역이던 기간이다. */
function FlowChart({ region, bundle }: { region: string; bundle: Loaded<Bundle> }) {
  const [range, setRange] = useState<(typeof RANGES)[number][0]>('all')
  const ledger = useApi('ledger', () => fetchLedger())
  const zones = useApi('zones', () => fetchZones())
  const metrics = MEASURES.flatMap((measure) => {
    const metric = bundle.data?.metrics.find((item) => item.var === measure.var && item.scope === 'sido' && item.series[region])
    return metric ? [{ ...measure, metric }] : []
  })
  const base = metrics[0]?.metric
  const sliced = base ? sliceYears(base.periods, metrics.map((item) => item.metric.series[region]), range === 'all' ? Infinity : Number(range)) : null
  const periods = sliced?.periods ?? []
  const indexOf = (month: string) => periods.indexOf(month)
  // 정책 기조 지수를 크게 움직인 대책만 표시한다 (원장에 차트용 이름이 있는 8건. 너무 많으면 읽을 수 없다).
  const events = (ledger.data?.stance.events ?? []).filter((event) => event.counted && event.label)
    .map((event) => ({ index: indexOf(event.date.slice(0, 7)), label: (event.label ?? '').replace(/ 대책$/, '') }))
    .filter((event) => event.index >= 0)
  const shares = zones.data?.shares
  const shareAt = (period: string) => {
    const at = shares?.periods.indexOf(period) ?? -1
    return at >= 0 ? shares?.series[region]?.[at] ?? null : null
  }
  const bands: { from: number; to: number; tone: 'full' | 'part' }[] = []
  periods.forEach((period, index) => {
    const share = shareAt(period)
    const tone = share == null || share <= 0 ? null : share > 0.5 ? 'full' : 'part'
    const last = bands[bands.length - 1]
    if (!tone) return
    if (last && last.to === index - 1 && last.tone === tone) last.to = index
    else bands.push({ from: index, to: index, tone })
  })
  const regText = (share: number | null) => (share == null ? null : share <= 0 ? '규제지역 없음' : share >= 0.999 ? '시군구 전체가 규제지역' : `시군구의 ${Math.round(share * 100)}%가 규제지역`)

  return (
    <section className="card" aria-labelledby="flow-title">
      <div className="card-head">
        <div>
          <h2 id="flow-title">{region} 매매·전세·월세 흐름과 정책 시점</h2>
          <p className="card-sub">한국부동산원 지수 · 세로선 = 주요 대책 발표 · 음영 = 규제지역이던 기간</p>
        </div>
        <div className="seg" role="group" aria-label="기간">
          {RANGES.map(([value, text]) => <button key={value} type="button" aria-pressed={range === value} onClick={() => setRange(value)}>{text}</button>)}
        </div>
      </div>
      {bundle.status === 'loading' && <Loading label="지수를 불러오고 있습니다…" lines={4} />}
      {bundle.status === 'error' && <ErrorBox message={bundle.message ?? ''} onRetry={bundle.reload} />}
      {bundle.data && metrics.length === 0 && <Empty message="이 지역의 가격지수 자료가 없습니다." />}
      {sliced && metrics.length > 0 && (
        <>
          <LineChart periods={periods} height={300} label={`${region} 매매·전세·월세 가격지수`}
                     series={metrics.map((item, index) => ({ key: item.key, name: item.name, color: item.color, values: sliced.rows[index] }))}
                     events={events} bands={bands} tooltipNote={(index) => regText(shareAt(periods[index]))} />
          <div className="map-legend">
            <span><i style={{ background: 'var(--band)' }} />규제지역: 시군구 절반 넘음</span>
            <span><i style={{ background: 'var(--band-soft)', border: '1px solid var(--line)' }} />규제지역: 일부</span>
            {(ledger.status === 'error' || zones.status === 'error') && <span>정책 시점·규제지역 자료를 불러오지 못해 지수만 보여 드립니다.</span>}
          </div>
          <p className="chart-note">
            매매·전세는 아파트 가격지수, 월세는 월세통합가격지수입니다. 규제지역 음영은 그 달 말 시도 안 시군구 가운데 조정대상지역·투기과열지구·투기지역에 든 비율입니다.
            같은 기간을 나란히 놓았을 뿐, 정책이 가격을 움직였다는 뜻은 아닙니다. <Link to="/policy">정책 기조와 대책 →</Link> <Link to="/policy/zones">규제지역 지도 →</Link>
          </p>
        </>
      )}
    </section>
  )
}

/** 17개 시도 가운데 어디쯤인지: 지도와 순위. */
function CompareBlock({ region, table, onSelect }: { region: string; table: Loaded<RegionsTable>; onSelect: (region: string) => void }) {
  const [measure, setMeasure] = useState<(typeof MEASURES)[number]['key']>('rent')
  const picked = MEASURES.find((item) => item.key === measure) ?? MEASURES[0]
  const column = table.data?.columns.find((item) => item.key === picked.column)
  const values = Object.fromEntries((table.data?.rows ?? []).map((row) => [row.region, row.values[picked.column]]))
  const scale = divergingScale(Object.values(values))
  const format = (value: number) => signed(value)
  return (
    <section className="card" aria-labelledby="compare-title">
      <div className="card-head">
        <div>
          <h2 id="compare-title">17개 시도 가운데 {region}</h2>
          <p className="card-sub">{picked.name} 가격지수 1년 변화{column?.period ? ` · ${monthLong(column.period)} 기준` : ''} · 지도나 순위에서 지역을 누르면 바뀝니다</p>
        </div>
        <div className="seg" role="group" aria-label="지표">
          {MEASURES.map((item) => <button key={item.key} type="button" aria-pressed={measure === item.key} onClick={() => setMeasure(item.key)}>{item.name}</button>)}
        </div>
      </div>
      {table.status === 'loading' && <Loading label="17개 시도 자료를 불러오고 있습니다…" lines={4} />}
      {table.status === 'error' && <ErrorBox message={table.message ?? ''} onRetry={table.reload} />}
      {table.data && (
        <div className="map-layout" style={{ marginTop: 12 }}>
          <SidoMap values={values} colorOf={scale.colorOf} format={format} caption={`${picked.name} 1년 변화`} selected={region} onSelect={onSelect} legend={scale.legend}
                   label={`17개 시도 ${picked.name} 가격지수 1년 변화 지도. 값은 옆의 순위표에 있습니다.`} />
          <RankList values={values} colorOf={scale.colorOf} format={format} selected={region} onSelect={onSelect} label={`${picked.name} 1년 변화 순위`} />
        </div>
      )}
      <p style={{ marginTop: 10 }}><Link to="/region/compare" className="more">지역 비교에서 여러 지표를 함께 보기 →</Link></p>
    </section>
  )
}

const won = (value: number) => `${fmtNumber(Math.round(value), 0)}만 원`

/** 같은 집을 매매·전세·월세로 살 때의 한 달 비용을 공표된 비율로 계산한다. 어느 쪽이 낫다는 판단은 하지 않는다. */
function CostCalc({ region, facts, bundle }: { region: string; facts: RegionFacts | null; bundle: Bundle | null }) {
  const [price, setPrice] = useState(50000)
  const [deposit, setDeposit] = useState(30000)
  const [cash, setCash] = useState(15000)
  const [monthlyDeposit, setMonthlyDeposit] = useState(5000)
  const conversionRow = facts?.rows.find((row) => row.key === 'conversion')
  const ratioRow = facts?.rows.find((row) => row.key === 'jeonse_ratio')
  const conversion = conversionRow ? parseFloat(conversionRow.now) : null
  const rate = (varId: string) => {
    const metric = bundle?.metrics.find((item) => item.var === varId && item.scope === 'nation')
    const latest = metric ? latestOf(metric, Object.keys(metric.series)[0]) : null
    return latest ? { value: latest.value, period: latest.period, label: metric?.label ?? '' } : null
  }
  const mortgage = rate('V056')
  const jeonseLoan = rate('V057')
  const number = (value: number, set: (next: number) => void, label: string, hint: string) => (
    <label className="field">
      <span>{label}</span>
      <input type="number" inputMode="numeric" min={0} max={500000} step={500} value={value} onChange={(event) => set(Math.max(0, Math.min(500000, Number(event.target.value) || 0)))} />
      <small className="note">{hint}</small>
    </label>
  )
  const buyLoan = Math.max(0, price - cash)
  const jeonseBorrow = Math.max(0, deposit - cash)
  const rentBorrow = Math.max(0, monthlyDeposit - cash)
  const ready = conversion != null && mortgage && jeonseLoan
  const rentMonthly = ready ? ((Math.max(0, deposit - monthlyDeposit) * conversion) / 100 / 12) : 0

  return (
    <section className="card" id="cost" aria-labelledby="cost-title" style={{ scrollMarginTop: 16 }}>
      <h2 id="cost-title">{region}에서 매매·전세·월세로 살 때의 한 달 비용</h2>
      <p className="card-sub">금액을 넣으면 공표된 전월세전환율과 평균 대출금리로 계산합니다. 입력한 값은 이 화면에서만 쓰고 서버로 보내지 않습니다.</p>
      {!ready ? <Loading label="전월세전환율과 대출금리를 불러오고 있습니다…" lines={2} /> : (
        <>
          <div className="calc">
            {number(price, setPrice, '매매가격 (만 원)', '사려는 집의 가격')}
            {number(deposit, setDeposit, '전세 보증금 (만 원)', '같은 집의 전세 보증금')}
            {number(monthlyDeposit, setMonthlyDeposit, '월세 보증금 (만 원)', '월세로 살 때 맡길 보증금')}
            {number(cash, setCash, '가진 돈 (만 원)', '대출 없이 낼 수 있는 금액')}
          </div>
          <div className="calc-out">
            <div className="tile">
              <div className="tile-label">매매 · 대출 이자만</div>
              <div className="tile-value">월 {won((buyLoan * mortgage.value) / 100 / 12)}</div>
              <div className="tile-sub">대출 {won(buyLoan)} × 주담대 금리 {mortgage.value.toFixed(2)}% ÷ 12</div>
            </div>
            <div className="tile">
              <div className="tile-label">전세 · 대출 이자</div>
              <div className="tile-value">월 {won((jeonseBorrow * jeonseLoan.value) / 100 / 12)}</div>
              <div className="tile-sub">대출 {won(jeonseBorrow)} × 전세자금대출 금리 {jeonseLoan.value.toFixed(2)}% ÷ 12</div>
            </div>
            <div className="tile">
              <div className="tile-label">월세 · 환산 월세{rentBorrow > 0 ? ' + 보증금 대출 이자' : ''}</div>
              <div className="tile-value">월 {won(rentMonthly + (rentBorrow * jeonseLoan.value) / 100 / 12)}</div>
              <div className="tile-sub">(전세 {won(deposit)} − 보증금 {won(monthlyDeposit)}) × 전환율 {conversion.toFixed(2)}% ÷ 12</div>
            </div>
          </div>
          <ul className="formula">
            <li>전월세전환율 {conversion.toFixed(2)}%: {region} 아파트, {conversionRow ? monthLong(conversionRow.period) : ''} (한국부동산원). 전세를 월세로 바꿀 때 적용하는 연 환산 비율입니다.</li>
            <li>주택담보대출 금리 {mortgage.value.toFixed(2)}%, 전세자금대출 금리 {jeonseLoan.value.toFixed(2)}%: 예금은행 신규취급액 가중평균, {monthLong(mortgage.period)} (한국은행). 개인의 실제 금리와 한도는 다릅니다.</li>
            {ratioRow && <li>참고: {region} 아파트 전세가율은 {ratioRow.now}입니다 ({monthLong(ratioRow.period)}). 전세 보증금이 매매가격에서 차지하는 평균 비율입니다.</li>}
            <li>원금 상환, 세금, 중개보수, 관리비, 가진 돈의 기회비용은 넣지 않았습니다. 규제지역에서는 대출 한도가 따로 정해져 있으니 <Link to="/policy">정책 기조와 대책</Link>에서 확인해 주세요.</li>
            <li>어느 쪽이 유리한지 판단하거나 추천하지 않습니다. 계약 전에 확인할 것은 <Link to="/learn#transactions">부동산 기초의 계약 절차</Link>에 정리했습니다.</li>
          </ul>
        </>
      )}
    </section>
  )
}

export function Region() {
  const [params, setParams] = useSearchParams()
  const region = isSido(params.get('region')) ? (params.get('region') as string) : '서울'
  const months = WINDOWS.find((value) => String(value) === params.get('months')) ?? 3
  const choose = (next: { region?: string; months?: number }) =>
    setParams({ region: next.region ?? region, months: String(next.months ?? months) }, { replace: true })

  const facts = useApi(`facts:${region}:${months}`, (signal) => fetchRegionFacts(region, months, signal))
  const brief = useApi(`brief:${region}:${months}`, (signal) => fetchRegionBrief(region, months, signal))
  const bundle = useApi('region-series', () => fetchBundleVars(['V001', 'V026', 'V002', 'V056', 'V057'], '2016-01'))
  const forecast = useApi('forecast', () => fetchForecast())
  const table = useApi('regions-table', () => fetchRegionsTable())

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>지역별 동향 <small>with AI</small></h1>
            <p>지역을 고르면 주요 지표의 현재 값과 변화, 17개 시도 중 순위, 2016년 이후의 흐름과 정책 시점을 한 화면에서 봅니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="data" />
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
            <div className="seg">
              {WINDOWS.map((value) => <button key={value} type="button" aria-pressed={value === months} onClick={() => choose({ months: value })}>{value}개월</button>)}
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
            <ForecastCard region={region} forecast={forecast} />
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
                <ul className="table-note">{facts.data.notes.map((note) => <li key={note}>{note}</li>)}</ul>
                <p style={{ marginTop: 12 }} className="row">
                  <Link to={`/region/report?region=${encodeURIComponent(region)}`} className="button">이 지역 검토 보고서 만들기 →</Link>
                  <Link to="/dashboard" className="button">전체 지표 보기</Link>
                </p>
              </div>
            )}
          </section>
        </div>

        <div className="section stack">
          <FlowChart region={region} bundle={bundle} />
          <CompareBlock region={region} table={table} onSelect={(name) => choose({ region: name })} />
          <CostCalc region={region} facts={facts.data?.region === region ? facts.data : null} bundle={bundle.data} />
        </div>
      </div>
    </>
  )
}
