// 부동산 데이터 › 예측 지표. 아파트 월세(월세통합가격지수)의 앞날을 예측 모델 결과로 보여 준다.
// 두 모델을 섞지 않고 골라 본다: 서비스 모형(3개월, 이 파일) · 연구 모형(3·6개월, ForecastResearch.tsx · ?model=research).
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
import { ResearchForecastView, type ResearchH } from './ForecastResearch'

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
        <Link to={`/region?region=${encodeURIComponent(item.region)}`} className="button">{item.region} 지역별 동향</Link>
        <Link to={`/ask?q=${encodeURIComponent(`${item.region} 월세는 요즘 어떻고 관련 정책은 뭐가 있어?`)}`} className="button">KHMI에게 묻기</Link>
      </p>
    </section>
  )
}

/**
 * 고른 식이 "최근 k개월 평균 변화가 매달 φ배로 줄며 이어진다"일 때, 그 지역의 이번 예측을 화면에 있는 숫자로 다시 계산해 본다.
 * 화면의 지수는 소수 첫째 자리까지라 서버의 계산과 끝자리가 어긋날 수 있다: 세 달 모두 서버의 예측값과 같을 때만 보여 준다.
 */
function walkthrough(item: ForecastRegion, model: ForecastData['model']) {
  const spec = model.name === 'drift' ? /k=(\d+), φ=([\d.]+)/.exec(model.spec) : null
  if (!spec || !item.published || item.now == null) return null
  const k = Number(spec[1])
  const phi = Number(spec[2])
  const last = item.history.values.length - 1
  const before = item.history.values[last - k]
  const now = item.history.values[last]
  if (before == null || now == null || now !== item.now || !item.path.length) return null
  const monthly = Math.log(now / before) / k                      // 한 달 평균 로그 변화
  let level = now
  const steps = item.path.map((step, index) => {
    const change = monthly * phi ** (index + 1)                    // 다음 달부터 매달 φ배로 줄어든다
    level *= Math.exp(change)
    return { period: step.period, pct: (Math.exp(change) - 1) * 100, level, point: step.point }
  })
  if (steps.some((step) => step.point == null || step.level.toFixed(1) !== step.point.toFixed(1))) return null
  return { k, phi, from: item.history.periods[last - k], to: item.history.periods[last], before, now, monthly: (Math.exp(monthly) - 1) * 100, steps }
}

/** 예측 모델을 만든 순서: 무엇을 맞히나 → 후보 식 → 과거로 돌아가 시험 → 고르기 → 다시 확인 → 범위와 경보. 숫자는 모두 서버 응답에서 온다. */
function ModelCard({ data, item }: { data: ForecastData; item: ForecastRegion }) {
  const { model } = data
  const test = model.test
  const error = (value: number) => `${value.toFixed(2)}%p`
  const drift = model.candidates.filter((candidate) => candidate.name === 'drift')
  const others = model.candidates.filter((candidate) => candidate.name !== 'drift')
  const bestOther = others.length ? Math.min(...others.map((candidate) => candidate.validation_mae)) : null
  const chosen = model.spec.replace(/\s*\([^)]*\)$/, '')
  const walk = walkthrough(item, model)
  const month = (period: string) => periodLabel(period, true)
  return (
    <section className="card" aria-labelledby="model-title">
      <h2 id="model-title">예측 모델을 어떻게 만들었나</h2>
      <p className="card-sub">AI(언어 모델)가 숫자를 짓지 않습니다. 과거 자료로 시험해 고른 계산식 하나가 17개 시도의 예측을 계산합니다.</p>
      <div className="model-grid">
        <ol className="steps">
          <li><div>
            <strong>무엇을 맞히려 하나</strong>
            한국부동산원이 매달 발표하는 아파트 {data.label}가 1·2·3개월 뒤 얼마일지입니다. 17개 시도를 따로 계산하고, 2016년 1월부터의 자료를 씁니다.
          </div></li>
          <li><div>
            <strong>계산식 후보 {model.candidates.length}개를 준비한다</strong>
            <b>최근 흐름이 이어진다고 보는 식 {drift.length}개.</b> 최근 3개월(또는 6개월) 동안 한 달에 평균 몇 % 움직였는지를 구하고, 그 움직임이 다음 달부터 그대로 가거나 매달 0.85배·0.7배로 약해진다고 봅니다.{' '}
            {others.length > 0 && <><b>다른 지표를 함께 보는 식 {others.length}개.</b> 월세 지수의 1·3·6·12개월 변화에 전세·매매가격지수의 변화와 월세·전세 수급동향을 더한 숫자 9가지로 3개월 뒤를 맞히는 회귀식입니다(17개 시도 자료를 한데 모아 맞춘 릿지 회귀).</>}
          </div></li>
          <li><div>
            <strong>과거로 돌아가 시험한다</strong>
            {model.validation.from ? `${month(model.validation.from)}부터 ` : ''}매달 ‘이 달까지 발표된 자료만 안다’고 치고 예측을 만든 다음, 석 달 뒤의 실제 값과 견주었습니다. 나중에 나온 자료를 미리 보고 맞히는 일을 막기 위해서입니다.
            어긋난 정도는 ‘3개월 변화율이 평균 몇 %p 틀렸나’(오차)로 잽니다.
          </div></li>
          <li><div>
            <strong>오차가 가장 작은 식을 고른다</strong>
            {span(model.validation)}의 시험에서 오차가 가장 작았던 식을 골랐습니다: <b>“{chosen}”</b>. 이 식의 오차는 {error(model.validation.mae)}였고,
            ‘지금 값이 석 달 뒤에도 그대로’라고 보는 가장 단순한 예측({model.baseline})은 {error(model.validation.baseline_mae)}였습니다.
            {model.name === 'drift' && bestOther != null && ` 다른 지표를 더 넣은 회귀식(가장 나은 것이 ${error(bestOther)})보다 이 단순한 식이 더 잘 맞았습니다.`}
          </div></li>
          <li><div>
            <strong>고를 때 쓰지 않은 기간으로 다시 확인한다</strong>
            식을 고르는 데 쓰지 않은 {span(test)}의 예측 {test.n}건으로 다시 견주었습니다. 오차는 {error(test.mae)}, 가장 단순한 예측은 {error(test.baseline_mae)}였습니다.
            지역마다도 따로 견주어, 가장 단순한 예측보다 오차가 작았던 지역만 예측을 공개합니다(지금 {data.regions.length}곳 가운데 {data.summary.published}곳).
          </div></li>
          <li><div>
            <strong>범위와 경보를 붙인다</strong>
            예측을 한 숫자로 끝내지 않습니다. 그 지역의 지난 예측이 실제와 얼마나 어긋났는지를 모아, 크게 어긋난 위아래 10%씩을 뺀 폭을 예측값에 붙인 것이 80% 범위입니다
            (다시 확인한 기간에 실제 값이 범위 안에 든 비율 {percent(test.coverage80)}). 3개월 예측 변화가 +{data.rules.alert_up}% 이상이면 급등 경계, {data.rules.alert_down}% 이하면 급락 경계로 표시합니다.
          </div></li>
        </ol>

        <div className="stack">
          {walk ? (
            <div className="walk">
              <h3>{item.region}의 이번 예측을 따라가 보면</h3>
              <ol>
                <li>최근 {walk.k}개월: {month(walk.from)} <b>{walk.before.toFixed(1)}</b> → {month(walk.to)} <b>{walk.now.toFixed(1)}</b>. 한 달에 평균 <b>{signed(walk.monthly, 2)}</b> 움직였습니다.</li>
                <li>이 움직임이 매달 {walk.phi}배로 약해진다고 보면: {walk.steps.map((step) => `${month(step.period)} ${signed(step.pct, 2)}`).join(' · ')}</li>
                <li>{walk.now.toFixed(1)}에 차례로 반영하면: <b>{walk.steps.map((step) => step.level.toFixed(1)).join(' → ')}</b></li>
                <li>3개월 뒤 {item.point?.toFixed(1)}은 지금보다 <b>{signed(item.change_pct)}</b>입니다. 80% 범위 {item.lo?.toFixed(1)}~{item.hi?.toFixed(1)}은 이 지역의 지난 오차로 잡은 폭입니다.</li>
              </ol>
              <p className="note">위 지도나 표에서 다른 지역을 고르면 그 지역의 계산으로 바뀝니다. 화면의 지수는 소수 첫째 자리까지만 보여 드립니다.</p>
            </div>
          ) : !item.published && (
            <p className="brief-note" style={{ marginTop: 0 }}>{item.region}은 예측을 공개하지 않는 지역이라 계산 예시가 없습니다. 예측을 공개하는 지역을 고르면 그 지역의 계산을 따라가 볼 수 있습니다.</p>
          )}
          <div>
            <h3>시험 결과 한눈에</h3>
            <dl className="kv small model-kv">
              <dt>고를 때 쓴 기간</dt><dd>{span(model.validation)} · 고른 식 {error(model.validation.mae)} · 가장 단순한 예측 {error(model.validation.baseline_mae)}</dd>
              <dt>다시 확인한 기간</dt><dd>{span(test)} · 고른 식 {error(test.mae)} · 가장 단순한 예측 {error(test.baseline_mae)} · 비교 {test.n}건</dd>
              <dt>80% 범위 적중</dt><dd>{percent(test.coverage80)} (80%에 가까울수록 범위가 알맞게 잡힌 것)</dd>
              <dt>공개한 지역</dt><dd>{data.summary.published}곳 / {data.regions.length}곳</dd>
            </dl>
          </div>
          <details className="fold">
            <summary>견주어 본 후보 {model.candidates.length}개의 오차</summary>
            <div className="table-scroll">
              <table className="table">
                <thead><tr><th scope="col">후보</th><th scope="col" className="num">고를 때 쓴 기간의 오차(%p)</th></tr></thead>
                <tbody>
                  {model.candidates.map((candidate) => (
                    <tr key={candidate.spec} className={candidate.spec === model.spec ? 'is-on' : undefined}>
                      <th scope="row">{candidate.spec}{candidate.spec === model.spec ? ' ← 고른 식' : ''}</th><td className="num">{candidate.validation_mae.toFixed(3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </div>
      </div>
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

      <ModelCard data={data} item={item} />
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
    </>
  )
}

/** 서비스 모형(3개월, 서버가 계산)의 화면. 연구 모형으로 바꾸면 이 요청은 하지 않는다. */
function ServiceForecast({ region, select }: { region: string; select: (region: string) => void }) {
  const forecast = useApi('forecast', () => fetchForecast())
  return (
    <>
      {forecast.status === 'loading' && <div className="card"><Loading label="예측 모델을 계산하고 있습니다. 처음에는 몇 초 걸립니다…" lines={5} /></div>}
      {forecast.status === 'error' && <div className="card"><ErrorBox message={forecast.message ?? ''} onRetry={forecast.reload} /></div>}
      {forecast.data && (forecast.data.regions.length ? <Body data={forecast.data} region={region} select={select} />
        : <div className="card"><Empty message="예측을 만들 자료가 없습니다." /></div>)}
    </>
  )
}

export function Forecast() {
  const [params, setParams] = useSearchParams()
  const region = isSido(params.get('region')) ? (params.get('region') as string) : '서울'
  const research = params.get('model') === 'research'
  const h: ResearchH = params.get('h') === '6' ? 6 : 3
  // 주소에 지역 · 모형 · 기간을 남겨 링크로 같은 화면을 열 수 있게 한다. 기본값(서울 · 서비스 모형 · 3개월)은 주소에서 뺀다.
  const update = (next: { region?: string; research?: boolean; h?: ResearchH }) => {
    const state = { region, research, h, ...next }
    const query: Record<string, string> = { region: state.region }
    if (state.research) query.model = 'research'
    if (state.research && state.h !== 3) query.h = String(state.h)
    setParams(query, { replace: true })
  }
  const select = (name: string) => update({ region: name })
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>예측 지표</h1>
            <p>17개 시도의 아파트 월세가 앞으로 어느 수준일지를 예측 모델 결과로 보여 줍니다. 한 숫자 대신 80% 범위와 급등·급락 경보, 지난 성적을 함께 봅니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="data" />
      <div className="wrap section stack">
        <div className="row" style={{ flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <div className="seg" role="group" aria-label="예측 모델">
            <button type="button" aria-pressed={!research} onClick={() => update({ research: false })}>서비스 모형 · 3개월</button>
            <button type="button" aria-pressed={research} onClick={() => update({ research: true })}>연구 모형 · 3·6개월</button>
          </div>
          <p className="note" style={{ margin: 0 }}>
            {research ? '경제변수 47개를 쓰는 머신러닝 앙상블(DFMBA 10차 연구). 매일 지표가 바뀌면 다시 계산합니다.' : '과거 시험에서 오차가 가장 작았던 계산식 하나. 서버가 지표로 바로 계산합니다.'}
          </p>
        </div>
        {research ? <ResearchForecastView region={region} select={select} h={h} setH={(value) => update({ h: value })} /> : <ServiceForecast region={region} select={select} />}
      </div>
    </>
  )
}
