// 지역 브리핑 › 예측 지표. 아파트 월세(월세통합가격지수)의 3개월 뒤 값을 예측 모델 결과로 보여 준다.
// 숫자는 모두 서버의 예측 모델(코드)이 계산한다. AI 는 이 숫자를 만들지 않는다.
// 직전 값 유지보다 오차가 작다고 검증된 지역만 예측을 공개하고, 아닌 지역은 그 사실과 지금까지의 흐름만 보여 준다.
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { LineChart } from '../components/LineChart'
import { RankList, SidoMap } from '../components/SidoMap'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchForecast, isSido, type Forecast as ForecastData, type ForecastRegion } from '../lib/api'
import { kstText, periodLabel, signed } from '../lib/format'
import { divergingScale } from '../lib/scale'
import { useApi } from '../lib/useApi'

const ALERT = { up: ['▲ 급등 경계', 'chip-tight'], mid: ['보통', 'chip-plain'], down: ['▼ 급락 경계', 'chip-ease'] } as const
const percent = (value: number | null | undefined) => (value == null ? '–' : `${Math.round(value * 100)}%`)
const span = (window: { from: string | null; to: string | null }) => (window.from && window.to ? `${periodLabel(window.from)}~${periodLabel(window.to)}` : '기간 없음')

function Detail({ item, data }: { item: ForecastRegion; data: ForecastData }) {
  const periods = [...item.history.periods, ...item.path.map((step) => step.period)]
  const past = item.history.values.length
  const blank = <T,>(fill: T) => Array.from({ length: past - 1 }, () => fill)
  const actual = [...item.history.values, ...item.path.map(() => null)]
  // 예측선은 마지막 실제값에서 이어 그린다.
  const predicted = item.published ? [...blank<number | null>(null), item.now, ...item.path.map((step) => step.point)] : []
  const lo = item.published ? [...blank<number | null>(null), item.now, ...item.path.map((step) => step.lo)] : []
  const hi = item.published ? [...blank<number | null>(null), item.now, ...item.path.map((step) => step.hi)] : []
  const shown = item.published ? periods : item.history.periods
  return (
    <section className="card" aria-labelledby="det-title">
      <div className="card-head">
        <h2 id="det-title">{item.region} · 아파트 월세 3개월 예측</h2>
        {item.published && item.alert ? <span className={`chip ${ALERT[item.alert][1]}`}>{ALERT[item.alert][0]}</span> : <span className="chip chip-warn">예측 미공개</span>}
      </div>
      {item.published ? (
        <div className="tiles">
          <div className="tile"><div className="tile-label">{periodLabel(data.base_period, true)} 지수</div><div className="tile-value">{item.now?.toFixed(1) ?? '–'}</div><div className="tile-sub">지금</div></div>
          <div className="tile"><div className="tile-label">{periodLabel(data.target_period, true)} 예측</div><div className="tile-value">{item.point?.toFixed(1)}</div><div className="tile-sub">변화 {signed(item.change_pct)}</div></div>
          <div className="tile"><div className="tile-label">80% 범위</div><div className="tile-value">{item.lo?.toFixed(1)}~{item.hi?.toFixed(1)}</div><div className="tile-sub">검증 기간에 실제값이 든 비율 {percent(item.backtest.coverage80)}</div></div>
          <div className="tile"><div className="tile-label">신뢰도</div><div className="tile-value">{item.confidence}</div><div className="tile-sub">오차 {item.backtest.mae?.toFixed(2)}%p · 직전 값 유지 {item.backtest.baseline_mae?.toFixed(2)}%p</div></div>
        </div>
      ) : (
        <p className="brief-note">이 지역은 예측을 공개하지 않습니다. {item.reason} 아래에는 지금까지의 흐름만 보여 드립니다.</p>
      )}
      <LineChart periods={shown} height={280} label={`${item.region} 월세통합가격지수 최근 2년${item.published ? '과 3개월 예측' : ''}`}
                 series={[
                   { key: 'actual', name: '실제값', color: 'var(--series-1)', values: item.published ? actual : item.history.values },
                   ...(item.published ? [{ key: 'predicted', name: '예측 (모델 결과)', color: 'var(--series-1)', values: predicted, dashedFrom: 0 }] : []),
                 ]}
                 range={item.published ? { name: '80% 범위', lo, hi } : undefined} nowAt={item.published ? past - 1 : undefined} />
      {item.context.length > 0 && (
        <>
          <h3 style={{ marginTop: 14 }}>함께 보는 지표</h3>
          <dl className="kv small" style={{ marginTop: 6 }}>
            {item.context.map((row) => <div key={row.label} style={{ display: 'contents' }}><dt>{row.label}</dt><dd>{row.value} <span className="note">({periodLabel(row.period)})</span></dd></div>)}
          </dl>
        </>
      )}
      <p className="row" style={{ marginTop: 12 }}>
        <Link to={`/region?region=${encodeURIComponent(item.region)}`} className="button">{item.region} 지역 브리핑</Link>
        <Link to={`/ask?q=${encodeURIComponent(`${item.region} 월세는 요즘 어떻고 관련 정책은 뭐가 있어?`)}`} className="button">AI 챗봇에 묻기</Link>
      </p>
    </section>
  )
}

function Body({ data, region, select }: { data: ForecastData; region: string; select: (region: string) => void }) {
  const published = data.regions.filter((item) => item.published)
  const values = Object.fromEntries(data.regions.map((item) => [item.region, item.published ? item.change_pct : null]))
  const scale = divergingScale(Object.values(values))
  const format = (value: number, name: string) => {
    const alert = data.regions.find((item) => item.region === name)?.alert
    return `${signed(value)}${alert === 'up' ? ' ▲' : alert === 'down' ? ' ▼' : ''}`
  }
  const item = data.regions.find((entry) => entry.region === region) ?? data.regions[0]
  const test = data.model.test
  const middle = published.filter((entry) => entry.alert === 'mid')
  const alertNote = data.notes.find((note) => note.startsWith('경보는'))
  return (
    <>
      <div className="alert-tiles">
        <div className="alert-tile up"><p>▲ 급등 경계 · 3개월 예측 +{data.rules.alert_up}% 이상</p><strong>{data.summary.up.length}곳</strong><p>{data.summary.up.join(' · ') || '해당 지역 없음'}</p></div>
        <div className="alert-tile"><p>보통 · 그 사이</p><strong>{middle.length}곳</strong><p>{middle.length ? `${middle.slice(0, 4).map((entry) => entry.region).join(' · ')}${middle.length > 4 ? ` 외 ${middle.length - 4}곳` : ''}` : '해당 지역 없음'}</p></div>
        <div className="alert-tile down"><p>▼ 급락 경계 · 3개월 예측 {data.rules.alert_down}% 이하</p><strong>{data.summary.down.length}곳</strong><p>{data.summary.down.join(' · ') || '해당 지역 없음'}</p></div>
      </div>
      {/* 경보가 과거에 얼마나 맞았는지를 경보 바로 아래에 둔다 (서버가 검증 구간에서 센 값). */}
      {alertNote && <p className="brief-note" style={{ marginTop: 0 }}>{alertNote}</p>}

      <div className="grid-2">
        <section className="card" aria-labelledby="map-title">
          <h2 id="map-title">지역별 3개월 예측 변화</h2>
          <p className="card-sub">{periodLabel(data.base_period, true)} → {periodLabel(data.target_period, true)} · 지도나 순위에서 지역을 누르면 오른쪽이 바뀝니다 · ▲▼는 경보</p>
          <div style={{ marginTop: 10 }}>
            <SidoMap values={values} colorOf={scale.colorOf} format={format} caption="월세지수 3개월 예측 변화" selected={item.region} onSelect={select} legend={scale.legend}
                     label="17개 시도 아파트 월세 3개월 예측 변화 지도. 값은 아래 표에 있습니다." />
            <RankList values={values} colorOf={scale.colorOf} format={format} selected={item.region} onSelect={select} label="3개월 예측 변화 순위" />
          </div>
          {data.summary.withheld.length > 0 && <p className="chart-note">예측을 공개하지 않는 지역: {data.summary.withheld.join(', ')} (지도에서 빈 칸)</p>}
        </section>
        <Detail item={item} data={data} />
      </div>

      <section className="card" aria-labelledby="all-title">
        <h2 id="all-title">17개 시도 한눈에</h2>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">지역</th><th scope="col" className="num">{periodLabel(data.base_period)}</th><th scope="col" className="num">3개월 뒤</th><th scope="col" className="num">변화</th>
                <th scope="col" className="num">80% 범위</th><th scope="col">신뢰도</th><th scope="col">경보</th>
                <th scope="col" className="num" title="검증 기간의 평균 절대 오차 (3개월 변화율의 %p)">모델 오차</th><th scope="col" className="num">직전 값 유지 오차</th><th scope="col" className="num" title="80% 범위 안에 실제값이 든 비율">범위 적중</th>
              </tr>
            </thead>
            <tbody>
              {data.regions.map((row) => (
                <tr key={row.region} className={row.region === item.region ? 'is-on' : undefined}>
                  <th scope="row"><button type="button" className="text-button" style={{ fontSize: 13 }} onClick={() => select(row.region)}>{row.region}</button></th>
                  <td className="num">{row.now?.toFixed(1) ?? '–'}</td>
                  <td className="num">{row.published ? row.point?.toFixed(1) : '미공개'}</td>
                  <td className="num">{row.published ? signed(row.change_pct) : '–'}</td>
                  <td className="num">{row.published ? `${row.lo?.toFixed(1)}~${row.hi?.toFixed(1)}` : '–'}</td>
                  <td>{row.confidence ?? '–'}</td>
                  <td>{row.published && row.alert ? <span className={`chip ${ALERT[row.alert][1]}`}>{ALERT[row.alert][0]}</span> : '–'}</td>
                  <td className="num">{row.backtest.mae?.toFixed(2) ?? '–'}</td>
                  <td className="num">{row.backtest.baseline_mae?.toFixed(2) ?? '–'}</td>
                  <td className="num">{percent(row.backtest.coverage80)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="chart-note">오차는 검증 기간({span(test)})에 3개월 뒤를 예측해 실제값과 견준 평균 절대 오차이고, 단위는 3개월 변화율의 %p입니다. 지수는 한국부동산원 월세통합가격지수입니다.</p>
      </section>

      <div className="grid-even">
        <section className="card prose" aria-labelledby="model-title">
          <h2 id="model-title">어떤 모델인가</h2>
          <p>{data.model.spec}</p>
          <dl className="kv small">
            <dt>기준 모델</dt><dd>{data.model.baseline} (다음 달도 지금과 같다고 보는 가장 단순한 예측)</dd>
            <dt>고를 때 쓴 기간</dt><dd>{span(data.model.validation)} · 모델 오차 {data.model.validation.mae.toFixed(2)}%p · 기준 모델 {data.model.validation.baseline_mae.toFixed(2)}%p</dd>
            <dt>검증한 기간</dt><dd>{span(test)} · 모델 오차 {test.mae.toFixed(2)}%p · 기준 모델 {test.baseline_mae.toFixed(2)}%p · 비교 {test.n}건</dd>
            <dt>80% 범위 적중</dt><dd>{percent(test.coverage80)} (80%에 가까울수록 범위가 맞게 잡힌 것)</dd>
            <dt>공개한 지역</dt><dd>{data.summary.published}곳 / {data.regions.length}곳</dd>
          </dl>
          <details className="fold">
            <summary>견주어 본 후보 {data.model.candidates.length}개</summary>
            <div className="table-scroll">
              <table className="table">
                <thead><tr><th scope="col">후보</th><th scope="col" className="num">고를 때 쓴 기간의 오차(%p)</th></tr></thead>
                <tbody>{data.model.candidates.map((candidate) => <tr key={candidate.spec}><th scope="row">{candidate.spec}</th><td className="num">{candidate.validation_mae.toFixed(3)}</td></tr>)}</tbody>
              </table>
            </div>
          </details>
        </section>
        <section className="card prose" aria-labelledby="rule-title">
          <h2 id="rule-title">공개 기준과 읽는 법</h2>
          <ul>
            <li><b>모델 결과만 보여 드립니다.</b> AI가 숫자를 만들지 않고, 예측 모델이 낸 값만 옮깁니다.</li>
            <li><b>기준 모델보다 나은 지역만 공개합니다.</b> {data.rules.publish}</li>
            <li><b>범위와 신뢰도를 함께 봅니다.</b> 한 숫자 대신 80% 범위를 같이 표시합니다. {data.rules.confidence}</li>
            <li><b>사고팔 시점은 추천하지 않습니다.</b> 판단에 쓸 지표와 정책 조건만 정리해 드립니다.</li>
            {data.notes.filter((note) => note !== alertNote).map((note) => <li key={note}>{note}</li>)}
          </ul>
          <p className="stamp"><span>지표를 기관에서 받은 시각 <b>{kstText(data.data_fetched_at)}</b></span><span>계산 <b>{kstText(data.generated_at)}</b> (한국 시간)</span></p>
        </section>
      </div>
    </>
  )
}

export function Forecast() {
  const [params, setParams] = useSearchParams()
  const forecast = useApi('forecast', () => fetchForecast())
  const region = isSido(params.get('region')) ? (params.get('region') as string) : '서울'
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>예측 지표</h1>
            <p>17개 시도의 아파트 월세가 3개월 뒤 어느 수준일지를 예측 모델 결과로 보여 줍니다. 한 숫자 대신 80% 범위와 신뢰도, 급등·급락 경보를 함께 봅니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="/region" />
      <div className="wrap section stack">
        {forecast.status === 'loading' && <div className="card"><Loading label="예측 모델을 계산하고 있습니다. 처음에는 몇 초 걸립니다…" lines={5} /></div>}
        {forecast.status === 'error' && <div className="card"><ErrorBox message={forecast.message ?? ''} onRetry={forecast.reload} /></div>}
        {forecast.data && (forecast.data.regions.length ? <Body data={forecast.data} region={region} select={(name) => setParams({ region: name }, { replace: true })} />
          : <div className="card"><Empty message="예측을 만들 자료가 없습니다." /></div>)}
      </div>
    </>
  )
}
