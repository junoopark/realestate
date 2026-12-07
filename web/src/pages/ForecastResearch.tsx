// 부동산 데이터 › 예측 지표의 본문. DFMBA 10차 연구 모형의 아파트 월세 3·6개월 전망을 보여 준다.
// 숫자는 모두 GitHub Actions 가 연구 모형(model/)으로 계산해 올린 결과다. 화면은 계산하지 않고 옮기기만 한다.
// 3·6개월은 한 지역 안에서 나란히 보여 준다. (예전 서비스 모형의 3개월 예측은 2026-12-07 에 화면에서 내렸다.)
import { Link } from 'react-router-dom'
import { LineChart } from '../components/LineChart'
import { RankList, SidoMap } from '../components/SidoMap'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchBundleVars, fetchResearchBacktest, fetchResearchForecast, type ResearchForecast, type ResearchHorizon, type ResearchRegion } from '../lib/api'
import { fmtAxis, kstText, monthAfter, periodLabel, signed } from '../lib/format'
import { ALERT_LABEL as ALERT, RESEARCH_HORIZONS, alertMark, forecastTail, horizonOf, type ResearchH } from '../lib/research'
import { divergingScale } from '../lib/scale'
import { metricsFor } from '../lib/series'
import { useApi } from '../lib/useApi'

const LEVEL_MONTHS = 24 // 지역 상세 차트가 보여 주는 지난 기간
const percent = (value: number | null | undefined) => (value == null ? '–' : `${Math.round(value * 100)}%`)
const pp = (value: number | null | undefined) => (value == null ? '–' : `${value.toFixed(2)}%p`)
const level = (value: number | null | undefined) => (value == null ? '–' : value.toFixed(1))
const month = (period: string | null | undefined) => (period ? periodLabel(period, true) : '–')
const span = (from: string | null | undefined, to: string | null | undefined) => (from && to ? `${month(from)}~${month(to)}` : '기간 없음')

/** 'V009_주민등록인구_100·로그Δ12' → 번호 · 이름 · 변환. 연구 입력표의 열 이름을 그대로 쓴다. */
function featureParts(feature: string) {
  const parts = feature.split('_')
  if (parts.length < 3) return { id: parts[0], name: parts.slice(1).join(' '), transform: '' }
  return { id: parts[0], name: parts.slice(1, -1).join(' '), transform: parts[parts.length - 1] }
}

function AlertChip({ item }: { item: ResearchHorizon | undefined }) {
  if (!item) return null
  if (!item.published) return <span className="chip chip-warn">{item.h}개월 미공개</span>
  if (!item.alert) return null
  return <span className={`chip ${ALERT[item.alert][1]}`}>{item.h}개월 {ALERT[item.alert][0]}</span>
}

/** 고른 지역의 3·6개월 전망을 나란히: 지금 지수 → 예측 지수 · 변화 · 80% 범위 · 급등·급락 확률. */
function HorizonTile({ item, threshold }: { item: ResearchHorizon; threshold: Record<string, number> }) {
  return (
    <div className="tile">
      <div className="tile-label">{item.h}개월 뒤 · {month(item.target_period)}</div>
      {item.published ? (
        <>
          <div className="tile-value">{level(item.point)}</div>
          <div className="tile-sub">변화 <b>{signed(item.change_pct)}</b> · 80% 범위 {level(item.lo)}~{level(item.hi)} ({signed(item.lo_pct)}~{signed(item.hi_pct)})</div>
          <div className="tile-sub">급등({signed(threshold.up ?? 1, 0)} 이상) 확률 {percent(item.p_up)} · 급락({signed(threshold.down ?? -1, 0)} 이하) {percent(item.p_down)}</div>
        </>
      ) : (
        <>
          <div className="tile-value">미공개</div>
          <div className="tile-sub">{item.reason ?? '공개 기준을 넘지 못했습니다.'}</div>
        </>
      )}
    </div>
  )
}

/** 고른 지역의 최근 2년 지수와 3·6개월 뒤 예측(점선) · 80% 범위. 지수는 지표 패널에서, 예측은 연구 모형 결과에서 온다. */
function LevelChart({ data, item }: { data: ResearchForecast; item: ResearchRegion }) {
  const start = monthAfter(data.base_period, 1 - LEVEL_MONTHS)
  const bundle = useApi(`research-level:${start}`, () => fetchBundleVars(['V001'], start))
  if (bundle.status === 'loading') return <Loading label="지수의 흐름을 불러오고 있습니다…" lines={3} />
  if (bundle.status === 'error') return <ErrorBox message={bundle.message ?? ''} onRetry={bundle.reload} />
  const metric = bundle.data ? metricsFor(bundle.data, 'V001', 'sido').list[0] : undefined
  const values = metric?.series[item.region] ?? []
  const at = metric ? metric.periods.indexOf(data.base_period) : -1
  if (!metric || at < 0 || values[at] == null) return null
  const from = Math.max(0, at - LEVEL_MONTHS + 1)
  const past = values.slice(from, at + 1)
  const tail = forecastTail(item, data.base_period)
  const shown = tail.shown.length > 0
  // 예측선과 범위는 마지막 실제값에서 이어 그린다.
  const ahead = (list: (number | null)[]) => [...past.slice(1).map(() => null), past[past.length - 1], ...list]
  return (
    <div style={{ marginTop: 14 }}>
      <h3>지수 흐름과 전망</h3>
      <LineChart periods={[...metric.periods.slice(from, at + 1), ...tail.periods]} height={260}
                 label={`${item.region} 월세통합가격지수 최근 ${LEVEL_MONTHS / 12}년${shown ? `과 ${tail.shown.map((entry) => entry.h).join('·')}개월 뒤 예측` : ''}`}
                 series={[
                   { key: 'actual', name: '실제 지수', color: 'var(--series-1)', values: [...past, ...tail.periods.map(() => null)] },
                   ...(shown ? [{ key: 'predicted', name: '예측 (연구 모형)', color: 'var(--series-1)', values: ahead(tail.point), dashedFrom: 0, sparse: true }] : []),
                 ]}
                 range={shown ? { name: '80% 범위', lo: ahead(tail.lo), hi: ahead(tail.hi) } : undefined} nowAt={shown ? past.length - 1 : undefined} />
      <p className="chart-note">점선은 {tail.shown.map((entry) => `${entry.h}개월 뒤(${month(entry.target_period)})`).join('와 ') || '예측'}의 예측을 잇습니다. 연구 모형은 그 사이 달을 따로 계산하지 않습니다.</p>
    </div>
  )
}

/** 고른 지역의 지난 예측과 실제: 결정월마다 그때 알 수 있던 자료로 다시 학습해 맞힌 h개월 변화율. */
function BacktestChart({ region, h, item }: { region: string; h: ResearchH; item: ResearchHorizon | undefined }) {
  const backtest = useApi(`research-backtest:${region}:${h}`, () => fetchResearchBacktest(region, h))
  const rows = backtest.data?.rows ?? []
  const stats = item?.backtest
  return (
    <div style={{ marginTop: 14 }}>
      <h3>지난 예측과 실제 · {h}개월 변화율</h3>
      {backtest.status === 'loading' && <Loading label="지난 예측을 불러오고 있습니다…" lines={3} />}
      {backtest.status === 'error' && <ErrorBox message={backtest.message ?? ''} onRetry={backtest.reload} />}
      {backtest.status === 'empty' && <Empty message="이 지역의 지난 예측 기록이 없습니다." />}
      {rows.length > 0 && (
        <>
          <LineChart periods={rows.map((row) => row.t)} height={240} zeroLine label={`${region} ${h}개월 변화율: 결정월마다 연구 모형이 낸 예측과 실제`}
                     format={(value, axis) => (axis ? fmtAxis(value) : `${value.toFixed(2)}%`)} unitLabel="%"
                     series={[
                       { key: 'y', name: '실제 변화', color: 'var(--series-1)', values: rows.map((row) => row.y) },
                       { key: 'e2', name: '연구 모형 예측', color: 'var(--series-2)', values: rows.map((row) => row.e2) },
                     ]} />
          <p className="chart-note">가로축은 결정월(그 달 초에 알 수 있던 자료로 예측한 달)입니다. 0 선은 ‘지금 값 그대로’(직전 값 유지)에 해당합니다.</p>
        </>
      )}
      {stats && (
        <dl className="kv small" style={{ marginTop: 6 }}>
          <dt>평균 오차</dt><dd>연구 모형 {pp(stats.mae)} · 직전 값 유지 {pp(stats.baseline_mae)} · AR(비교용) {pp(stats.ar_mae)} · 비교 {stats.n}개월</dd>
          <dt>80% 범위 적중</dt><dd>{percent(stats.coverage80)}{stats.coverage_n ? ` (${stats.coverage_n}개월, 그때까지의 오차로 잡은 범위에 실제 값이 든 비율)` : ''}</dd>
        </dl>
      )}
    </div>
  )
}

function Detail({ data, item, h }: { data: ResearchForecast; item: ResearchRegion; h: ResearchH }) {
  const threshold = data.model.event_threshold_pct
  return (
    <section className="card" aria-labelledby="research-det-title">
      <div className="card-head">
        <h2 id="research-det-title">{item.region} · 연구 모형 3·6개월 전망</h2>
        <span className="row" style={{ gap: 4 }}>{data.horizons.map((value) => <AlertChip key={value} item={horizonOf(item, value)} />)}</span>
      </div>
      <div className="tiles">
        <div className="tile"><div className="tile-label">{month(data.base_period)} 지수</div><div className="tile-value">{level(item.now)}</div><div className="tile-sub">마지막으로 발표된 달</div></div>
        {item.horizons.map((entry) => <HorizonTile key={entry.h} item={entry} threshold={threshold} />)}
      </div>
      <LevelChart data={data} item={item} />
      <BacktestChart region={item.region} h={h} item={horizonOf(item, h)} />
      {item.horizons.some((entry) => entry.models) && (
        <details className="fold" style={{ marginTop: 10 }}>
          <summary>모형별 예측 변화율 (참고)</summary>
          <div className="table-scroll">
            <table className="table">
              <thead><tr><th scope="col">기간</th><th scope="col" className="num">RF</th><th scope="col" className="num">ET</th><th scope="col" className="num">XGB</th><th scope="col" className="num">세 모형 평균</th><th scope="col" className="num">단순 추세</th><th scope="col" className="num">결합(E2)</th><th scope="col" className="num">AR(비교용)</th></tr></thead>
              <tbody>
                {item.horizons.filter((entry) => entry.models).map((entry) => (
                  <tr key={entry.h}>
                    <th scope="row">{entry.h}개월</th>
                    <td className="num">{signed(entry.models?.rf, 2)}</td><td className="num">{signed(entry.models?.et, 2)}</td><td className="num">{signed(entry.models?.xgb, 2)}</td>
                    <td className="num">{signed(entry.models?.e1, 2)}</td><td className="num">{signed(entry.models?.trend, 2)}</td><td className="num"><b>{signed(entry.change_pct, 2)}</b></td><td className="num">{signed(entry.models?.ar, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="chart-note">결합(E2) = 세 모형 평균과 단순 추세(h × 직전 1개월 변화)를 반씩 섞은 값입니다. 화면의 예측은 E2입니다.</p>
        </details>
      )}
      <p className="row" style={{ marginTop: 12 }}>
        <Link to={`/region?region=${encodeURIComponent(item.region)}`} className="button">{item.region} 지역별 동향</Link>
      </p>
    </section>
  )
}

const MODEL_ROWS: [string, string][] = [['e2', '연구 모형 (E2, 화면의 예측)'], ['e1', '트리 세 모형 평균 (E1)'], ['trend', '단순 추세'], ['ar', 'AR (비교용)'], ['baseline', '직전 값 유지']]

/** 17개 시도를 합친 백테스트 성적: 모형별 오차, 급등·급락 확률의 성적, 경보 적중 기록. */
function TrackRecord({ data }: { data: ResearchForecast }) {
  const summaries = data.horizons.map((h) => ({ h, s: data.summary[String(h)] })).filter((entry) => entry.s)
  const up = data.model.event_threshold_pct.up ?? 1
  const down = data.model.event_threshold_pct.down ?? -1
  return (
    <section className="card" aria-labelledby="research-record-title">
      <h2 id="research-record-title">지난 성적 (백테스트)</h2>
      <p className="card-sub">
        결정월마다 ‘그 달 초에 알 수 있던 자료’로 다시 학습해 예측을 내고, h개월 뒤 실제 값과 견주었습니다. 나중에 나온 자료는 쓰지 않습니다.
        오차는 h개월 변화율이 평균 몇 %p 틀렸는지입니다.
      </p>
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr><th scope="col">모형</th>{summaries.map(({ h }) => <th key={h} scope="col" className="num">{h}개월 오차</th>)}</tr>
          </thead>
          <tbody>
            {MODEL_ROWS.map(([key, label]) => (
              <tr key={key} className={key === 'e2' ? 'is-on' : undefined}>
                <th scope="row">{label}</th>
                {summaries.map(({ h, s }) => <td key={h} className="num">{pp(s.backtest.mae[key])}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="kv small" style={{ marginTop: 10 }}>
        {summaries.map(({ h, s }) => {
          const events = s.backtest.events
          const alertUp = s.alert_record.up
          const alertDown = s.alert_record.down
          return (
            <div key={h} style={{ display: 'contents' }}>
              <dt>{h}개월</dt>
              <dd>
                결정월 {span(s.backtest.from, s.backtest.to)} · 17개 시도 {s.backtest.n.toLocaleString('ko-KR')}칸 · 직전 값 유지보다 오차 {percent(s.backtest.skill)} 작음
                {s.backtest.skill_vs_ar != null && ` · AR보다 ${percent(s.backtest.skill_vs_ar)} 작음`}
                <br />
                급등({signed(up, 0)} 이상)은 전체의 {percent(events.up?.base_rate)}, 확률의 PR-AUC {events.up?.pr_auc_e1?.toFixed(2) ?? '–'}(AR {events.up?.pr_auc_ar?.toFixed(2) ?? '–'}) ·
                급락({signed(down, 0)} 이하)은 {percent(events.down?.base_rate)}, PR-AUC {events.down?.pr_auc_e1?.toFixed(2) ?? '–'}(AR {events.down?.pr_auc_ar?.toFixed(2) ?? '–'})
                {alertUp && <><br />공개 지역의 급등 경보 {alertUp.flagged}번 가운데 {alertUp.right}번이 실제로 급등(실제 급등 {alertUp.happened}번 중 {alertUp.right}번을 미리 잡음)</>}
                {alertDown && <> · 급락 경보 {alertDown.flagged}번 가운데 {alertDown.right}번 적중(실제 급락 {alertDown.happened}번)</>}
              </dd>
            </div>
          )
        })}
      </dl>
      <details className="fold" style={{ marginTop: 10 }}>
        <summary>지역별 성적</summary>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">지역</th>
                {summaries.map(({ h }) => (
                  <th key={h} scope="col" className="num" colSpan={4}>{h}개월: 연구 모형 · 직전 값 유지 · AR 오차 · 범위 적중</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.regions.map((region) => (
                <tr key={region.region}>
                  <th scope="row">{region.region}</th>
                  {summaries.map(({ h }) => {
                    const stats = horizonOf(region, h)?.backtest
                    return [
                      <td key={`${h}-m`} className="num"><b>{stats?.mae?.toFixed(2) ?? '–'}</b></td>,
                      <td key={`${h}-b`} className="num">{stats?.baseline_mae?.toFixed(2) ?? '–'}</td>,
                      <td key={`${h}-a`} className="num">{stats?.ar_mae?.toFixed(2) ?? '–'}</td>,
                      <td key={`${h}-c`} className="num">{percent(stats?.coverage80)}</td>,
                    ]
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="chart-note">단위는 %p. 연구 모형의 오차가 직전 값 유지보다 작고 비교 시점이 24개 이상인 지역만 예측을 공개합니다.</p>
      </details>
    </section>
  )
}

/** 무엇을 넣고 어떻게 계산했나: 모형 사양, 학습 기간, 최근 값으로 채운 변수, 광주·전남 나누기, 원 연구. */
function ModelInfo({ data }: { data: ResearchForecast }) {
  const train = data.summary[String(data.horizons[0])]?.train
  const split = Object.entries(data.source.gj_split ?? {})
  return (
    <section className="card" aria-labelledby="research-model-title">
      <h2 id="research-model-title">연구 모형은 이렇게 계산합니다</h2>
      <ol className="steps" style={{ marginTop: 8 }}>
        <li><div><strong>설명변수 {data.model.n_features}개</strong>인구·소득·공급·거래·금융·금리·심리·거시 지표를 서비스가 매일 모으는 지표 패널에서 그대로 가져와, 연구와 같은 방식으로 바꿉니다(예: 12개월 로그 변화).</div></li>
        <li><div><strong>최근 {data.model.window_years}년으로 다시 학습</strong>결정월마다 정답이 확정된 직전 {data.model.window_years}년 자료로 랜덤포레스트(RF) · 엑스트라트리(ET) · XGBoost 세 모형을 새로 맞춥니다. 17개 시도 자료를 한데 모아 학습합니다.</div></li>
        <li><div><strong>세 모형과 단순 추세를 섞는다</strong>{data.model.spec}.</div></li>
        <li><div><strong>범위와 경보를 붙인다</strong>{data.rules.band}. {data.rules.alert}.</div></li>
        <li><div><strong>지난 성적이 나은 지역만 공개한다</strong>{data.rules.publish}.</div></li>
      </ol>
      <dl className="kv small" style={{ marginTop: 10 }}>
        <dt>결정월</dt><dd>{month(data.decision_month)} (마지막 지수 {month(data.base_period)})</dd>
        {train && <><dt>최신 예측의 학습 자료</dt><dd>결정월 {span(train.from, train.to)} · {train.rows.toLocaleString('ko-KR')}행 (17개 시도 × 월)</dd></>}
        <dt>최근 값으로 채운 변수</dt>
        <dd>{data.carried_features.length ? data.carried_features.map((item) => `${featureParts(item.feature).id} ${featureParts(item.feature).name}(${item.months}개월 전 값)`).join(' · ') : '없음'} — 결정월에 아직 발표되지 않아 최근 값을 그대로 썼습니다(최대 3개월).</dd>
        {data.missing_features && data.missing_features.length > 0 && (
          <><dt>일부 지역이 빈 변수</dt><dd>{data.missing_features.map((feature) => featureParts(feature).id).join(' · ')} — 비어 있는 지역은 학습 기간의 중앙값으로 채웠습니다.</dd></>
        )}
        {split.length > 0 && (
          <><dt>광주·전남 나누기</dt><dd>{split.map(([variable, info]) => `${variable}(광주 비중 ${percent(info.share_gwangju)}, ${info.months.length}개월)`).join(' · ')} — 2026년 7월 통합 뒤 하나로 발표된 값을 통합 전 1년의 비중으로 나눴습니다.</dd></>
        )}
        <dt>원 연구</dt><dd>{data.model.research} · 모형 판 {data.model_version}</dd>
        <dt>정책 변수</dt><dd>{data.model.policy_features ? '넣었습니다.' : '정책기조 변수는 아직 넣지 않았습니다.'}</dd>
      </dl>
      <details className="fold" style={{ marginTop: 10 }}>
        <summary>설명변수 {data.model.features.length}개 목록</summary>
        <div className="table-scroll">
          <table className="table">
            <thead><tr><th scope="col">번호</th><th scope="col">변수</th><th scope="col">변환</th></tr></thead>
            <tbody>
              {data.model.features.map((feature) => {
                const parts = featureParts(feature)
                return <tr key={feature}><th scope="row">{parts.id}</th><td>{parts.name}</td><td>{parts.transform}</td></tr>
              })}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  )
}

function Body({ data, region, select, h, setH }: { data: ResearchForecast; region: string; select: (region: string) => void; h: ResearchH; setH: (h: ResearchH) => void }) {
  const summary = data.summary[String(h)]
  const values = Object.fromEntries(data.regions.map((item) => {
    const entry = horizonOf(item, h)
    return [item.region, entry?.published ? (entry.change_pct ?? null) : null]
  }))
  const scale = divergingScale(Object.values(values))
  const format = (value: number, name: string) => {
    const found = data.regions.find((entry) => entry.region === name)
    const alert = found ? horizonOf(found, h)?.alert : null
    return `${signed(value)}${alertMark(alert)}`
  }
  const item = data.regions.find((entry) => entry.region === region) ?? data.regions[0]
  const published = data.regions.filter((entry) => horizonOf(entry, h)?.published)
  const middle = published.filter((entry) => horizonOf(entry, h)?.alert === 'mid')
  const up = data.model.event_threshold_pct.up ?? 1
  const down = data.model.event_threshold_pct.down ?? -1
  return (
    <>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <div className="seg" role="group" aria-label="예측 기간">
          {RESEARCH_HORIZONS.map((value) => <button key={value} type="button" aria-pressed={value === h} onClick={() => setH(value)}>{value}개월 뒤</button>)}
        </div>
        <p className="note" style={{ margin: 0 }}>결정월 {month(data.decision_month)} · 마지막 지수 {month(data.base_period)} → {month(summary?.target_period)}</p>
      </div>

      {summary && (
        <div className="alert-tiles">
          <div className="alert-tile up"><p>▲ 급등 경보 · {h}개월 {signed(up, 0)} 이상 확률 50% 이상</p><strong>{summary.up.length}곳</strong><p>{summary.up.join(' · ') || '해당 지역 없음'}</p></div>
          <div className="alert-tile"><p>보통 · 그 사이</p><strong>{middle.length}곳</strong><p>{middle.length ? `${middle.slice(0, 4).map((entry) => entry.region).join(' · ')}${middle.length > 4 ? ` 외 ${middle.length - 4}곳` : ''}` : '해당 지역 없음'}</p></div>
          <div className="alert-tile down"><p>▼ 급락 경보 · {h}개월 {signed(down, 0)} 이하 확률 50% 이상</p><strong>{summary.down.length}곳</strong><p>{summary.down.join(' · ') || '해당 지역 없음'}</p></div>
        </div>
      )}

      <div className="grid-2">
        <section className="card" aria-labelledby="research-map-title">
          <h2 id="research-map-title">지역별 {h}개월 예측 변화</h2>
          <p className="card-sub">{month(data.base_period)} → {month(summary?.target_period)} · 지도나 순위에서 지역을 누르면 오른쪽이 바뀝니다 · ▲▼는 경보</p>
          <div style={{ marginTop: 10 }}>
            <SidoMap values={values} colorOf={scale.colorOf} format={format} caption={`연구 모형 ${h}개월 예측 변화`} selected={item.region} onSelect={select} legend={scale.legend}
                     label={`17개 시도 아파트 월세 ${h}개월 예측 변화 지도(연구 모형). 값은 아래 표에 있습니다.`} />
            <RankList values={values} colorOf={scale.colorOf} format={format} selected={item.region} onSelect={select} label={`연구 모형 ${h}개월 예측 변화 순위`} />
          </div>
          {summary && summary.withheld.length > 0 && <p className="chart-note">{h}개월 예측을 공개하지 않는 지역: {summary.withheld.join(', ')} (지도에서 빈 칸)</p>}
        </section>
        <Detail data={data} item={item} h={h} />
      </div>

      <section className="card" aria-labelledby="research-all-title">
        <h2 id="research-all-title">17개 시도 한눈에 · 3개월과 6개월</h2>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col" rowSpan={2}>지역</th><th scope="col" rowSpan={2} className="num">{periodLabel(data.base_period)}</th>
                {data.horizons.map((value) => <th key={value} scope="colgroup" colSpan={3} className="num">{value}개월 뒤 ({periodLabel(data.summary[String(value)]?.target_period ?? '')})</th>)}
              </tr>
              <tr>
                {data.horizons.map((value) => [
                  <th key={`${value}-c`} scope="col" className="num">변화</th>,
                  <th key={`${value}-r`} scope="col" className="num">80% 범위</th>,
                  <th key={`${value}-p`} scope="col" className="num" title="급등 확률 / 급락 확률">급등·급락 확률</th>,
                ])}
              </tr>
            </thead>
            <tbody>
              {data.regions.map((row) => (
                <tr key={row.region} className={row.region === item.region ? 'is-on' : undefined}>
                  <th scope="row"><button type="button" className="text-button" style={{ fontSize: 13 }} onClick={() => select(row.region)}>{row.region}</button></th>
                  <td className="num">{level(row.now)}</td>
                  {data.horizons.map((value) => {
                    const entry = horizonOf(row, value)
                    if (!entry?.published) return <td key={value} colSpan={3} className="num note">미공개</td>
                    return [
                      <td key={`${value}-c`} className="num"><b>{signed(entry.change_pct)}</b>{alertMark(entry.alert)}</td>,
                      <td key={`${value}-r`} className="num">{signed(entry.lo_pct)}~{signed(entry.hi_pct)}</td>,
                      <td key={`${value}-p`} className="num">{percent(entry.p_up)} / {percent(entry.p_down)}</td>,
                    ]
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="chart-note">변화는 {month(data.base_period)} 지수 대비 예측 변화율이고, ▲▼는 급등·급락 확률이 50% 이상인 경보입니다. 지수는 한국부동산원 {data.label}입니다.</p>
      </section>

      <TrackRecord data={data} />
      <ModelInfo data={data} />

      <section className="card prose" aria-labelledby="research-rule-title">
        <h2 id="research-rule-title">읽는 법</h2>
        <ul>
          <li><b>연구 모형의 결과입니다.</b> 확정된 전망이 아니며, AI(언어 모델)가 만든 숫자도 아닙니다.</li>
          <li><b>사고팔 시점은 추천하지 않습니다.</b> 판단에 쓸 지표와 그 지표의 지난 성적만 보여 드립니다.</li>
          {data.notes.filter((note) => !note.startsWith('연구 모형의 결과')).map((note) => <li key={note}>{note}</li>)}
        </ul>
        <p className="stamp">
          <span>지표 패널 <b>{kstText(data.source.bundle_generated)}</b></span>
          <span>계산 <b>{kstText(data.generated_at)}</b> (한국 시간)</span>
        </p>
      </section>
    </>
  )
}

export function ResearchForecastView({ region, select, h, setH }: { region: string; select: (region: string) => void; h: ResearchH; setH: (h: ResearchH) => void }) {
  const research = useApi('forecast-research', () => fetchResearchForecast())
  return (
    <>
      {research.status === 'loading' && <div className="card"><Loading label="연구 모형 결과를 불러오고 있습니다…" lines={5} /></div>}
      {research.status === 'error' && <div className="card"><ErrorBox message={research.message ?? ''} onRetry={research.reload} /></div>}
      {research.status === 'empty' && <div className="card"><Empty message="연구 모형의 첫 결과가 아직 올라오지 않았습니다. 매일 오전 10시 30분(한국 시간)에 지표가 바뀌었는지 확인해 계산합니다." /></div>}
      {research.data && (research.data.regions.length ? <Body data={research.data} region={region} select={select} h={h} setH={setH} />
        : <div className="card"><Empty message="연구 모형 결과에 지역이 없습니다." /></div>)}
    </>
  )
}
