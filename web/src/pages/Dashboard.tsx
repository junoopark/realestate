// 부동산 데이터 › 지표 대시보드: Overview(동인별 대표 지표)와 6개 동인 화면. 기존 KHMI 대시보드(frontend/js/factors.js)를 옮겼다.
// 값은 모두 /indicators/bundle?set=all (DB)에서 읽고, 동인·변수 설명은 데이터사전(data/drivers.json)에서 읽는다.
import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { DownloadButton } from '../components/Download'
import { SubNav } from '../components/Layout'
import { LineChart } from '../components/LineChart'
import { Empty, ErrorBox, Loading } from '../components/States'
import dictionary from '../data/drivers.json'
import { liveInfo, reloadBundle, useBundle } from '../lib/bundle'
import { displayUnit, fmtAxis, fmtChange, fmtValue, periodLabel, scaleValue, type ChangeMode } from '../lib/format'
import {
  FREQ_NAME, YOY_LAG, changeName, changeSeries, describe, latestOf, metricTitle, metricsFor, monthChangeSeries, provisionalIndex, recentPosition, shortLabel, sliceYears, sourceLine,
  variableProse, yoyMode, type Bundle, type Comparison, type Driver, type Metric, type Variable,
} from '../lib/series'
import { useIndicatorView } from '../lib/telemetry'

const DRIVERS = dictionary.drivers as Driver[]
const VARIABLES = dictionary.variables as Variable[]
const NUMS = ['①', '②', '③', '④', '⑤', '⑥']
const MAX_SIDO = 3 // 한 차트에 겹쳐 그리는 시도 수 (색각 구분 검증을 통과한 계열 색이 3개)
const SERIES_COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)']
// 동인별 대표 지표 (변수 ID): Overview 에 쓴다
const HEADLINES: Record<string, string> = { demand: 'V012', supply: 'V023', finance: 'V003', rental: 'V005', trigger: 'V037', macro: 'V043' }
const RANGE_YEARS: Record<string, number> = { '3': 3, '5': 5, all: Infinity }

type ValueView = 'level' | Comparison
type View = { mode: 'sido' | 'gu'; range: '3' | '5' | 'all'; view: ValueView; sidoSlots: (string | null)[]; sidoNext: number }
const DEFAULT_VIEW: View = { mode: 'sido', range: '5', view: 'level', sidoSlots: ['서울', '경기', '부산'], sidoNext: 0 }

/** 보기 설정은 브라우저에만 저장한다 (기존 화면과 같은 키). */
function useView(bundle: Bundle | null) {
  const [view, setView] = useState<View>(() => {
    try {
      return { ...DEFAULT_VIEW, ...JSON.parse(localStorage.getItem('factorView') ?? '{}') }
    } catch {
      return DEFAULT_VIEW
    }
  })
  const update = (patch: Partial<View>) => {
    const next = { ...view, ...patch }
    setView(next)
    try {
      localStorage.setItem('factorView', JSON.stringify(next))
    } catch {
      // 저장이 막혀 있으면 이번 화면에서만 적용한다.
    }
  }
  // 예전에 저장한 시도가 지금 자료에 없으면 기본값으로 돌린다.
  let slots = view.sidoSlots.slice(0, MAX_SIDO).map((name) => (name && (!bundle || bundle.regions.sido.includes(name)) ? name : null))
  while (slots.length < MAX_SIDO) slots.push(null)
  if (!slots.some(Boolean)) slots = DEFAULT_VIEW.sidoSlots
  return [{ ...view, sidoSlots: slots }, update] as const
}

/** 차트에 그릴 지역과 색 번호: 시도 계열이면 고른 시도(칸 순서), 그 밖에는 계열에 있는 지역 그대로. */
function regionsOf(metric: Metric, slots: (string | null)[]) {
  const keys = Object.keys(metric.series)
  if (metric.scope !== 'sido') return keys.map((region, slot) => ({ region, slot }))
  const picked = slots.map((region, slot) => ({ region, slot })).filter((item): item is { region: string; slot: number } => !!item.region && keys.includes(item.region))
  return picked.length ? picked : [{ region: keys[0], slot: 0 }]
}

/** 수준은 원 단위로, 변화는 지표에 맞춰 증감률·퍼센트포인트·원 단위 차이로 표기한다. */
function formatter(metric: Metric, mode: ChangeMode, change: boolean) {
  return (value: number, axis?: boolean) => {
    if (axis) {
      if (!change) return fmtAxis(scaleValue(value, metric.unit))
      const suffix = mode === 'pct' ? '%' : mode === 'diff-pp' ? '%p' : ''
      return `${value > 0 ? '+' : ''}${fmtAxis(mode === 'diff' ? scaleValue(value, metric.unit) : value)}${suffix}`
    }
    return change ? fmtChange(value, mode, metric.unit).replace('±', '') : fmtValue(value, metric.unit)
  }
}

function subtitleOf(metric: Metric, view: ValueView, mode: ChangeMode) {
  if (view !== 'level') {
    return `${changeName(metric, view)} ${mode === 'pct' ? '증감률(%)' : mode === 'diff-pp' ? '차이(%p)' : '증감'} · ${FREQ_NAME[metric.freq]}`
  }
  return `${displayUnit(metric.unit) || '지수'} · ${FREQ_NAME[metric.freq]}`
}

type FigureProps = { metric: Metric; regions: { region: string; slot: number }[]; view: ValueView; range: View['range']; title?: string; source: string; height?: number; page: 'dashboard' | 'index' }

/** 계열 하나의 차트: 제목 줄(단위·주기, 내려받기) + 꺾은선 + 자료 줄. */
export function MetricFigure({ metric, regions, view, range, title, source, height, page }: FigureProps) {
  const box = useRef<HTMLDivElement>(null)
  useIndicatorView(box, [`${metric.var}:${metric.scope}`], page)
  if (view === 'mom' && metric.freq !== 'M') {
    return <div ref={box}><p className="chart-note">{FREQ_NAME[metric.freq]} 단위로 발표하는 지표입니다. 전월 대비는 월별 지표에서 볼 수 있습니다.</p></div>
  }
  const mode = yoyMode(metric)
  const shown = regions.map(({ region }) => {
    const values = metric.series[region] ?? []
    if (view === 'mom') return monthChangeSeries(metric, values, mode)
    if (view === 'yoy') return changeSeries(values, YOY_LAG[metric.freq], mode)
    return values
  })
  const { periods, rows } = sliceYears(metric.periods, shown, RANGE_YEARS[range])
  const heading = title ?? metricTitle(metric)
  const subtitle = subtitleOf(metric, view, mode)
  const series = regions.map(({ region, slot }, index) => ({ key: region, name: region, color: SERIES_COLORS[slot % SERIES_COLORS.length], values: rows[index] }))
  return (
    <div ref={box}>
      <div className="chart-tools">
        <p className="chart-title">{heading}<span>{subtitle}</span></p>
        <DownloadButton payload={{
          varId: metric.var, scope: metric.scope, title: heading, subtitle, source, view, viewLabel: view === 'level' ? '수준' : changeName(metric, view), range,
          sourceTable: metric.source ?? '', method: metric.method ?? '', release: metric.release ?? '', periods, provisionalAt: provisionalIndex(metric, periods),
          series: series.map((item) => ({ name: item.name, values: item.values })),
        }} />
      </div>
      <LineChart periods={periods} series={series} format={formatter(metric, mode, view !== 'level')} zeroLine={view !== 'level'} provisionalAt={provisionalIndex(metric, periods)}
                 height={height ?? 240} label={`${metric.label} ${regions.map((item) => item.region).join('·')} ${view === 'level' ? '추이' : changeName(metric, view)}`} />
      <p className="chart-note">{source}</p>
    </div>
  )
}

function FilterBar({ bundle, view, update, keys }: { bundle: Bundle; view: View; update: (patch: Partial<View>) => void; keys: ('mode' | 'range' | 'view')[] }) {
  const groups = [
    { key: 'mode' as const, label: '지역', options: [['sido', '시도'], ['gu', `서울 구 (${bundle.regions.gu.join('·')})`]] },
    { key: 'range' as const, label: '기간', options: [['3', '3년'], ['5', '5년'], ['all', '전체']] },
    { key: 'view' as const, label: '값', options: [['level', '수준'], ['mom', '전월 대비'], ['yoy', '전년동기 대비']] },
  ].filter((group) => keys.includes(group.key))
  const pick = (region: string) => {
    const slots = [...view.sidoSlots]
    const at = slots.indexOf(region)
    if (at >= 0) {
      if (slots.filter(Boolean).length === 1) return // 하나는 남긴다
      slots[at] = null
      update({ sidoSlots: slots, sidoNext: at })
    } else {
      const empty = slots.indexOf(null)
      const target = empty >= 0 ? empty : view.sidoNext
      slots[target] = region
      update({ sidoSlots: slots, sidoNext: (target + 1) % MAX_SIDO })
    }
  }
  return (
    <div className="filters dash-filters" role="toolbar" aria-label="보기 설정">
      {groups.map((group) => (
        <div key={group.key} role="group" aria-label={group.label}>
          <span className="group-label">{group.label}</span>
          <div className="seg">
            {group.options.map(([value, text]) => (
              <button key={value} type="button" aria-pressed={view[group.key] === value} onClick={() => update({ [group.key]: value } as Partial<View>)}>{text}</button>
            ))}
          </div>
        </div>
      ))}
      {keys.includes('mode') && view.mode === 'sido' && (
        <div role="group" aria-label="비교할 시도" className="sido-picker">
          <span className="group-label">비교할 시도 (최대 {MAX_SIDO}곳)</span>
          <div className="pill-row scroll-x">
            {bundle.regions.sido.map((region) => {
              const slot = view.sidoSlots.indexOf(region)
              return (
                <button key={region} type="button" className="pill small" aria-pressed={slot >= 0} onClick={() => pick(region)}>
                  <span className="pill-dot" style={slot >= 0 ? { background: SERIES_COLORS[slot] } : undefined} />{region}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

function MetaList({ variable, metric }: { variable: Variable; metric: Metric | null }) {
  const rows = [
    ['출처', metric?.source || variable.source],
    ['지역 범위', variable.region],
    ['발표 시점', metric?.release || variable.release],
    ['전처리', metric ? `${metric.method || '원자료 그대로'}${metric.live && metric.fetched_at ? ` · Open API 매일 갱신 (마지막 수집 ${metric.fetched_at.slice(0, 16).replace('T', ' ')} UTC)` : ''}` : null],
    ['보완 셀', metric?.filled ? `${metric.filled.toLocaleString('ko-KR')}개 (패널 전체 기준)` : null],
    ['권장 가공', variable.transform],
    ['원자료 열', metric?.column],
  ].filter((row): row is [string, string] => !!row[1])
  return <dl className="kv small">{rows.map(([key, value]) => <div key={key} style={{ display: 'contents' }}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
}

function VariableCard({ bundle, variable, view }: { bundle: Bundle; variable: Variable; view: View }) {
  const [active, setActive] = useState(0)
  const { list, substituted, alias } = metricsFor(bundle, variable.id, view.mode)
  const meta = [variable.id, variable.name.replace(/_/g, ' '), variable.sign ? `예상 부호 ${variable.sign}` : null, variable.lead ? `선행 ${variable.lead}` : null].filter(Boolean).join(' | ')
  if (!list.length) {
    return (
      <article className="card var-card" id={`card-${variable.id}`}>
        <p className="var-meta">{meta}</p>
        <h3 className="var-headline">{variable.name}</h3>
        <Empty message="이 변수의 계열이 아직 없습니다." />
        <details className="fold"><summary>해설·출처</summary><p className="note">{variableProse(variable)}</p><MetaList variable={variable} metric={null} /></details>
      </article>
    )
  }
  const metric = list[Math.min(active, list.length - 1)]
  const regions = regionsOf(metric, view.sidoSlots)
  const comparison = view.view === 'mom' ? 'mom' : 'yoy'
  const text = describe(variable, metric, regions[0].region, comparison)
  const others = regions.slice(1).flatMap(({ region }) => {
    const latest = latestOf(metric, region, comparison)
    return latest ? [`${region} ${fmtValue(latest.value, metric.unit)}${latest.change != null ? `(${fmtChange(latest.change, latest.mode, metric.unit)})` : ''}`] : []
  })
  const notes = [
    alias ? `${alias}와 같은 원표(R-ONE)라 ${alias} 계열을 보여 줍니다.` : null,
    substituted ? (view.mode === 'gu' ? '서울 구 단위 자료가 없어 시도 기준으로 보여 줍니다.' : '시도 단위 자료가 없어 서울 구 기준으로 보여 줍니다.') : null,
    metric.provisional_from ? `최근 3개월(${periodLabel(metric.provisional_from)}~)은 신고기한(계약 후 30일)·해제 시차로 아직 바뀌는 잠정값이라 점선으로 표시하고, 문장의 최신값은 확정 월 기준입니다.` : null,
  ].filter(Boolean)
  return (
    <article className="card var-card" id={`card-${variable.id}`}>
      <p className="var-meta">{meta}</p>
      <h3 className="var-headline">{text.headline}</h3>
      {list.length > 1 && (
        <div className="pill-row" role="group" aria-label="계열 고르기">
          {list.map((item, index) => (
            <button key={item.label} type="button" className="pill small" aria-pressed={index === active} title={metricTitle(item)} onClick={() => setActive(index)}>{shortLabel(item)}</button>
          ))}
        </div>
      )}
      <MetricFigure metric={metric} regions={regions} view={view.view} range={view.range} source={sourceLine(variable, metric)} page="dashboard" />
      <details className="fold">
        <summary>해설·출처</summary>
        <p>{text.body.join(' ')}{others.length ? ` 같은 시점 ${others.join(', ')}입니다.` : ''}</p>
        <p className="note">{variableProse(variable)}</p>
        {notes.map((note) => <p key={note} className="note">{note}</p>)}
        <MetaList variable={variable} metric={metric} />
      </details>
    </article>
  )
}

/** 지역별 최신값 표: 수준 보기에서는 기존처럼 전년동기 대비를 곁들인다. */
function SummaryTable({ bundle, list, view }: { bundle: Bundle; list: Variable[]; view: View }) {
  const regions = view.mode === 'gu' ? bundle.regions.gu : view.sidoSlots.filter((name): name is string => !!name)
  const comparison = view.view === 'mom' ? 'mom' : 'yoy'
  return (
    <div className="table-scroll">
      <table className="table">
        <caption className="sr-only">최신값 (괄호: {comparison === 'mom' ? '전월 대비' : '전년동기 대비'})</caption>
        <thead>
          <tr><th scope="col">변수</th><th scope="col">기준 시점</th>{regions.map((region) => <th key={region} scope="col" className="num">{region}</th>)}</tr>
        </thead>
        <tbody>
          {list.map((variable) => {
            const { list: metrics, substituted } = metricsFor(bundle, variable.id, view.mode)
            const metric = metrics[0]
            if (!metric) return <tr key={variable.id}><th scope="row">{variable.name}</th><td>–</td>{regions.map((region) => <td key={region} className="num">–</td>)}</tr>
            const keys = Object.keys(metric.series)
            const first = latestOf(metric, keys.includes(regions[0]) ? regions[0] : keys[0], comparison)
            const cell = (region: string) => {
              const latest = latestOf(metric, region, comparison)
              return latest ? `${fmtValue(latest.value, metric.unit)}${latest.change != null ? ` (${fmtChange(latest.change, latest.mode, metric.unit)})` : ''}` : '–'
            }
            return (
              <tr key={variable.id}>
                <th scope="row"><a href={`#card-${variable.id}`}>{variable.name}</a></th>
                <td className="period">{first ? periodLabel(first.period, true) : '–'}</td>
                {substituted ? <td className="num" colSpan={regions.length}>{view.mode === 'gu' ? '구 단위 자료 없음 — 차트에 시도 기준 표시' : '시도 단위 자료 없음 — 차트에 서울 구 기준 표시'}</td>
                  : keys.length === 1 ? <td className="num" colSpan={regions.length}><span className="chip chip-plain">{keys[0] === '전국' ? '전국 공통' : `${keys[0]} 기준`}</span> {cell(keys[0])}</td>
                  : regions.map((region) => <td key={region} className="num">{keys.includes(region) ? cell(region) : '–'}</td>)}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** 자료 출처 한 줄: 기관과 마지막 갱신일. (기본 패널 · Open API 계열 수 같은 수집 방법은 사이트 소개의 '데이터 · 방법'에 둔다.) */
function sourceNote(bundle: Bundle) {
  const live = liveInfo(bundle)
  return `자료: 한국부동산원 · 한국은행 · 통계청 · 국토교통부 등${live.lastFetched ? ` · ${live.lastFetched.slice(0, 10)} 갱신` : ''}.`
}

function Overview({ bundle, view, update }: { bundle: Bundle; view: View; update: (patch: Partial<View>) => void }) {
  return (
    <div className="wrap">
      <FilterBar bundle={bundle} view={view} update={update} keys={['range']} />
      <div className="section grid-even">
        {DRIVERS.map((driver) => {
          const metric = metricsFor(bundle, HEADLINES[driver.id], 'sido').list[0]
          const region = metric ? (metric.series['서울'] ? '서울' : Object.keys(metric.series)[0]) : null
          const variable = VARIABLES.find((item) => item.id === HEADLINES[driver.id])
          const text = metric && region ? describe(variable, metric, region) : null
          return (
            <article key={driver.id} className="card">
              <p className="var-meta">{NUMS[driver.no - 1]} {driver.name} · {driver.scope}{text?.latest ? ` | ${periodLabel(text.latest.period, true)}` : ''}</p>
              <h2 className="var-headline"><Link to={`/dashboard/${driver.id}`}>{text?.headline ?? driver.name}</Link></h2>
              {metric && region
                ? <MetricFigure metric={metric} regions={[{ region, slot: 0 }]} view="level" range={view.range} title={shortLabel(metric)} source={sourceLine(variable, metric)} height={220} page="dashboard" />
                : <Empty message="대표 지표의 자료가 없습니다." />}
              {text && <p className="var-body">{text.body.join(' ')}</p>}
              <p className="note">{driver.question}</p>
              <p><Link to={`/dashboard/${driver.id}`} className="more">{NUMS[driver.no - 1]} {driver.short} 전체 지표 →</Link></p>
            </article>
          )
        })}
      </div>
      <p className="note section">{sourceNote(bundle)}</p>
    </div>
  )
}

function DriverView({ bundle, driver, view, update }: { bundle: Bundle; driver: Driver; view: View; update: (patch: Partial<View>) => void }) {
  const list = VARIABLES.filter((variable) => variable.driver === driver.id)
  // 핵심 포인트: 최근 3년 최고·최저인 지표를 먼저, 나머지는 사전 순서대로 최대 5개
  const points = list.flatMap((variable) => {
    const metric = metricsFor(bundle, variable.id, view.mode).list[0]
    if (!metric) return []
    const region = regionsOf(metric, view.sidoSlots)[0].region
    const text = describe(variable, metric, region, view.view === 'mom' ? 'mom' : 'yoy')
    if (!text.latest) return []
    const position = recentPosition(metric, region)
    return [{ id: variable.id, text: text.headline, rank: position === '최근 3년 최고' || position === '최근 3년 최저' ? 0 : 1 }]
  }).sort((a, b) => a.rank - b.rank).slice(0, 5)
  return (
    <div className="wrap">
      <div className="section stack">
        <div className="grid-even">
          <details className="card fold-card">
            <summary>동인 개요·핵심 포인트 (변수 {list.length}개)</summary>
            <p className="prose">{driver.description}. 구분은 ‘{driver.scope}’이고, 주요 하위영역은 {driver.subareas.join(', ')}입니다. 분류 원칙: {driver.principle}. 선행연구: {driver.lit}.</p>
            <h3>핵심 포인트</h3>
            <ul className="prose">{points.map((point) => <li key={point.id}><a href={`#card-${point.id}`}>{point.text}</a></li>)}</ul>
            <p className="note">최근 3년 최고·최저인 지표를 먼저 보여 줍니다 (첫 번째로 고른 지역 기준).</p>
          </details>
          <details className="card fold-card">
            <summary>지역별 최신값 표</summary>
            <SummaryTable bundle={bundle} list={list} view={view} />
          </details>
        </div>
        <FilterBar bundle={bundle} view={view} update={update} keys={['mode', 'range', 'view']} />
        <div className="grid-even">
          {list.map((variable) => <VariableCard key={`${variable.id}:${view.mode}`} bundle={bundle} variable={variable} view={view} />)}
        </div>
        <p className="note">{sourceNote(bundle)} 일부 과거 값은 빈 값을 보완한 것입니다.</p>
      </div>
    </div>
  )
}

export function Dashboard() {
  const { driver: driverId } = useParams()
  const state = useBundle()
  const [view, update] = useView(state.bundle)
  const driver = DRIVERS.find((item) => item.id === driverId)

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>{driver ? `${NUMS[driver.no - 1]} ${driver.name}` : '부동산 데이터'}</h1>
            <p>{driver ? `${driver.question} · ${driver.scope}` : '임대시장에 영향을 주는 지표를 6개 동인으로 나누어, 동인마다 대표 지표 하나를 서울 기준으로 보여 줍니다. 전체 지표는 동인을 골라 봅니다.'}</p>
          </div>
        </div>
      </div>
      <SubNav of="data" />
      {(state.status === 'cached' || state.status === 'stale') && (
        <div className="wrap section">
          {state.status === 'stale'
            ? <p className="banner error" role="status">서버에 연결하지 못해 {state.savedAt?.slice(0, 10)}에 받아 둔 자료를 보여 드립니다. <button type="button" className="button small" onClick={reloadBundle}>다시 시도</button></p>
            : <p className="banner" role="status">받아 둔 자료를 먼저 보여 드리고 있습니다. 새 자료를 확인하는 중입니다…</p>}
        </div>
      )}
      {state.status === 'loading' && <div className="wrap section"><div className="card"><Loading label="지표 51개 변수를 불러오고 있습니다. 서버가 쉬고 있었다면 30초쯤 걸릴 수 있습니다…" lines={5} /></div></div>}
      {state.status === 'error' && <div className="wrap section"><div className="card"><ErrorBox message={state.message ?? ''} onRetry={reloadBundle} /></div></div>}
      {driverId && !driver && <div className="wrap section"><div className="card"><Empty message="없는 동인입니다. 위 메뉴에서 동인을 골라 주세요." /></div></div>}
      {state.bundle && (!driverId ? <Overview bundle={state.bundle} view={view} update={update} /> : driver ? <DriverView bundle={state.bundle} driver={driver} view={view} update={update} /> : null)}
    </>
  )
}
