import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { fmtAxis, niceTicks, periodLabel, periodOrdinal } from '../lib/format'

export type ChartSeries = {
  key: string
  name: string
  color: string
  values: (number | null)[]
  /** 이 위치부터는 점선으로 그린다 (예측 구간). */
  dashedFrom?: number
  /** 값이 몇 달에만 있는 계열 (예: 3·6개월 뒤만 있는 예측): 빈 달을 건너 잇고, 값이 있는 자리에 점을 찍는다. */
  sparse?: boolean
  /** 막대 그래프(bars)에서 흐리게 그린다 (예: 예측에서 계산한 값). 끝 값 라벨을 적지 않는다. */
  muted?: boolean
  /** 비교용 계열 (예: 고른 지역 옆의 전국·서울): 가는 선으로 그리고 끝 점·끝 값 라벨을 적지 않는다. 막대 그래프에서도 선으로 그린다. */
  compare?: boolean
}

export type ChartBand = { from: number; to: number; tone: 'full' | 'part' }
export type ChartEvent = { index: number; label?: string }
export type ChartRange = { name: string; lo: (number | null)[]; hi: (number | null)[] }

type Props = {
  periods: string[]
  series: ChartSeries[]
  /** 화면낭독기와 표 제목에 쓰는 이름. */
  label: string
  /** 값 표기. axis=true 면 축 눈금용(짧게). */
  format?: (value: number, axis?: boolean) => string
  height?: number
  zeroLine?: boolean
  /** 월별 값을 0에서 시작하는 막대로 그린다. 예측에서 계산한 계열은 muted로 구분한다. */
  bars?: boolean
  /** 이 위치부터는 잠정값: 점선으로 잇고 옅은 바탕을 깐다. */
  provisionalAt?: number
  unitLabel?: string
  /** 기간 음영 (예: 규제지역이던 기간). */
  bands?: ChartBand[]
  /** 세로 표시선 (예: 주요 대책 시점). */
  events?: ChartEvent[]
  /** 값의 범위 띠 (예: 예측 80% 범위). */
  range?: ChartRange
  /** 실제값과 예측을 가르는 위치. */
  nowAt?: number
  /** 기준이 되는 값의 가로선 (예: 지수의 평균 100). */
  reference?: { value: number; label: string }
  /** 값이 계단처럼 바뀌는 계열 (예: 대책이 나올 때만 바뀌는 지수). */
  stepped?: boolean
  tooltipNote?: (index: number) => string | null
  table?: boolean
}

/** 그릴 자리의 실제 너비(px). 차트를 이 너비로 그려 글자가 화면 크기와 상관없이 같은 크기로 보이게 한다. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const node = ref.current
    if (!node) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

const defaultFormat = (value: number, axis?: boolean) => (axis ? fmtAxis(value) : value.toFixed(1))

/** 같은 축을 쓰는 계열들의 꺾은선. 마우스·터치·키보드로 시점을 고르면 그 시점의 모든 계열 값을 보여 준다. */
export function LineChart({ periods, series, label, format = defaultFormat, height, zeroLine, bars = false, provisionalAt, unitLabel, bands, events, range, nowAt, reference, stepped, tooltipNote, table = true }: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const [plot, measured] = useWidth()
  const count = periods.length
  const all = [...series.flatMap((item) => item.values), ...(range ? [...range.lo, ...range.hi] : [])].filter((value): value is number => value != null)
  if (count < 2 || all.length === 0) return <p className="chart-empty">선택한 기간에 자료가 없습니다.</p>

  const W = measured || 560
  const H = height ?? (W < 420 ? 220 : 260)
  let low = Math.min(...all)
  let high = Math.max(...all)
  if (zeroLine || bars) {
    low = Math.min(low, 0)
    high = Math.max(high, 0)
  }
  if (reference) {
    low = Math.min(low, reference.value)
    high = Math.max(high, reference.value)
  }
  const ticks = niceTicks(low, high)
  const tickText = ticks.map((tick) => format(tick, true))
  const ends = series.flatMap((item) => {
    const index = item.values.findLastIndex((value) => value != null)
    return index < 0 ? [] : [{ ...item, index, value: item.values[index] as number }]
  })
  // 끝 값 라벨은 비교용 계열에는 적지 않는다 (값은 말풍선·표에서 읽는다)
  const labelEnds = ends.filter((item) => !item.compare)
  const endText = labelEnds.map((item) => format(item.value))
  const M = {
    top: unitLabel || events?.some((event) => event.label) ? 22 : 12,
    right: Math.max(18, Math.max(0, ...endText.map((text) => text.length)) * 7 + 16),
    bottom: 30,
    left: Math.max(34, Math.max(...tickText.map((text) => text.length)) * 6.6 + 12),
  }
  const PW = Math.max(40, W - M.left - M.right)
  const PH = H - M.top - M.bottom
  const y0 = ticks[0]
  const y1 = ticks[ticks.length - 1]
  const slot = PW / (bars ? count : count - 1)
  const x = (index: number) => M.left + (index + (bars ? 0.5 : 0)) * slot
  const y = (value: number) => M.top + (1 - (value - y0) / (y1 - y0)) * PH
  const base = M.top + PH

  const path = (values: (number | null)[], from: number, to: number, bridge = false) => {
    let drawing = false
    let d = ''
    for (let index = Math.max(0, from); index < Math.min(to, count); index++) {
      const value = values[index]
      if (value == null) {
        if (!bridge) drawing = false
        continue
      }
      // 계단 꼴: 먼저 옆으로 가고 그다음 위아래로 움직인다 (값이 바뀐 달에 꺾인다).
      d += drawing ? (stepped ? `H${x(index).toFixed(1)}V${y(value).toFixed(1)}` : `L${x(index).toFixed(1)} ${y(value).toFixed(1)}`) : `M${x(index).toFixed(1)} ${y(value).toFixed(1)}`
      drawing = true
    }
    return d
  }
  const rangePath = () => {
    if (!range) return ''
    const points = range.lo.map((lo, index) => ({ index, lo, hi: range.hi[index] })).filter((point): point is { index: number; lo: number; hi: number } => point.lo != null && point.hi != null)
    if (points.length < 2) return ''
    return `M${points.map((point) => `${x(point.index).toFixed(1)} ${y(point.hi).toFixed(1)}`).join('L')}L${points.reverse().map((point) => `${x(point.index).toFixed(1)} ${y(point.lo).toFixed(1)}`).join('L')}Z`
  }

  // x축: 글자가 겹치지 않는 간격 중 연·반기 경계에 맞는 것을 고른다.
  const { perYear } = periodOrdinal(periods[0])
  const steps = [1, 2, 3, 4, 6, 12, 24, 36, 60, 120].filter((step) => (step < perYear ? perYear % step === 0 : step % perYear === 0))
  const maxLabels = Math.max(2, Math.floor(PW / 56))
  const step = steps.find((size) => count / size <= maxLabels) ?? steps[steps.length - 1]
  const xTicks = periods.map((period, index) => ({ period, index })).filter(({ period }) => periodOrdinal(period).ord % step === 0)

  // 끝 값 라벨이 겹치면 쌓지 않는다: 하나만 적고 나머지는 범례·말풍선·표에 맡긴다.
  // 적는 것은 가장 오른쪽에서 끝나는 계열이다 (끝나는 자리가 같으면 첫 계열). 실제값 뒤에 예측이 이어질 때 예측의 끝 값을 적게 된다.
  const sorted = [...labelEnds].sort((a, b) => y(a.value) - y(b.value))
  const crowded = sorted.some((item, index) => index > 0 && y(item.value) - y(sorted[index - 1].value) < 14)
  const labelled = !labelEnds.length ? [] : bars ? labelEnds.filter((item) => !item.muted)
    : crowded ? [labelEnds.reduce((best, item) => (item.index > best.index ? item : best))] : labelEnds
  const pAt = provisionalAt != null && provisionalAt < count ? provisionalAt : null
  // 세로 표시선의 이름: 앞의 이름과 겹치거나 차트 밖으로 나가면 적지 않는다 (선은 그대로 두고, 이름은 말풍선과 표에서 읽는다).
  const marks = (events ?? []).reduce<(ChartEvent & { at: number; show: boolean; edge: number })[]>((list, event) => {
    const at = x(event.index)
    const half = ((event.label?.length ?? 0) * 11.5) / 2 + 3
    const edge = list.length ? list[list.length - 1].edge : M.left - 8
    const show = !!event.label && at - half >= edge && at + half <= W - 2
    return [...list, { ...event, at, show, edge: show ? at + half : edge }]
  }, [])

  const pick = (event: PointerEvent<SVGRectElement>) => {
    const box = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!box) return
    const position = ((event.clientX - box.left) / box.width) * W
    setHover(Math.max(0, Math.min(count - 1, Math.round((position - x(0)) / slot))))
  }
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const current = hover ?? count - 1
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: count - 1 }[event.key]
    if (event.key === 'Escape') setHover(null)
    if (next === undefined) return
    event.preventDefault()
    setHover(Math.max(0, Math.min(count - 1, next)))
  }
  const summary = `${label}. ${periodLabel(periods[0], true)}부터 ${periodLabel(periods[count - 1], true)}까지. 최신값: ${ends.map((item) => `${item.name} ${format(item.value)}`).join(', ')}.`
  const note = hover != null ? tooltipNote?.(hover) : null

  return (
    <div className="chart">
      {(series.length > 1 || range || pAt != null) && (
        <ul className="legend">
          {series.map((item) => (
            <li key={item.key}>{bars && !item.compare
              ? <span className="box-key" style={{ background: item.color, opacity: item.muted ? 0.4 : 0.9 }} />
              : <span className={`line-key${item.dashedFrom === 0 ? ' dashed' : ''}`} style={{ borderColor: item.color }} />}{item.name}</li>
          ))}
          {range && <li><span className="box-key" style={{ background: 'var(--range)' }} />{range.name}</li>}
          {pAt != null && <li><span className="line-key dashed" style={{ borderColor: 'var(--muted)' }} />잠정값</li>}
        </ul>
      )}
      <div className="chart-plot" ref={plot} tabIndex={0} role="group" aria-label={`${summary} 왼쪽·오른쪽 화살표로 시점을 옮깁니다.`}
           onKeyDown={move} onFocus={() => setHover((value) => value ?? count - 1)} onBlur={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary}>
          {bands?.map((band) => (
            <rect key={`${band.from}-${band.to}`} x={x(band.from)} y={M.top} width={Math.max(1, x(Math.min(band.to + 1, count - 1)) - x(band.from))} height={PH}
                  fill={band.tone === 'full' ? 'var(--band)' : 'var(--band-soft)'} />
          ))}
          {pAt != null && <rect x={x(Math.max(pAt - 0.5, 0))} y={M.top} width={x(count - 1) - x(Math.max(pAt - 0.5, 0)) + 4} height={PH} fill="var(--band-soft)" />}
          {ticks.map((tick, index) => (
            <g key={tick}>
              <line x1={M.left} x2={W - M.right} y1={y(tick)} y2={y(tick)} stroke={zeroLine && tick === 0 ? 'var(--axis)' : 'var(--grid)'} strokeWidth={1} />
              <text className="axis-text" x={M.left - 8} y={y(tick) + 4} textAnchor="end">{tickText[index]}</text>
            </g>
          ))}
          {unitLabel && <text className="axis-text" x={M.left - 8} y={M.top - 9} textAnchor="end">{unitLabel}</text>}
          <line x1={M.left} x2={W - M.right} y1={base} y2={base} stroke="var(--axis)" strokeWidth={1} />
          {xTicks.map(({ period, index }) => (
            <text key={period} className="axis-text" x={x(index)} y={base + 18} textAnchor={x(index) > W - M.right - 16 ? 'end' : x(index) < M.left + 16 ? 'start' : 'middle'}>
              {step >= perYear ? period.slice(0, 4) : periodLabel(period)}
            </text>
          ))}
          {marks.map((event) => (
            <g key={`${event.index}-${event.label ?? ''}`}>
              <line x1={event.at} x2={event.at} y1={M.top} y2={base} stroke="var(--axis)" strokeWidth={1} />
              {event.show && <text className="event-label" x={event.at} y={M.top - 4} textAnchor="middle">{event.label}</text>}
            </g>
          ))}
          {reference && (
            <g>
              <line x1={M.left} x2={W - M.right} y1={y(reference.value)} y2={y(reference.value)} stroke="var(--muted)" strokeWidth={1} />
              <text className="axis-text" x={M.left + 6} y={y(reference.value) - 5}>{reference.label}</text>
            </g>
          )}
          {range && <path d={rangePath()} fill="var(--range)" />}
          {nowAt != null && <line x1={x(nowAt)} x2={x(nowAt)} y1={M.top} y2={base} stroke="var(--muted)" strokeWidth={1} />}
          {hover != null && <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={base} stroke="var(--ink-3)" strokeWidth={1} />}
          {series.map((item) => {
            if (bars && !item.compare) {
              const width = slot * 0.7
              return <g key={item.key} className="chart-bars" style={{ fill: item.color, stroke: item.muted ? item.color : 'none' }} strokeDasharray={item.muted ? '2 2' : undefined}>
                {item.values.map((value, index) => value == null ? null : (
                  <rect key={periods[index]} x={x(index) - width / 2} width={width}
                        y={Math.min(y(value), y(0))} height={Math.max(0.5, Math.abs(y(value) - y(0)))}
                        opacity={(item.muted ? 0.4 : 0.9) * (hover == null || hover === index ? 1 : 0.65)} />
                ))}
              </g>
            }
            const solidEnd = Math.min(item.dashedFrom ?? count, pAt ?? count)
            return (
              <g key={item.key}>
                <path d={path(item.values, 0, solidEnd, item.sparse)} fill="none" strokeWidth={item.compare ? 1.75 : 2} strokeLinejoin="round" strokeLinecap="round" style={{ stroke: item.color }} />
                {solidEnd < count && (
                  <path d={path(item.values, Math.max(solidEnd - 1, 0), count, item.sparse)} fill="none" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" strokeDasharray="5 4" style={{ stroke: item.color }} />
                )}
                {item.sparse && item.values.map((value, index) => (value == null || (nowAt != null && index <= nowAt) ? null : (
                  <circle key={index} cx={x(index)} cy={y(value)} r={3} strokeWidth={1.5} style={{ fill: 'var(--surface)', stroke: item.color }} />
                )))}
              </g>
            )
          })}
          {!bars && labelEnds.map((item) => (
            <circle key={item.key} cx={x(item.index)} cy={y(item.value)} r={4} strokeWidth={2} style={{ fill: item.color, stroke: 'var(--surface)' }} />
          ))}
          {hover != null && series.filter((item) => !bars || item.compare).map((item) => {
            const value = item.values[hover]
            return value == null ? null : <circle key={item.key} cx={x(hover)} cy={y(value)} r={4} strokeWidth={2} style={{ fill: item.color, stroke: 'var(--surface)' }} />
          })}
          {labelled.map((item) => (
            <text key={item.key} className="end-label" x={x(item.index) + 9} y={y(item.value) + 4}>{format(item.value)}</text>
          ))}
          <rect x={M.left} y={M.top} width={PW} height={PH} fill="transparent" onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setHover(null)} />
        </svg>
        {hover != null && (
          <div className="tooltip" style={x(hover) > W / 2 ? { right: `${((W - x(hover)) / W) * 100 + 2}%` } : { left: `${(x(hover) / W) * 100 + 2}%` }}>
            <div className="tooltip-title">{periodLabel(periods[hover], true)}{pAt != null && hover >= pAt ? ' · 잠정' : ''}{nowAt != null && hover > nowAt ? ' · 예측' : ''}</div>
            {series.map((item) => (
              <div className="tooltip-row" key={item.key}>
                <span className="line-key" style={{ borderColor: item.color }} />
                <strong>{item.values[hover] != null ? format(item.values[hover] as number) : '–'}</strong>
                <span>{item.name}</span>
              </div>
            ))}
            {range && range.lo[hover] != null && range.hi[hover] != null && (
              <div className="tooltip-row">
                <span className="box-key" style={{ background: 'var(--range)' }} />
                <strong>{format(range.lo[hover] as number)}~{format(range.hi[hover] as number)}</strong>
                <span>{range.name}</span>
              </div>
            )}
            {note && <div className="tooltip-note">{note}</div>}
          </div>
        )}
      </div>
      {table && (
        <details className="chart-table">
          <summary>표로 보기</summary>
          <div className="table-scroll">
            <table className="table">
              <caption className="sr-only">{label}</caption>
              <thead>
                <tr>
                  <th scope="col">시점</th>
                  {series.map((item) => <th scope="col" className="num" key={item.key}>{item.name}</th>)}
                  {range && <th scope="col" className="num">{range.name}</th>}
                </tr>
              </thead>
              <tbody>
                {periods.map((period, index) => ({ period, index })).reverse().map(({ period, index }) => (
                  <tr key={period}>
                    <th scope="row">{periodLabel(period, true)}{pAt != null && index >= pAt ? ' (잠정)' : ''}</th>
                    {series.map((item) => <td className="num" key={item.key}>{item.values[index] != null ? format(item.values[index] as number) : '–'}</td>)}
                    {range && <td className="num">{range.lo[index] != null && range.hi[index] != null ? `${format(range.lo[index] as number)}~${format(range.hi[index] as number)}` : '–'}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  )
}

/** 축 없는 작은 추세선. 옆의 숫자가 값을 말하고, 이 선은 모양만 보여 준다. */
export function Sparkline({ values, color = 'var(--series-1)', label }: { values: (number | null)[]; color?: string; label: string }) {
  const points = values.map((value, index) => ({ value, index })).filter((point): point is { value: number; index: number } => point.value != null)
  if (points.length < 2) return null
  const low = Math.min(...points.map((point) => point.value))
  const span = Math.max(...points.map((point) => point.value)) - low || 1
  const d = points.map((point, order) => `${order ? 'L' : 'M'}${((point.index / (values.length - 1)) * 196 + 2).toFixed(1)} ${(40 - ((point.value - low) / span) * 36).toFixed(1)}`).join('')
  return (
    <svg className="spark" viewBox="0 0 200 44" preserveAspectRatio="none" role="img" aria-label={label}>
      <path d={d} fill="none" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" style={{ stroke: color }} />
    </svg>
  )
}
