// 홈. 기존 KHMI 홈(frontend/index.html: 질문창 · Overview · KHMI Dashboard · 시도별 가격 상승률)의 구성을 그대로 옮겼다.
// 그 화면에서 mock 이던 두 곳은 실제 API 에 연결했다:
//  - Overview(시장 동향 및 전망): 숫자는 /ai/region/facts(코드 계산)와 /ai/forecast/research(연구 모형 3·6개월), 동향 문장만 /ai/region/brief(AI 가 쓰고 검증 후 제공).
//    동향 문장 끝의 정책 문장은 정책 원장에 적힌 최근 대책을 옮긴 것이다 (대책이 가격에 미친 영향은 쓰지 않는다).
//  - KHMI에게 물어보세요: 질문을 /ask 화면으로 넘긴다
// 차트의 값은 지표 API(/indicators/bundle) 한 번으로 받는다. 구역마다 따로 불러오므로 하나가 실패해도 나머지는 보인다.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { DownloadButton } from '../components/Download'
import { DriverHistory, DriverOutlook } from '../components/DriverChart'
import { LineChart } from '../components/LineChart'
import { RankList, SidoMap } from '../components/SidoMap'
import { Empty, ErrorBox, Loading } from '../components/States'
import {
  SIDO, WINDOWS, fetchBundleVars, fetchLedger, fetchPolicies, fetchRegionBrief, fetchRegionFacts, fetchResearchDrivers, fetchResearchForecast,
  type RegionBrief, type ResearchDrivers, type RegionFacts, type RegionPolicy, type ResearchForecast, type ResearchHorizon, type ResearchRegion, type WindowMonths,
} from '../lib/api'
import { BASE_NAME, pp } from '../lib/drivers'
import { dateDots, fmtAxis, fmtChange, fmtNumber, fmtValue, kstText, monthAfter, periodLabel, signed } from '../lib/format'
import { PRICE_INDICES } from '../lib/priceIndices'
import { ALERT_LABEL, RESEARCH_HORIZONS, alertMark, forecastTail, horizonOf, regionOf, trendWord } from '../lib/research'
import { divergingScale } from '../lib/scale'
import { changeName, changeSeries, dataBase, describe, latestOf, metricsFor, recentPosition, sliceYears, type Bundle, type Metric } from '../lib/series'
import { useIndicatorView } from '../lib/telemetry'
import { useApi, type Loaded } from '../lib/useApi'

const RENT = 'V001' // 아파트 월세통합가격지수 (동향 · 예측의 기준 지표)
// 주요 금리 동향에 그리는 금리 세 가지. 지표는 고정이고, 값은 매일 수집으로 바뀐다.
const RATES = [['V043', '기준금리'], ['V045', '국고채 3년'], ['V056', '주택담보대출(신규)']] as const
// '.N' 은 전국 가격지수의 수집 단위다(변수 ID 는 같고 scope 가 nation). Overview 의 지역 '전국'이 쓴다
const HOME_VARS = [RENT, 'V002', 'V026', ...RATES.map(([id]) => id), ...PRICE_INDICES.map((entry) => `${entry.var}.N`)]
const NATION = '전국'
const OVERVIEW_REGIONS = [NATION, ...SIDO]
const CHART_YEARS = 5 // 홈의 차트가 보여 주는 기간
const COLORS = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)']
// Overview 의 거래 유형과 같은 순서(월세 → 전세 → 매매). 향후 6개월 전망은 월세만 있다
const MAP_METRICS = [[RENT, '월세가격'], ['V026', '전세가격'], ['V002', '매매가격']] as const
const ASKS = ['서울 월세는 요즘 어때?', '10·15 대책은 앞선 대책과 어떻게 이어져?', '전월세전환율이 뭐야?', '세종 전세는 요즘 어때?']

/** 전년동월 대비를 그리려면 보여 줄 기간(5년)보다 1년 앞의 값이 필요하고, 지표는 한두 달 늦게 공표된다: 7년 전부터 받는다. */
const startPeriod = () => {
  const now = new Date()
  return `${now.getFullYear() - CHART_YEARS - 2}-${String(now.getMonth() + 1).padStart(2, '0')}`
}
/** 받침이 있으면 '은', 없으면 '는'. */
const topic = (word: string) => `${word}${(word.charCodeAt(word.length - 1) - 0xac00) % 28 ? '은' : '는'}`
/** 서버가 준 변화율 글자와 같은 모양('+2.0%' · '-0.4%' · '0.0%')으로 맞춘다. */
const pct = (value: number | null | undefined, digits = 1) => signed(value, digits).replace('−', '-')
const share = (value: number | null | undefined) => (value == null ? '–' : `${Math.round(value * 100)}%`)
const toneOf = (value: number | null | undefined) => (value == null || value === 0 ? 'tone-flat' : value > 0 ? 'tone-up' : 'tone-down')
/** 변화율 차트의 눈금과 값 표기. */
const changeFormat = (digits: number) => (value: number, axis?: boolean) => (axis ? `${value > 0 ? '+' : ''}${fmtAxis(value)}%` : signed(value, digits))

/** 부동산 데이터 대시보드에서 고른 시도(브라우저에 저장된 값)를 홈에서도 쓴다. */
function savedRegions(): string[] {
  try {
    const slots = (JSON.parse(localStorage.getItem('factorView') ?? '{}').sidoSlots ?? []) as (string | null)[]
    const names = slots.filter((name): name is string => !!name && (SIDO as readonly string[]).includes(name))
    if (names.length) return names.slice(0, COLORS.length)
  } catch {
    // 저장된 값이 없거나 읽을 수 없으면 기본값을 쓴다.
  }
  return ['서울', '경기', '부산']
}

// ── KHMI에게 물어보세요 ──────────────────────────────────────────────────

function AskBar() {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()
  const ready = text.trim().length >= 2

  useEffect(() => {
    // '/' 를 누르면 질문창으로 간다. 다른 입력란에서 글을 쓰는 중이면 그대로 둔다.
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return
      if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return
      event.preventDefault()
      input.current?.focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (ready) navigate(`/ask?q=${encodeURIComponent(text.trim())}`)
  }
  return (
    <div className="ask-bar">
      <div className="ask-wrap">
        <form className="ask-form" role="search" autoComplete="off" onSubmit={submit}>
          <span className="ask-spark" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l1.9 5.6L19.5 9.5l-5.6 1.9L12 17l-1.9-5.6L4.5 9.5l5.6-1.9z" /><path d="M19 15l.9 2.6 2.6.9-2.6.9L19 22l-.9-2.6-2.6-.9 2.6-.9z" opacity=".7" /></svg>
          </span>
          <label className="sr-only" htmlFor="ask-input">KHMI에게 질문하기</label>
          <input ref={input} id="ask-input" className="ask-input" type="search" maxLength={300} enterKeyHint="send" placeholder="KHMI에게 물어보세요"
                 value={text} onChange={(event) => setText(event.target.value)} />
          {!text && <span className="ask-kbd" aria-hidden="true">/</span>}
          <button className="ask-send" type="submit" aria-label="질문 보내기" disabled={!ready}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
          </button>
        </form>
        {/* 질문창에 들어오면 보이는 예시 (CSS :focus-within) */}
        <div className="ask-panel">
          <p className="ask-hint">이런 것을 물어볼 수 있습니다</p>
          <div className="ask-chips">
            {ASKS.map((question) => <Link key={question} to={`/ask?q=${encodeURIComponent(question)}`}>{question}</Link>)}
          </div>
          <p className="ask-foot">공식 발표와 지표를 근거로 답하고, 근거 번호로 원문을 확인할 수 있습니다. 사고팔 시점은 추천하지 않습니다.</p>
        </div>
      </div>
    </div>
  )
}

// ── 하려는 일로 바로 가기 (README '하려는 일별 화면' 표의 첫 화면) ──────────
// 사용자를 유형으로 나누지 않고, 시나리오(정책 담당자·기관 투자자·월세 투자자·이사를 앞둔 개인)의 출발점만 보여 준다.

const GOALS: { to: string; title: string; text: string }[] = [
  { to: '/signals', title: '평소와 다른 지역 찾기', text: '시장 특이점 → 정책 기조와 견주기' },
  { to: '/region/report', title: '한 지역을 한 장으로', text: '시장 · 정책 · 주의할 점 보고서' },
  { to: '/forecast', title: '월세 3·6개월 전망', text: '예측 범위와 과거 적중 성적' },
  { to: '/region', title: '옮겨 갈 동네 살피기', text: '매매·전세·월세 흐름 → 계약 절차' },
]

function GoalLinks() {
  return (
    <nav className="goal-links" aria-label="하려는 일로 바로 가기">
      {GOALS.map((goal) => (
        <Link key={goal.to} to={goal.to} className="goal-link">
          <strong>{goal.title}</strong>
          <span>{goal.text}</span>
        </Link>
      ))}
    </nav>
  )
}

// ── Overview: 시장 동향 및 전망 ──────────────────────────────────────────

type ChartView = 'yoy' | 'mom' | 'level' | 'prob'
type PriceIndex = (typeof PRICE_INDICES)[number]
const VIEWS: [ChartView, string][] = [['mom', '전월 대비(MoM)'], ['yoy', '전년동월 대비(YoY)'], ['level', '지수'], ['prob', '급등락 확률']]
const VIEW_NAME: Record<Exclude<ChartView, 'prob'>, [string, string]> = {
  yoy: ['전년동월 대비 증감률(%)', '전년동월 대비 증감률'], mom: ['전월 대비 증감률(%)', '전월 대비 증감률'], level: ['지수', '지수'],
}

/**
 * 거래 유형별 최근 5년 흐름. 월세는 연구 모형의 3·6개월 예측과 급등·급락 확률도 제공한다.
 */
function OutlookChart({ metric, price, region, item, research, view, setView, compare }: {
  metric: Metric; price: PriceIndex; region: string; item: ResearchRegion | null; research: ResearchForecast | null; view: ChartView; setView: (view: ChartView) => void
  compare: CompareLine[]
}) {
  const box = useRef<HTMLDivElement>(null)
  useIndicatorView(box, [`${price.var}:${region === NATION ? 'nation' : 'sido'}`], 'index')
  const tabs = (
    <div className="text-tabs" role="group" aria-label="차트 값">
      {VIEWS.filter(([value]) => value !== 'prob' || (price.key === 'rent' && region !== NATION)).map(([value, label]) =>
        <button key={value} type="button" aria-pressed={view === value} onClick={() => setView(value)}>{label}</button>)}
    </div>
  )
  if (view === 'prob') {
    return (
      <div ref={box}>
        <div className="chart-tools">
          <p className="chart-title">아파트 월세통합가격지수 · {region}<span>급등·급락 확률 · 향후 3·6개월</span></p>
          {tabs}
        </div>
        <ProbabilityBars item={item} research={research} />
      </div>
    )
  }
  return <div ref={box}><SeriesChart metric={metric} price={price} region={region} item={item} research={research} view={view} tabs={tabs} compare={compare} /></div>
}

/**
 * Overview 차트에 늘 같이 그리는 비교 지역. 고른 지역이 그중 하나면 나머지만.
 * 색: 전국은 글자색(무채색, 다크에서는 밝게), 서울은 고른 지수의 색(월세 보라 · 전세 초록 · 매매 주황)과 잘 갈리는 색 — 매매만 파랑, 나머지는 주황
 */
const compareRegions = (price: PriceIndex): [string, string][] =>
  [[NATION, 'var(--ink)'], ['서울', price.key === 'sale' ? 'var(--series-1)' : 'var(--series-2)']]
type CompareLine = { region: string; color: string; metric: Metric }

function SeriesChart({ metric, price, region, item, research, view, tabs, compare }: {
  metric: Metric; price: PriceIndex; region: string; item: ResearchRegion | null; research: ResearchForecast | null; view: Exclude<ChartView, 'prob'>; tabs: ReactNode
  compare: CompareLine[]
}) {
  const values = metric.series[region] ?? []
  const base = values.findLastIndex((value) => value != null)
  if (base < 0) return <><div className="chart-tools">{tabs}</div><p className="chart-empty">이 지역의 {price.title} 자료가 없습니다.</p></>
  const lastPeriod = metric.periods[base]
  const canForecast = price.key === 'rent' && research?.base_period === lastPeriod
  const tail = forecastTail(canForecast ? item : null, lastPeriod)
  const withForecast = tail.shown.length > 0
  const byMonth = new Map(metric.periods.map((period, index) => [period, values[index]]))
  // 전년동월 대비: 같은 지수의 12개월 전 값으로 나눈다. 예측도 같은 식이다 (예측 지수 ÷ 1년 전 실제 지수 − 1). 전월 대비는 1개월 전 값으로 나눈다.
  const lag = view === 'yoy' ? 12 : 1
  const convert = (value: number | null, period: string) => {
    if (view === 'level' || value == null) return value
    const before = byMonth.get(monthAfter(period, -lag))
    return before ? (value / before - 1) * 100 : null
  }
  const pastPeriods = Array.from({ length: CHART_YEARS * 12 }, (_, i) => monthAfter(lastPeriod, i - CHART_YEARS * 12 + 1))
    .filter((period) => period >= metric.periods[0])
  const past = pastPeriods.map((period) => convert(byMonth.get(period) ?? null, period))
  // 비교 지역(전국·서울)의 실제값: 같은 기간·같은 변환. 예측 구간은 비운다
  const compareLines = compare.map((line) => {
    const own = line.metric.series[line.region] ?? []
    const months = new Map(line.metric.periods.map((period, index) => [period, own[index]]))
    const values = pastPeriods.map((period) => {
      const value = months.get(period) ?? null
      if (view === 'level' || value == null) return value
      const before = months.get(monthAfter(period, -lag))
      return before ? (value / before - 1) * 100 : null
    })
    return { key: `compare-${line.region}`, name: line.region, color: line.color, compare: true, values: [...values, ...Array.from({ length: 6 }, () => null)] }
  }).filter((line) => line.values.some((value) => value != null))
  const blank = Array.from({ length: past.length - 1 }, () => null)
  // 예측선과 범위는 마지막 실제값에서 이어 그린다. 연구 모형은 향후 3·6개월만 계산하므로 그 사이 달은 비어 있다.
  const ahead = (list: (number | null)[]) => [...blank, past[past.length - 1], ...list.map((value, offset) => convert(value, tail.periods[offset]))]
  const predicted = ahead(tail.point)
  const lo = ahead(tail.lo)
  const hi = ahead(tail.hi)
  const periods = [...pastPeriods, ...tail.periods]
  // 전월 대비의 예측 막대: 연구 모형은 향후 3·6개월 값만 내므로 달마다의 예측은 없다.
  // 대신 구간 월평균을 그린다: 지금→향후 3개월 예측을 3개월에 고르게 나눈 값(1~3개월), 향후 3개월→6개월 예측 사이의 월평균(4~6개월).
  const segments: { from: number; to: number; rate: number }[] = []
  if (view === 'mom' && withForecast) {
    let prevH = 0
    let prevValue = values[base] as number
    for (const entry of [...tail.shown].sort((a, b) => a.h - b.h)) {
      segments.push({ from: prevH + 1, to: entry.h, rate: ((entry.point / prevValue) ** (1 / (entry.h - prevH)) - 1) * 100 })
      prevH = entry.h
      prevValue = entry.point
    }
  }
  const monthly = tail.periods.map((_, offset) => segments.find((segment) => offset + 1 >= segment.from && offset + 1 <= segment.to)?.rate ?? null)
  const format = view === 'level' ? (value: number, axis?: boolean) => (axis ? fmtAxis(value) : value.toFixed(1)) : changeFormat(view === 'mom' ? 2 : 1)
  const text = (value: number | null) => (value == null ? '–' : format(value))
  const months = tail.shown.map((entry) => entry.h).join('·')
  const span = past.length >= CHART_YEARS * 12 ? `최근 ${CHART_YEARS}년` : `최근 ${past.length}개월`
  const forecastLabel = `향후 ${months}개월 예측${view === 'mom' ? ' 구간의 월평균' : ''}`
  const subtitle = `${VIEW_NAME[view][0]} · 월 · ${span}${withForecast ? ` + ${forecastLabel}` : ''}`
  return (
    <>
      <div className="chart-tools">
        <p className="chart-title">{price.title} · {region}<span>{subtitle}</span></p>
        {tabs}
      </div>
      <LineChart key={view} periods={periods} height={270} zeroLine={view !== 'level'} format={format} bars={view === 'mom'}
                 label={`${region} ${price.title} · ${VIEW_NAME[view][1]}${withForecast ? ` · ${forecastLabel}` : ''}`}
                 series={[
                   { key: 'actual', name: compareLines.length ? region : '실제값', color: price.color, values: [...past, ...tail.periods.map(() => null)] },
                   ...(withForecast && view === 'mom' ? [{ key: 'monthly', name: '예측 구간의 월평균', color: price.color, values: [...past.map(() => null), ...monthly], muted: true }] : []),
                   ...(withForecast && view !== 'mom' ? [{ key: 'predicted', name: '예측', color: price.color, values: predicted, dashedFrom: 0, sparse: true }] : []),
                   ...compareLines.map((line) => ({ ...line, values: line.values.slice(0, periods.length) })),
                 ]}
                 range={withForecast && view !== 'mom' ? { name: '80% 범위', lo, hi } : undefined} nowAt={withForecast ? past.length - 1 : undefined} />
      {view === 'mom' ? (
        <p className="chart-note">
          {periodLabel(metric.periods[base], true)} {text(past[past.length - 1])}
          {segments.map((segment) => ` → 향후 ${segment.from}~${segment.to}개월 월평균 ${text(segment.rate)}`).join('')}
        </p>
      ) : <p className="chart-note">
        {periodLabel(metric.periods[base], true)} {text(past[past.length - 1])}
        {tail.shown.map((entry) => {
          const index = past.length - 1 + entry.h
          return ` → ${periodLabel(entry.target_period, true)} 예측 ${text(predicted[index])} (80% 범위 ${text(lo[index])}~${text(hi[index])})`
        }).join('')}
      </p>}
      {view === 'mom' && segments.length > 0 && <p className="chart-note">흐린 막대는 각 예측 구간의 시작 지수와 마지막 지수로 계산한 월평균 변화율입니다. 같은 구간의 달에는 같은 값을 표시합니다.</p>}
      <p className="chart-note">자료: 한국부동산원 R-ONE{withForecast ? ' · 예측: KHMI' : ''}</p>
    </>
  )
}

/** 향후 3·6개월 급등·급락 확률 막대. 확률은 연구 모형 결과 그대로이고, 50% 이상이면 경보다. */
function ProbabilityBars({ item, research }: { item: ResearchRegion | null; research: ResearchForecast | null }) {
  if (!research || !item) return <p className="chart-empty">예측 결과를 받지 못했습니다.</p>
  const threshold = research.model.event_threshold_pct
  const kinds = [
    ['up', `급등 (+${Math.abs(threshold.up ?? 1)}% 이상)`, 'prob-up'],
    ['down', `급락 (−${Math.abs(threshold.down ?? -1)}% 이하)`, 'prob-down'],
  ] as const
  return (
    <div className="prob">
      {RESEARCH_HORIZONS.map((h) => {
        const entry = horizonOf(item, h)
        const open = entry?.published && (entry.p_up != null || entry.p_down != null)
        return (
          <div key={h} className="prob-group">
            <p className="prob-head">
              <strong>향후 {h}개월</strong>{entry && <span>{periodLabel(entry.target_period, true)}</span>}
              {open && entry?.alert && entry.alert !== 'mid' && <span className={`chip ${ALERT_LABEL[entry.alert][1]}`}>{ALERT_LABEL[entry.alert][0]}</span>}
            </p>
            {open ? kinds.map(([kind, label, tone]) => {
              const value = (kind === 'up' ? entry?.p_up : entry?.p_down) ?? 0
              return (
                <div key={kind} className="prob-row">
                  <span className="prob-label">{label}</span>
                  <span className="prob-track" role="img" aria-label={`향후 ${h}개월 ${label} 확률 ${share(value)}`}>
                    <span className={`prob-fill ${tone}`} style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
                    <span className="prob-mark" aria-hidden="true" />
                  </span>
                  <span className="prob-value">{share(value)}</span>
                </div>
              )
            }) : <p className="note">예측 정확도가 충분하지 않아 확률을 공개하지 않습니다.</p>}
          </div>
        )
      })}
      <p className="chart-note">점선은 경보 기준(50%)입니다. 확률이 50% 이상이면 급등·급락 경보를 냅니다.</p>
      <p className="chart-note">예측: KHMI · 확정된 전망이 아닙니다.</p>
    </div>
  )
}

/**
 * 향후 6개월 전망 문장: 연구 모형이 낸 숫자를 그대로 옮긴다. 모델을 거치지 않은 전망은 쓰지 않는다.
 * 첫 문장은 향후 6개월 예측값·변화율·80% 범위이고, 급등·급락 확률은 향후 3개월과 향후 6개월을 모두 적는다 (경보가 없어도).
 */
function outlookSentences(item: ResearchRegion, research: ResearchForecast, region: string): string[] {
  const h6 = horizonOf(item, 6)
  const sentences: string[] = []
  if (h6?.published && h6.point != null && item.now != null) {
    sentences.push(
      `${region}의 ${research.label}는 향후 6개월(${periodLabel(h6.target_period, true)}) ${h6.point.toFixed(1)}로 예측됩니다. `
      + `${periodLabel(research.base_period, true)}(${item.now.toFixed(1)}) 대비 ${pct(h6.change_pct)}이고, 80% 범위는 ${h6.lo?.toFixed(1)}~${h6.hi?.toFixed(1)}입니다.`,
    )
  } else {
    sentences.push(`${topic(region)} 향후 6개월 예측의 정확도가 충분하지 않아 예측값을 공개하지 않습니다.`)
  }
  const threshold = research.model.event_threshold_pct
  const up = Math.abs(threshold.up ?? 1)
  const down = Math.abs(threshold.down ?? -1)
  for (const h of RESEARCH_HORIZONS) {
    const entry = horizonOf(item, h)
    if (!entry?.published || (entry.p_up == null && entry.p_down == null)) {
      sentences.push(`향후 ${h}개월 급등·급락 확률은 공개하지 않습니다.`)
      continue
    }
    const mark = entry.alert === 'up' ? '(급등 경보)' : entry.alert === 'down' ? '(급락 경보)' : ''
    sentences.push(`향후 ${h}개월 ${up}% 이상 오를 확률(급등)은 ${share(entry.p_up)}, ${down}% 이상 내릴 확률(급락)은 ${share(entry.p_down)}입니다${mark}.`)
  }
  return sentences
}

/** 향후 6개월 급등·급락 경보가 난 시도 (예측을 공개한 시도만). */
function alertCounts(research: ResearchForecast | null) {
  if (!research) return null
  const shown = research.regions.map((entry) => ({ region: entry.region, h6: horizonOf(entry, 6) })).filter((entry) => entry.h6?.published)
  return {
    of: shown.length,
    up: shown.filter((entry) => entry.h6?.alert === 'up').map((entry) => entry.region),
    down: shown.filter((entry) => entry.h6?.alert === 'down').map((entry) => entry.region),
  }
}

/**
 * 전국을 고른 때의 전망 문장. 전국 예측(nation)은 17개 시도 예측을 전국 지수 가중치로 합친 값이라 확률이 없다:
 * 확률 문장 대신 합친 방법과 시도별 경보 현황을 쓴다. 전국 예측이 없는 실행이면 경보 현황만.
 */
function nationOutlookSentences(research: ResearchForecast, item: ResearchRegion | null): string[] {
  const counts = alertCounts(research)
  const part = (label: string, names: string[]) => (names.length ? `${label} ${names.length}곳(${names.join('·')})` : `${label} 없음`)
  const alerts = counts ? `예측을 공개한 ${counts.of}개 시도의 향후 6개월: ${part('급등 경보', counts.up)}, ${part('급락 경보', counts.down)}.` : null
  if (!item) return ['전망은 17개 시도별 연구 모형의 예측이라 전국 예측값은 따로 내지 않습니다.', ...(alerts ? [alerts] : [])]
  const top = Object.entries(research.nation?.weights ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 2)
    .map(([name, weight]) => `${name} ${Math.round(weight * 100)}%`).join('·')
  return [
    outlookSentences(item, research, NATION)[0],
    `전국 예측은 17개 시도 예측을 전국 지수의 시도 가중치${top ? `(${top} 등)` : ''}로 합친 값이며, 급등·급락 확률은 시도별로만 냅니다.`,
    ...(alerts ? [alerts] : []),
  ]
}

/** 정책 문장 속 대책 이름을 그 대책의 화면으로 잇는다. 문장에서 이름을 찾지 못한 대책은 문장 뒤에 따로 잇는다 (줄을 늘리지 않으려고 이름 자체를 링크로 쓴다). */
function PolicyLine({ text, items }: { text: string; items: RegionPolicy[] }) {
  const hits = items
    .map((item) => ({ item, label: [item.name, item.name.replace(/\s*\(.*\)$/, ''), item.short].find((word) => word && text.includes(word)) ?? '' }))
    .filter((hit) => hit.label)
    .map((hit) => ({ ...hit, at: text.indexOf(hit.label) }))
    .sort((a, b) => a.at - b.at)
  const parts: ReactNode[] = []
  const inText = new Set<string>()
  let cursor = 0
  for (const hit of hits) {
    if (hit.at < cursor) continue   // 다른 이름과 겹치면 건너뛴다
    parts.push(text.slice(cursor, hit.at), <Link key={hit.item.id} to={`/policy?id=${hit.item.id}`}>{hit.label}</Link>)
    cursor = hit.at + hit.label.length
    inText.add(hit.item.id)
  }
  parts.push(text.slice(cursor))
  const rest = items.filter((item) => !inText.has(item.id))
  return (
    <p className="ol-policy">
      <span className="ol-tag">정책</span>{parts}
      {rest.length > 0 && <span className="ol-policy-links">{rest.map((item) => <Link key={item.id} to={`/policy?id=${item.id}`}>{item.short} »</Link>)}</span>}
    </p>
  )
}

/** 동향 평가 문장. 통계 문장과 정책 문장을 단락으로 나눈다. */
function BriefText({ brief, facts }: { brief: RegionBrief; facts: RegionFacts | null }) {
  const isPolicy = (sentence: RegionBrief['sentences'][number]) => sentence.facts.length > 0 && sentence.facts.every((id) => id.startsWith('P'))
  const join = (list: RegionBrief['sentences']) => list.map((sentence) => sentence.text).join(' ')
  const market = brief.sentences.filter((sentence) => !isPolicy(sentence))
  const policy = brief.sentences.filter(isPolicy)
  const cited = new Set(policy.flatMap((sentence) => sentence.facts))
  const linked = (facts?.policies ?? []).filter((item) => cited.has(item.fact))
  return (
    <>
      {market.length > 0 && <p>{join(market)}</p>}
      {policy.length > 0 && <PolicyLine text={join(policy)} items={linked} />}
    </>
  )
}

function Evidence({ facts }: { facts: RegionFacts }) {
  return (
    <details className="ol-evidence">
      <summary>근거 지표 {facts.rows.length}개 보기</summary>
      <div className="table-scroll">
        <table className="table">
          <caption className="sr-only">{facts.region} 근거 지표</caption>
          <thead>
            <tr><th scope="col">지표</th><th scope="col">기준 월</th><th scope="col" className="num">현재</th><th scope="col" className="num">1년 전 대비</th><th scope="col" className="num">시도 순위</th></tr>
          </thead>
          <tbody>
            {facts.rows.map((row) => (
              <tr key={row.key}>
                <th scope="row">{row.label}</th><td className="period">{periodLabel(row.period)}</td><td className="num">{row.now}</td><td className="num">{row.change}</td>
                <td className="num">{row.rank ? `${row.rank}/${row.of}` : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="table-note">{facts.notes.map((note) => <li key={note}>{note}</li>)}</ul>
    </details>
  )
}

function Outlook({ series, research }: { series: Loaded<Bundle>; research: Loaded<ResearchForecast> }) {
  const [region, setRegion] = useState<string>('서울')
  const [months, setMonths] = useState<WindowMonths>(3)
  const [price, setPrice] = useState<PriceIndex>(PRICE_INDICES[0])
  const [view, setView] = useState<ChartView>('mom')
  const rent = price.key === 'rent'
  const facts = useApi(`facts:${region}:${months}:${price.key}`, (signal) => fetchRegionFacts(region, months, signal, price.key))
  const brief = useApi(`brief:${region}:${months}:${price.key}`, (signal) => fetchRegionBrief(region, months, signal, price.key))
  // 조건을 바꾸면 새 응답이 올 때까지 이전 조건의 자료가 남아 있다: 지금 고른 지역·기간의 것만 쓴다.
  const current = <T extends { region: string; window_months: number; focus?: string }>(data: T | null) => (
    data && data.region === region && data.window_months === months && (data.focus ?? 'rent') === price.key ? data : null
  )
  const data = current(facts.data)
  const written = current(brief.data)
  const nation = region === NATION
  const item = regionOf(research.data, region)
  const h3 = horizonOf(item, 3)
  const h6 = horizonOf(item, 6)
  // 전국은 따로 수집한 전국 지수(scope nation), 시도는 17개 시도 계열
  const metric = series.data?.metrics.find((entry) => entry.var === price.var && entry.scope === (nation ? 'nation' : 'sido'))
  // 어느 지역을 골라도 전국·서울을 같이 그린다 (고른 지역이 그중 하나면 나머지만)
  const compare = compareRegions(price).filter(([name]) => name !== region).flatMap(([name, color]) => {
    const found = series.data?.metrics.find((entry) => entry.var === price.var && entry.scope === (name === NATION ? 'nation' : 'sido'))
    return found?.series[name] ? [{ region: name, color, metric: found }] : []
  })
  const query = `region=${encodeURIComponent(region)}`
  const alerts = alertCounts(research.data)
  const chooseRegion = (name: string) => {
    setRegion(name)
    if (name === NATION && view === 'prob') setView('mom')   // 급등락 확률은 시도별 예측에만 있다
  }

  return (
    <section aria-labelledby="outlook-title">
      <div className="sec-head">
        <h2 className="sec-title" id="outlook-title">Overview</h2>
        <span className="sec-sub">시장 동향 및 전망</span>
      </div>

      <article className="ol-card" aria-busy={facts.status === 'loading' || facts.refreshing}>
        <header className="ol-head">
          <h3 className="ol-title">{region} {price.name} · {rent ? '동향 및 전망' : '동향'}</h3>
          {data && <span className="ol-asof">{periodLabel(data.period, true)} 기준</span>}
          {/* 지역 → 거래 유형: 카드 전체에 걸리는 설정이라 제목 줄 오른쪽. 동향 기간은 '동향' 문단 제목 옆(예측은 3·6개월 고정이라 동향에만 걸린다) */}
          <div className="ol-tools sec-tools" role="toolbar" aria-label="동향 보기 설정">
            <label className="seg-group"><span className="seg-label">지역</span>
              <select value={region} onChange={(event) => chooseRegion(event.target.value)}>{OVERVIEW_REGIONS.map((name) => <option key={name}>{name}</option>)}</select>
            </label>
            <div className="seg-group" role="group" aria-label="거래 유형">
              <span className="seg-label">거래 유형</span>
              <div className="seg">
                {PRICE_INDICES.map((entry) => <button key={entry.key} type="button" aria-pressed={entry.key === price.key} onClick={() => {
                  setPrice(entry)
                  if (entry.key !== 'rent' && view === 'prob') setView('mom')
                }}>{entry.name}</button>)}
              </div>
            </div>
          </div>
        </header>
        <div className="ol-grid">
          <div className="ol-left">
            <div className="ol-verdicts">
              <div className="ol-verdict">
                <p className="ol-vlabel">동향 · 최근 {months}개월</p>
                {data ? (
                  <>
                    <p className={`ol-vmain ${toneOf(data.headline.direction)}`}><strong>{data.headline.word}</strong><span>{data.headline.change}</span></p>
                    <p className="ol-vsub">월평균 {data.headline.monthly} · {data.headline.rank != null
                      ? `${data.headline.of}개 시도 중 ${data.headline.rank}위`
                      : `${data.headline.of}개 시도 중 상승 ${data.headline.up ?? 0}곳 · 하락 ${data.headline.down ?? 0}곳`}</p>
                  </>
                ) : facts.status === 'error' || facts.status === 'empty' ? <p className="ol-vsub">지표를 받지 못했습니다.</p> : <p className="ol-vsub">계산하는 중…</p>}
              </div>
              {rent ? <div className="ol-verdict">
                <p className="ol-vlabel">전망 · 향후 6개월</p>
                {nation && !item ? (
                  // 전국 예측(시도 예측의 가중합)이 없는 실행: 예측값 대신 시도별 경보 현황을 보여 준다
                  alerts ? <>
                    <p className="ol-vmain tone-flat"><strong>시도별 예측</strong></p>
                    <p className="ol-vsub">급등 경보 {alerts.up.length}곳 · 급락 경보 {alerts.down.length}곳 (향후 6개월, {alerts.of}개 시도)</p>
                  </> : research.status === 'error' ? <p className="ol-vsub">예측을 받지 못했습니다.</p> : <p className="ol-vsub">불러오는 중…</p>
                ) : h6?.published && h6.change_pct != null ? (
                  <>
                    <p className={`ol-vmain ${toneOf(h6.change_pct)}`}>
                      <strong>{trendWord(h6.change_pct, 6)}</strong><span>{pct(h6.change_pct)}</span>
                      {h6.alert && h6.alert !== 'mid' && <span className={`chip ${ALERT_LABEL[h6.alert][1]}`}>{ALERT_LABEL[h6.alert][0]}</span>}
                    </p>
                    <p className="ol-vsub">80% 범위 {h6.lo?.toFixed(1)}~{h6.hi?.toFixed(1)} · 향후 3개월 {h3?.published ? `${pct(h3.change_pct)}${alertMark(h3.alert)}` : '미공개'}</p>
                  </>
                ) : item ? <><p className="ol-vmain tone-flat"><strong>예측 미공개</strong></p><p className="ol-vsub">{h3?.published ? `향후 3개월 ${pct(h3.change_pct)}${alertMark(h3.alert)}` : '예측을 공개하지 않는 지역입니다.'}</p></>
                  : research.status === 'empty' ? <p className="ol-vsub">예측 결과가 아직 없습니다.</p>
                    : research.status === 'error' ? <p className="ol-vsub">예측을 받지 못했습니다.</p> : <p className="ol-vsub">불러오는 중…</p>}
              </div> : <div className="ol-verdict">
                <p className="ol-vlabel">현재 지수 · {price.name}</p>
                <p className="ol-vmain"><strong>{data?.headline.now ?? '–'}</strong></p>
                {data && <p className="ol-vsub">{data.headline.of}개 시도 평균 변화율 {data.headline.average}</p>}
              </div>}
            </div>

            <div className="ol-text">
              <div className="ol-subhead">
                <h4>동향</h4>
                <div className="seg seg-sm" role="group" aria-label="동향을 볼 기간">
                  {WINDOWS.map((value) => <button key={value} type="button" aria-pressed={value === months} onClick={() => setMonths(value)}>{value}개월</button>)}
                </div>
              </div>
              {written ? <BriefText brief={written} facts={data} />
                : brief.status === 'error' || brief.status === 'empty'
                  ? <p className="note">{brief.message ?? '문장을 받지 못했습니다.'} 숫자는 오른쪽 ‘근거 지표’에서 볼 수 있습니다. <button type="button" className="text-button" onClick={brief.reload}>다시 시도</button></p>
                  : <Loading label="동향을 정리하고 있습니다…" lines={3} />}
              {written?.note && <p className="note">{written.note}</p>}

              {rent && (
                <>
                  <h4>향후 6개월 전망</h4>
                  {research.data && nation ? nationOutlookSentences(research.data, item).map((sentence) => <p key={sentence}>{sentence}</p>)
                    : research.data && item ? outlookSentences(item, research.data, region).map((sentence) => <p key={sentence}>{sentence}</p>)
                    : research.status === 'empty' ? <p className="note">예측 결과가 아직 없습니다.</p>
                      : research.status === 'error' ? <p className="note">{research.message} <button type="button" className="text-button" onClick={research.reload}>다시 시도</button></p>
                        : <Loading label="예측을 불러오고 있습니다…" lines={2} />}
                </>
              )}
            </div>
            <p className="ol-links">
              {/* 지역별 동향·검토 보고서는 17개 시도 화면이다 */}
              {!nation && <Link to={`/region?${query}&months=${months}&focus=${price.key}`} className="more">{region} 지역별 동향 »</Link>}
              {rent && <Link to={nation ? '/forecast' : `/forecast?${query}`} className="more">{nation ? '시도별 예측 보기 »' : '예측 자세히 »'}</Link>}
              {!nation && <Link to={`/region/report?${query}`} className="more">지역 검토 보고서 »</Link>}
            </p>
          </div>

          <div className="ol-right">
            {series.status === 'loading' && <Loading label="지수의 흐름을 불러오고 있습니다…" lines={5} />}
            {series.status === 'error' && <ErrorBox message={series.message ?? ''} onRetry={series.reload} />}
            {series.data && (metric
              ? <OutlookChart metric={metric} price={price} region={region} item={item} research={research.data} view={view} setView={setView} compare={compare} />
              : <Empty message={`${price.title} 자료가 없습니다.`} />)}
            {(facts.status === 'error' || facts.status === 'empty') && <ErrorBox message={facts.message ?? '지표를 받지 못했습니다.'} onRetry={facts.reload} />}
            {data && <Evidence facts={data} />}
          </div>
        </div>
        <p className="ol-foot">
          동향 평가는 공표 통계를 바탕으로 합니다. {rent ? '월세 전망은 모형의 예측이며 확정된 값이 아닙니다.' : '3·6개월 예측은 월세지수에 한해 제공합니다.'} 참고 자료이며 투자 권유가 아닙니다.
        </p>
      </article>
    </section>
  )
}

// ── KHMI Dashboard: 주택시장 가격 동향 · 주요 금리 동향 · 주요 정책 동향 ───

/** 지표 묶음을 기다리는 칸: 불러오는 중 · 오류 · 자료 있음. */
function WithSeries({ series, label, children }: { series: Loaded<Bundle>; label: string; children: (bundle: Bundle) => ReactNode }) {
  if (series.status === 'loading') return <Loading label={label} lines={4} />
  if (!series.data) return <ErrorBox message={series.message ?? '지표 자료를 받지 못했습니다.'} onRetry={series.reload} />
  return <>{children(series.data)}</>
}

function PriceTrend({ bundle }: { bundle: Bundle }) {
  const [view, setView] = useState<'level' | 'yoy' | 'mom'>('mom')
  const box = useRef<HTMLDivElement>(null)
  useIndicatorView(box, [`${RENT}:sido`], 'index')
  const metric = metricsFor(bundle, RENT, 'sido').list[0]
  if (!metric) return <Empty message="월세통합가격지수 자료가 없습니다." />
  const regions = savedRegions().filter((name) => metric.series[name])
  if (!regions.length) return <Empty message="고른 시도의 자료가 없습니다." />
  const first = regions[0]
  const text = describe(undefined, metric, first)
  const rows = regions.map((name) => (view === 'level' ? metric.series[name] : changeSeries(metric.series[name], view === 'mom' ? 1 : 12, 'pct')))
  const cut = sliceYears(metric.periods, rows, CHART_YEARS)
  const viewLabel = view === 'level' ? '수준' : view === 'yoy' ? changeName(metric) : '전월 대비'
  const subtitle = `${view === 'level' ? '지수' : `${viewLabel} 증감률(%)`} · 월 · 최근 ${CHART_YEARS}년`
  const source = `자료: 한국부동산원 R-ONE, ${dataBase(metric)}`
  const position = recentPosition(metric, first)
  const chart = cut.rows.map((values, index) => ({ key: regions[index], name: regions[index], color: COLORS[index], values }))
  return (
    <div ref={box}>
      <p className="meta-line">{regions.join(' · ')}{text.latest ? ` | ${periodLabel(text.latest.period, true)} 기준` : ''}</p>
      <h4 className="col-headline">{text.headline}</h4>
      <div className="chart-tools">
        <p className="chart-title">아파트 월세통합가격지수<span>{subtitle}</span></p>
        <DownloadButton payload={{
          varId: metric.var, scope: metric.scope, title: '아파트 월세통합가격지수', subtitle, source, view, viewLabel, range: String(CHART_YEARS),
          sourceTable: metric.source ?? '', method: metric.method ?? '', release: metric.release ?? '', periods: cut.periods,
          series: chart.map((line) => ({ name: line.name, values: line.values })),
        }} />
      </div>
      <div className="text-tabs" role="group" aria-label="차트 값">
        {([['mom', '전월 대비'], ['yoy', '전년동월 대비'], ['level', '수준']] as const).map(([value, label]) => (
          <button key={value} type="button" aria-pressed={view === value} onClick={() => setView(value)}>{label}</button>
        ))}
      </div>
      <LineChart periods={cut.periods} series={chart} height={240} zeroLine={view !== 'level'} format={view === 'level' ? undefined : changeFormat(view === 'mom' ? 2 : 1)}
                 label={`${regions.join('·')} 아파트 월세통합가격지수 ${viewLabel}`} />
      <p className="chart-note">자료: 한국부동산원 R-ONE</p>
      {/* 핵심 수치는 위 제목에 있다: 풀어 쓴 설명은 접어 둔다 */}
      <details className="col-more">
        <summary>자세히 보기</summary>
        <ul className="bullets">
        <li>{text.body[0]}</li>
        {regions.slice(1).map((name) => {
          const latest = latestOf(metric, name)
          return latest ? <li key={name}>{name} {fmtValue(latest.value, metric.unit)}, {changeName(metric)} {fmtChange(latest.change, latest.mode, metric.unit)}</li> : null
        })}
        {position && <li>{first}의 현재 수준은 {position}{/최고$|최저$/.test(position) ? '치' : ''}입니다.</li>}
        </ul>
      </details>
      <p className="byline"><Link to="/dashboard/rental" className="more">④ 임대시장 수급 »</Link></p>
    </div>
  )
}

/** 주요 금리 동향: 기준금리 · 국고채 3년 · 주택담보대출(신규) 금리의 최근 5년. */
function RateTrend({ bundle }: { bundle: Bundle }) {
  const box = useRef<HTMLDivElement>(null)
  const metrics = RATES.map(([id]) => metricsFor(bundle, id, 'sido').list[0])
  useIndicatorView(box, RATES.map(([id]) => `${id}:nation`), 'index')
  if (metrics.some((metric) => !metric)) return <Empty message="금리 자료가 없습니다." />
  // 세 금리의 공표 월이 달라, 달을 하나로 모아 놓고 맞춘다.
  const periods = [...new Set(metrics.flatMap((metric) => metric.periods))].sort()
  const rows = metrics.map((metric) => {
    const values = Object.values(metric.series)[0] ?? []
    const byPeriod = new Map(metric.periods.map((period, index) => [period, values[index]]))
    return periods.map((period) => byPeriod.get(period) ?? null)
  })
  const cut = sliceYears(periods, rows, CHART_YEARS)
  // 금리마다: 최신값과 그 달, 1년 전 값과의 차이(%p).
  const latest = rows.map((values) => {
    const index = values.findLastIndex((value) => value != null)
    if (index < 0) return null
    const before = values[index - 12]
    return { period: periods[index], value: values[index] as number, change: before == null ? null : (values[index] as number) - before }
  })
  const [base, bond, loan] = latest
  const bondThen = loan ? rows[1][periods.indexOf(loan.period)] : null
  const rate = (value: number) => `${value.toFixed(2)}%`
  const title = '기준금리 · 국고채 3년 · 주택담보대출'
  const subtitle = `연% · 월 · 최근 ${CHART_YEARS}년`
  const source = `자료: 한국은행 ECOS, ${dataBase(metrics[0])}`
  const chart = cut.rows.map((values, index) => ({ key: RATES[index][0], name: RATES[index][1], color: COLORS[index], values }))
  const headline = [base && `기준금리 ${rate(base.value)}`, loan && `주택담보대출 ${rate(loan.value)}`].filter(Boolean).join(', ')
  return (
    <div ref={box}>
      <p className="meta-line">전국 · 한국은행{base ? ` | ${periodLabel(base.period, true)} 기준` : ''}</p>
      <h4 className="col-headline">{headline || '금리 자료를 받지 못했습니다'}</h4>
      <div className="chart-tools">
        <p className="chart-title">{title}<span>{subtitle}</span></p>
        <DownloadButton payload={{
          varId: RATES.map(([id]) => id).join('+'), scope: 'nation', title, subtitle, source, view: 'level', viewLabel: '수준', range: String(CHART_YEARS),
          sourceTable: metrics.map((metric) => metric.source ?? '').join(' · '), periods: cut.periods, series: chart.map((line) => ({ name: line.name, values: line.values })),
        }} />
      </div>
      {/* 옆 칸(가격 동향)의 보기 탭 자리: 넓은 화면에서 두 차트의 높이를 맞춘다. 탭이 없는 칸이라 보이지 않게 비워 둔다 */}
      <div className="text-tabs tabs-spacer" aria-hidden="true"><button type="button" tabIndex={-1}>수준</button></div>
      <LineChart periods={cut.periods} series={chart} height={240} label={`${title} 추이`} format={(value, axis) => (axis ? `${fmtAxis(value)}%` : rate(value))} />
      <p className="chart-note">자료: 한국은행 ECOS</p>
      <details className="col-more">
        <summary>자세히 보기</summary>
        <ul className="bullets">
        {latest.map((item, index) => item && (
          <li key={RATES[index][0]}>
            {RATES[index][1]} {rate(item.value)} ({periodLabel(item.period, true)}){item.change != null && `, 1년 전보다 ${signed(item.change, 2, '%p')}`}
          </li>
        ))}
        {loan && bond && bondThen != null && <li>같은 달({periodLabel(loan.period, true)}) 주택담보대출 금리와 국고채 3년 금리의 차이는 {fmtNumber(loan.value - bondThen, 2)}%p입니다.</li>}
        </ul>
      </details>
      <p className="byline"><Link to="/dashboard" className="more">① 거시·금융 »</Link></p>
    </div>
  )
}

/** 주요 정책 동향: 부동산 정책 › 주요 정책 정리의 최근 발표 네 건. */
function PolicyColumn() {
  const policies = useApi('policies', () => fetchPolicies())
  const items = [...(policies.data?.policies ?? [])].sort((a, b) => b.published_at.localeCompare(a.published_at)).slice(0, 4)
  if (policies.status === 'loading') return <Loading label="정책 자료를 불러오고 있습니다…" lines={4} />
  if (policies.status === 'error') return <ErrorBox message={policies.message ?? ''} onRetry={policies.reload} />
  if (!items.length) return <Empty message="정리한 정책이 아직 없습니다." />
  return (
    <>
      {items.map((policy) => (
        <div key={policy.id} className="policy-item">
          <p className="meta-line">{policy.agency} | {policy.published_at} | {policy.category}</p>
          <h4><Link to="/policy/news">{policy.title}</Link></h4>
          {policy.summary && <p className="policy-sum">{policy.summary}</p>}
        </div>
      ))}
      {policies.data?.last_checked_at && <p className="chart-note">{kstText(policies.data.last_checked_at)} 기준</p>}
    </>
  )
}

// ── KHMI Insight: 월세 동인(아래 Drivers) · 정책 기조 ───────────────────

function StanceColumn() {
  const ledger = useApi('ledger', () => fetchLedger())
  const data = ledger.data
  if (ledger.status === 'loading') return <Loading label="정책 원장을 불러오고 있습니다…" lines={4} />
  if (!data) return <ErrorBox message={ledger.message ?? ''} onRetry={ledger.reload} />
  return (
    <>
      <p className="meta-line">정책 기조 지수 · 기준선 100 | {dateDots(data.as_of)} 기준</p>
      <h4 className="col-headline">기조 지수 {data.stance.now} · {data.stance.label}</h4>
      <div className="gauge" role="img" aria-label={`50부터 150까지의 눈금에서 지금은 ${data.stance.now}입니다.`}><i style={{ left: `${Math.max(0, Math.min(100, data.stance.now - 50))}%` }} /></div>
      <div className="gauge-scale" aria-hidden="true"><span>50 · 완화</span><span>100</span><span>강화 · 150</span></div>
      {data.stance.summary && <p className="col-note">{data.stance.summary}</p>}
      <div className="pill-row" style={{ marginTop: 10 }}>
        {data.tools.map((tool) => <span key={tool.name} className="chip chip-plain">{tool.name} · {tool.state}</span>)}
      </div>
      <p className="chart-note"><Link to="/policy/zones">규제지역 지도 »</Link></p>
    </>
  )
}

// ── 시도별 가격 상승률 ───────────────────────────────────────────────────

/** 그 지표의 지역별 변화: 모든 시도에 값이 있는 마지막 달 기준. */
function mapValues(metric: Metric, lag: number) {
  const regions = SIDO.filter((name) => metric.series[name])
  let index = metric.periods.length - 1
  for (; index >= lag; index--) {
    const at = index
    if (regions.every((name) => metric.series[name][at] != null && metric.series[name][at - lag])) break
  }
  if (index < lag || !regions.length) return null
  const levels = Object.fromEntries(regions.map((name) => [name, { now: metric.series[name][index] as number, before: metric.series[name][index - lag] as number }]))
  const values = Object.fromEntries(regions.map((name) => [name, (levels[name].now / levels[name].before - 1) * 100]))
  return { period: metric.periods[index], before: metric.periods[index - lag], values, levels }
}

type MapMetric = (typeof MAP_METRICS)[number][0]
type MapBasis = 'outlook' | 'yoy' | 'mom'
const MAP_BASES: [MapBasis, string][] = [['outlook', '향후 6개월 전망'], ['yoy', '전년동월 대비'], ['mom', '전월 대비']]

/**
 * 향후 6개월 전망 지도: 연구 모형의 시도별 6개월 예측 변화율(마지막 공표 지수 대비). 예측을 공개하지 않은 시도는 비워 둔다.
 * 실제 지수의 상승률과 같은 지도·순위표를 쓰고, 경보와 공개하지 않은 시도는 아래 문장으로 적는다.
 */
function OutlookMapBody({ research }: { research: ResearchForecast }) {
  const [selected, setSelected] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  useIndicatorView(box, [`${RENT}:sido-map-outlook`], 'index')
  const rows = SIDO.map((region) => ({ region, item: regionOf(research, region) }))
    .map(({ region, item }) => ({ region, now: item?.now ?? null, h6: horizonOf(item, 6) }))
  const shown = rows.filter((row): row is typeof row & { h6: ResearchHorizon & { change_pct: number } } => !!row.h6?.published && row.h6.change_pct != null)
  if (!shown.length) return <Empty message="향후 6개월 예측을 공개한 시도가 없습니다." />
  const values = Object.fromEntries(shown.map((row) => [row.region, row.h6.change_pct]))
  const withheld = rows.filter((row) => !(row.region in values)).map((row) => row.region)
  const up = shown.filter((row) => row.h6.alert === 'up').map((row) => row.region)
  const down = shown.filter((row) => row.h6.alert === 'down').map((row) => row.region)
  const target = shown[0].h6.target_period
  const scale = divergingScale(Object.values(values))
  const format = (value: number) => signed(value, 2)
  const title = '아파트 월세가격지수 향후 6개월 전망 상승률'
  const sorted = Object.entries(values).sort((a, b) => b[1] - a[1])
  const byRegion = Object.fromEntries(shown.map((row) => [row.region, row]))
  const threshold = research.model.event_threshold_pct
  const upPct = Math.abs(threshold.up ?? 1)
  const downPct = Math.abs(threshold.down ?? -1)
  const probability = (p: number | null | undefined, event: 'up' | 'down') => (p == null ? '–'
    : <span className={p >= 0.5 ? `alert-${event}` : undefined}>{Math.round(p * 100)}%</span>)
  return (
    <div className="map-layout" ref={box}>
      <div>
        <div className="chart-tools">
          <p className="chart-title">{title}<span>{periodLabel(research.base_period, true)} → {periodLabel(target, true)} 예측</span></p>
          <DownloadButton payload={{
            varId: RENT, scope: 'sido-map', view: 'outlook6', viewLabel: '향후 6개월 전망', range: target, title,
            subtitle: `향후 6개월 예측 상승률(%) · 예측을 공개한 ${shown.length}개 시도 · ${periodLabel(research.base_period, true)} 지수 대비 ${periodLabel(target, true)} 예측`,
            source: '연구 모형(DFMBA 10차) 예측 · 자료: 한국부동산원 R-ONE', method: `${research.rules.publish}. ${research.rules.band}`,
            table: [['순위', '시도', '예측 상승률(%)', `지수 (${research.base_period})`, `예측 지수 (${target})`, '80% 범위 아래', '80% 범위 위', '급등·급락 경보'],
              ...sorted.map(([region, value], index) => {
                const row = byRegion[region]
                return [index + 1, region, value, row.now, row.h6.point ?? null, row.h6.lo ?? null, row.h6.hi ?? null, row.h6.alert === 'up' ? '급등' : row.h6.alert === 'down' ? '급락' : '']
              })],
            regionNames: sorted.map(([region]) => region), periodText: `${target} (기준 ${research.base_period})`,
          }} />
        </div>
        <SidoMap values={values} colorOf={scale.colorOf} format={format} caption="월세가격지수 향후 6개월" selected={selected} onSelect={setSelected} legend={scale.legend}
                 label={`시도별 ${title} 지도. 값은 옆의 순위표에 있습니다.`} />
        <p className="chart-note">
          단위 %. 상승은 파랑, 하락은 빨강. 모형의 예측이며 확정된 값이 아닙니다.
          {' '}급등 경보 {up.length ? up.join('·') : '없음'} · 급락 경보 {down.length ? down.join('·') : '없음'}
          {withheld.length ? ` · 예측 미공개 ${withheld.join('·')}` : ''}
        </p>
      </div>
      <div>
        <p className="chart-title">시도 순위<span>지역을 누르면 그 지역의 예측으로 갈 수 있습니다</span></p>
        <RankList values={values} colorOf={scale.colorOf} format={format} selected={selected} onSelect={setSelected} label={`${title} 순위`}
                  extra={{ heads: ['급등 확률', '급락 확률'], cells: (region) => [probability(byRegion[region]?.h6.p_up, 'up'), probability(byRegion[region]?.h6.p_down, 'down')] }} />
        <p className="chart-note">급등 확률은 향후 6개월 {upPct}% 이상 오를 확률, 급락 확률은 {downPct}% 이상 내릴 확률입니다. 50% 이상이면 경보(굵은 글씨)입니다.</p>
        <p className="ol-links">
          {selected && <Link to={`/forecast?region=${encodeURIComponent(selected)}`} className="more">{selected} 예측 자세히 »</Link>}
          <Link to="/forecast" className="more">시도별 예측 »</Link>
        </p>
      </div>
    </div>
  )
}

/** 지도와 순위표. 자료가 온 뒤에 그려지므로 화면에 보인 지표 기록(useIndicatorView)을 여기에 붙인다. */
function PriceMapBody({ metric, name, change }: { metric: Metric; name: string; change: 'yoy' | 'mom' }) {
  const [selected, setSelected] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)
  useIndicatorView(box, [`${metric.var}:sido-map`], 'index')
  const result = mapValues(metric, change === 'mom' ? 1 : 12)
  if (!result) return <Empty message="이 지표는 시도별 자료가 없습니다." />
  const changeLabel = change === 'mom' ? '전월 대비' : '전년동월 대비'
  const scale = divergingScale(Object.values(result.values))
  const format = (value: number) => signed(value, 2)
  const title = `아파트 ${name}지수 ${changeLabel} 상승률`
  const sorted = Object.entries(result.values).sort((a, b) => b[1] - a[1])
  const round = (value: number) => Math.round(value * 1e6) / 1e6
  return (
    <div className="map-layout" ref={box}>
      <div>
        <div className="chart-tools">
          <p className="chart-title">{title}<span>{periodLabel(result.period, true)} 기준</span></p>
          <DownloadButton payload={{
            varId: metric.var, scope: 'sido-map', view: change, viewLabel: changeLabel, range: result.period, title,
            subtitle: `${changeLabel} 상승률(%) · 17개 시도 · ${periodLabel(result.period, true)} 기준 (비교 ${periodLabel(result.before, true)})`,
            source: `자료: 한국부동산원 R-ONE, ${dataBase(metric)}`, sourceTable: metric.source ?? '', release: metric.release ?? '',
            method: `${metric.method ?? ''} · 상승률 = 기준 시점 ÷ 비교 시점 − 1 (모든 시도에 값이 있는 마지막 달)`,
            table: [['순위', '시도', `${changeLabel} 상승률(%)`, `지수 (${result.period})`, `지수 (${result.before})`],
              ...sorted.map(([region, value], index) => [index + 1, region, round(value), round(result.levels[region].now), round(result.levels[region].before)])],
            regionNames: sorted.map(([region]) => region), periodText: `${result.period} (비교 ${result.before})`,
          }} />
        </div>
        <SidoMap values={result.values} colorOf={scale.colorOf} format={format} caption={`${name}지수 ${changeLabel}`} selected={selected} onSelect={setSelected} legend={scale.legend}
                 label={`시도별 ${title} 지도. 값은 옆의 순위표에 있습니다.`} />
        <p className="chart-note">단위 %. 상승은 파랑, 하락은 빨강. 자료: 한국부동산원 R-ONE</p>
      </div>
      <div>
        <p className="chart-title">시도 순위<span>지역을 누르면 그 지역의 화면으로 갈 수 있습니다</span></p>
        <RankList values={result.values} colorOf={scale.colorOf} format={format} selected={selected} onSelect={setSelected} label={`${title} 순위`} />
        <p className="ol-links">
          {selected && <Link to={`/region?region=${encodeURIComponent(selected)}`} className="more">{selected} 지역별 동향 »</Link>}
          <Link to="/region/compare" className="more">17개 시도 비교 »</Link>
        </p>
      </div>
    </div>
  )
}

function PriceMap({ series, research }: { series: Loaded<Bundle>; research: Loaded<ResearchForecast> }) {
  // 기본: 월세가격 · 향후 6개월 전망
  const [varId, setVarId] = useState<MapMetric>(RENT)
  const [basis, setBasis] = useState<MapBasis>('outlook')
  const outlook = basis === 'outlook' && varId === RENT
  const change = basis === 'mom' ? 'mom' : 'yoy'
  const metric = series.data?.metrics.find((item) => item.var === varId && item.scope === 'sido')
  const name = MAP_METRICS.find(([id]) => id === varId)?.[1] ?? ''
  return (
    <section aria-labelledby="map-title">
      <div className="sec-head">
        <h2 className="sec-title" id="map-title">시도별 가격 상승률</h2>
        <span className="sec-sub">17개 시도 · 아파트 가격지수</span>
        <div className="sec-tools">
          <div className="seg-group" role="group" aria-label="지도에 칠할 지표">
            <span className="seg-label">지표</span>
            <div className="seg">{MAP_METRICS.map(([id, label]) => <button key={id} type="button" aria-pressed={varId === id} onClick={() => {
              setVarId(id)
              if (id !== RENT && basis === 'outlook') setBasis('yoy')   // 전망은 월세만 있다
            }}>{label}</button>)}</div>
          </div>
          <div className="seg-group" role="group" aria-label="비교 기준">
            <span className="seg-label">기준</span>
            <div className="seg">
              {MAP_BASES.filter(([value]) => value !== 'outlook' || varId === RENT).map(([value, label]) =>
                <button key={value} type="button" aria-pressed={basis === value} onClick={() => setBasis(value)}>{label}</button>)}
            </div>
          </div>
        </div>
      </div>
      <div className="home-box map-box">
        {outlook ? <>
          {research.status === 'loading' && <Loading label="시도별 예측을 불러오고 있습니다…" lines={5} />}
          {research.status === 'error' && <ErrorBox message={research.message ?? ''} onRetry={research.reload} />}
          {research.status === 'empty' && <Empty message="예측 결과가 아직 없습니다." />}
          {research.data && <OutlookMapBody research={research.data} />}
        </> : <>
          {series.status === 'loading' && <Loading label="17개 시도의 가격지수를 불러오고 있습니다…" lines={5} />}
          {series.status === 'error' && <ErrorBox message={series.message ?? ''} onRetry={series.reload} />}
          {series.data && (metric ? <PriceMapBody key={varId} metric={metric} name={name} change={change} /> : <Empty message="이 지표는 시도별 자료가 없습니다." />)}
        </>}
      </div>
    </section>
  )
}

// ── 부동산 가격 동인: 연구 모형 변화율의 동인별 기여(Shapley 값) ─────────────

function Drivers() {
  const [region, setRegion] = useState('서울')
  const [h, setH] = useState(6)
  const drivers = useApi(`research-drivers:${region}`, () => fetchResearchDrivers(region))
  return (
    <article className="home-col drv-col" aria-labelledby="drivers-title">
      <div className="drv-head">
        <h3 className="col-title" id="drivers-title">부동산 가격 동인</h3>
        <div className="drv-tools ol-tools sec-tools" role="toolbar" aria-label="동인 보기 설정">
          <label className="seg-group"><span className="seg-label">지역</span>
            <select value={region} onChange={(event) => setRegion(event.target.value)}>{OVERVIEW_REGIONS.map((name) => <option key={name}>{name}</option>)}</select>
          </label>
          <div className="seg-group" role="group" aria-label="변화율 기간">
            <span className="seg-label">기간</span>
            <div className="seg">{RESEARCH_HORIZONS.map((value) => <button key={value} type="button" aria-pressed={h === value} onClick={() => setH(value)}>{value}개월</button>)}</div>
          </div>
        </div>
      </div>
      <p className="meta-line">월세 변화율을 6개 동인 · 자기 추세 · 지역 특성으로 나눈 기여도(Shapley 값) | 연구 모형</p>
      {drivers.status === 'loading' && <Loading label="동인별 기여도를 불러오고 있습니다…" lines={4} />}
      {drivers.status === 'error' && <ErrorBox message={drivers.message ?? ''} onRetry={drivers.reload} />}
      {drivers.status === 'empty' && <Empty message="동인별 기여도가 아직 없습니다. 다음 모형 실행 뒤에 나옵니다." />}
      {drivers.data && <DriversBody data={drivers.data} h={h} />}
    </article>
  )
}

function DriversBody({ data, h }: { data: ResearchDrivers; h: number }) {
  const block = data.horizons[String(h)]
  if (!block) return <Empty message={`${h}개월 분해가 없습니다.`} />
  const { past, forecast } = block
  const { groups, region } = data
  // 문장은 6개 동인 가운데서 고른다(자기 추세 · 지역 특성은 설명이 아니라 관성 · 고정 수준이라 뺀다)
  const ranked = forecast ? groups.filter((g) => g.id !== 'momentum' && g.id !== 'region')
    .map((g) => ({ name: g.name, value: forecast.c[g.id] ?? 0 })).sort((a, b) => b.value - a.value) : []
  // 반올림하면 0 인 기여(±0.005%p 미만)는 '끌어올린다·끌어내린다'고 쓰지 않는다
  const top = ranked[0]?.value >= 0.005 ? ranked[0] : undefined
  const bottom = ranked[ranked.length - 1]?.value <= -0.005 ? ranked[ranked.length - 1] : undefined
  const title = `${region} 월세 ${h}개월 변화율의 동인별 기여`
  return (
    <div className="drv-grid">
      <div className="drv-panel">
        <div className="chart-tools">
          <div className="chart-title">과거와 전망 변화율 분해<span>{periodLabel(past.target[0], true)}~{periodLabel(forecast?.target ?? past.target[past.target.length - 1], true)} · 끝나는 달 기준 · %</span></div>
          <DownloadButton payload={{
            varId: RENT, scope: 'drivers', view: `drivers${h}`, viewLabel: `${h}개월 변화율 분해`, title,
            range: `${past.target[0]}~${past.target[past.target.length - 1]}`,
            subtitle: `백테스트 결정월마다 그때 학습한 모형의 예측을 동인별 기여(%p)로 나눈 값. 기준값 + 기여의 합 = 예측, 실제 − 예측 = 모형 밖 요인`,
            source: '한국부동산원 등 47개 지표 · KHMI 연구 모형(E2)', method: data.method,
            table: [['변화가 끝나는 달', '결정월', `실제 ${h}개월 변화율(%)`, '예측(%)', BASE_NAME, ...groups.map((g) => g.name), '모형 밖 요인'],
              ...past.target.map((target, i) => [target, past.t[i], past.y[i], past.pred[i], past.base[i], ...groups.map((g) => past.c[g.id]?.[i] ?? null), past.residual[i]])],
          }} />
        </div>
        <DriverHistory block={block} groups={groups} h={h} label={title} />
      </div>
      <div className="drv-panel">
        <div className="chart-tools">
          <div className="chart-title">{h}개월 전망 분해<span>{forecast ? `${periodLabel(data.base_period, true)} → ${periodLabel(forecast.target, true)} · %p` : ''}</span></div>
        </div>
        {forecast ? <>
          <p className="drv-lead">
            {region} 월세는 {h}개월 뒤 <strong>{pp(forecast.pred)}%</strong>로 예측됩니다.
            {(top || bottom) && ' 6개 동인 가운데'}
            {top && <> 가장 크게 끌어올리는 동인은 <strong>{top.name}</strong>({pp(top.value)}%p)</>}
            {bottom && <>{top ? ', ' : ' '}가장 크게 끌어내리는 동인은 <strong>{bottom.name}</strong>({pp(bottom.value)}%p)</>}
            {top || bottom ? '입니다.' : ''}
          </p>
          <DriverOutlook forecast={forecast} groups={groups} />
        </> : <Empty message={`${region}의 ${h}개월 예측은 공개 기준을 넘지 못해 분해도 싣지 않습니다.`} />}
      </div>
      <details className="col-more drv-more">
        <summary>읽는 법</summary>
        <ul className="bullets">
          <li>막대 하나는 그 달까지 {h}개월 동안의 월세 변화율을, 그 {h}개월 전에 모형이 낸 예측 기준으로 나눈 것입니다. 기준값과 동인별 기여를 더하면 모형의 예측이 됩니다.</li>
          <li>기준값은 그때 학습에 쓴 직전 4년의 평균 예측이고, 동인별 기여는 각 동인의 지표가 그 평균에서 예측을 얼마나 올리거나 내렸는지(Shapley 값, %p)입니다.</li>
          <li>검은 선은 실제 변화율입니다. 선과 막대 합의 차이는 모형이 설명하지 못한 부분(모형 밖 요인)입니다.</li>
          <li>점선 오른쪽은 전망입니다. 마지막으로 공표된 달에서 {h}개월 뒤 달에 최신 예측을 같은 방식으로 나눈 막대를 그렸고, 흰 점이 예측 변화율입니다.</li>
          <li>자기 추세(짙은 회색)는 월세지수 자신의 최근 1·3·6개월 변화로, 예측에서 몫이 가장 크지만 원인이 아니라 관성이라 색 없이 그렸습니다. 기준값은 옅은 회색입니다. 지역 특성은 지역마다 다른 평균 수준입니다.{region === NATION ? ' 전국은 17개 시도의 기여를 전국 예측과 같은 가중치로 더한 값입니다.' : ''}</li>
          <li>모형의 기여도는 인과 효과가 아니라 예측이 무엇에 기대었는지를 보여 줍니다.</li>
        </ul>
      </details>
    </div>
  )
}

export function Home() {
  const series = useApi('home-series', () => fetchBundleVars(HOME_VARS, startPeriod()))
  const research = useApi('forecast-research', () => fetchResearchForecast())
  return (
    <div className="wrap home">
      <AskBar />
      <GoalLinks />
      <Outlook series={series} research={research} />

      <hr className="rule" />
      <PriceMap series={series} research={research} />

      <hr className="rule" />
      <section aria-labelledby="insight-title">
        <div className="sec-head">
          <h2 className="sec-title" id="insight-title">KHMI Insight</h2>
          <span className="sec-sub">월세 동인 및 정책 기조</span>
        </div>
        <div className="home-row home-box insight-row">
          <Drivers />
          <article className="home-col" aria-labelledby="stance-title">
            <div className="col-head"><h3 className="col-title" id="stance-title">정책 기조</h3><Link to="/policy" className="more">정책 기조와 대책 »</Link></div>
            <StanceColumn />
          </article>
        </div>
      </section>

      <hr className="rule" />
      <section aria-labelledby="dash-title">
        <div className="sec-head">
          <h2 className="sec-title" id="dash-title">KHMI Dashboard</h2>
          <Link to="/dashboard" className="more">부동산 데이터 »</Link>
        </div>
        <div className="home-row home-box dash-row">
          <article className="home-col" aria-labelledby="price-title">
            <h3 className="col-title" id="price-title">주택시장 가격 동향</h3>
            <WithSeries series={series} label="가격지수를 불러오고 있습니다…">{(bundle) => <PriceTrend bundle={bundle} />}</WithSeries>
          </article>
          <article className="home-col" aria-labelledby="rate-title">
            <h3 className="col-title" id="rate-title">주요 금리 동향</h3>
            <WithSeries series={series} label="금리 자료를 불러오고 있습니다…">{(bundle) => <RateTrend bundle={bundle} />}</WithSeries>
          </article>
          <article className="home-col" aria-labelledby="policy-title">
            <div className="col-head"><h3 className="col-title" id="policy-title">주요 정책 동향</h3><Link to="/policy/news" className="more">부동산 정책 »</Link></div>
            <PolicyColumn />
          </article>
        </div>
      </section>

      <p className="note home-note">
        자료: 한국부동산원 · 한국은행 · 통계청 · 국토교통부 · 정부 보도자료 (매일 갱신) <Link to="/about#data">데이터 · 방법 »</Link>
      </p>
    </div>
  )
}
