// 부동산 가격 동인: 연구 모형(E2)의 h개월 변화율을 동인별 기여(Shapley 값, %p)로 나눈 두 그림.
//  - DriverHistory: 한 시간축에 과거와 전망을 함께 그린다.
//      과거: 백테스트 결정월마다 그때 예측을 나눈 쌓은 막대(기준값 + 동인별 기여 = 예측)와 실제 변화율 선. 선과 막대 합의 차이 = 모형 밖 요인
//      전망: 최신 예측을 나눈 막대를 예측 대상 달에 그리고, 마지막 실제 달 뒤를 '전망' 구간으로 칠한다
//  - DriverOutlook: 최신 예측의 구성(기준값 → 동인별 기여 → 예측)
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { DriverBlock, DriverGroup } from '../lib/api'
import { BASE_FILL, BASE_NAME, driverColor, pp } from '../lib/drivers'
import { periodLabel } from '../lib/format'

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

function niceTicks(lo: number, hi: number, count = 5) {
  const span = hi - lo || 1
  const raw = span / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? 10 * mag
  const ticks: number[] = []
  for (let v = Math.floor(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(Math.round(v / step) * step)
  return ticks
}

const monthNo = (p: string) => Number(p.slice(0, 4)) * 12 + Number(p.slice(5, 7)) - 1
const monthOf = (n: number) => `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, '0')}`

type Segment = { key: string; name: string; color: string; value: number }
type Bar = { kind: 'past' | 'forecast'; period: string; decided: string; segments: (Segment & { from: number; to: number })[]
  pred: number | null; y: number | null; residual: number | null }

function stack(segments: Segment[]) {
  let up = 0
  let down = 0
  return segments.map((s) => {
    const from = s.value >= 0 ? up : down
    if (s.value >= 0) up += s.value
    else down += s.value
    return { ...s, from, to: from + s.value }
  })
}

const segments = (base: number | null, c: (id: string) => number | null | undefined, groups: DriverGroup[]): Segment[] => [
  { key: 'base', name: BASE_NAME, color: BASE_FILL, value: base ?? 0 },
  ...groups.map((g) => ({ key: g.id, name: g.name, color: driverColor(g.id), value: c(g.id) ?? 0 })),
]

const swatch = (key: string, color: string) => ({ background: key === 'base' ? BASE_FILL : color })

export function DriverHistory({ block, groups, h, label }: { block: DriverBlock; groups: DriverGroup[]; h: number; label: string }) {
  const [ref, width] = useWidth()
  const [hover, setHover] = useState<number | null>(null)
  const { past, forecast } = block
  const first = monthNo(past.target[0])
  const lastPast = monthNo(past.target[past.target.length - 1])
  const last = forecast ? Math.max(lastPast, monthNo(forecast.target)) : lastPast
  const n = last - first + 1
  // 시간축의 칸: 달마다 하나. 과거 막대 · 전망 막대 · 빈 칸(마지막 실제 달과 예측 대상 달 사이)
  const bars: (Bar | null)[] = Array.from({ length: n }, () => null)
  past.target.forEach((p, i) => {
    bars[monthNo(p) - first] = { kind: 'past', period: p, decided: past.t[i], pred: past.pred[i], y: past.y[i], residual: past.residual[i],
      segments: stack(segments(past.base[i], (id) => past.c[id]?.[i], groups)) }
  })
  if (forecast) {
    bars[monthNo(forecast.target) - first] = { kind: 'forecast', period: forecast.target, decided: forecast.t, pred: forecast.pred, y: null, residual: null,
      segments: stack(segments(forecast.base, (id) => forecast.c[id], groups)) }
  }
  const filled = bars.map((b, i) => (b ? i : -1)).filter((i) => i >= 0)

  const W = Math.max(width, 280)
  const H = W < 480 ? 250 : 320
  const M = { top: 22, right: 8, bottom: 26, left: 40 }
  const PW = W - M.left - M.right
  const PH = H - M.top - M.bottom
  const values = bars.flatMap((b) => (b ? [...b.segments.flatMap((s) => [s.from, s.to]), ...(b.y != null ? [b.y] : [])] : [])).concat([0])
  const ticks = niceTicks(Math.min(...values), Math.max(...values))
  const lo = ticks[0]
  const hi = ticks[ticks.length - 1]
  const y = (v: number) => M.top + ((hi - v) / (hi - lo || 1)) * PH
  const slot = PW / Math.max(n, 1)
  const x = (i: number) => M.left + slot * (i + 0.5)
  const barW = Math.max(2, slot * 0.72)
  const firstYear = bars.findIndex((_, i) => monthOf(first + i).endsWith('-01'))
  // 첫 달 라벨(예: 21.06)은 다음 해 라벨과 겹치면 뺀다
  const years = Array.from({ length: n }, (_, i) => ({ p: monthOf(first + i), i }))
    .filter(({ p, i }) => p.endsWith('-01') || (i === 0 && (firstYear < 0 || firstYear * slot > 44)))
  const line = bars.map((b, i) => (b?.y == null ? null : `${x(i)},${y(b.y)}`)).filter(Boolean).join(' L')
  const outlookFrom = forecast ? lastPast - first + 1 : null    // 전망 구간: 마지막 실제 달 다음 칸부터

  const nearest = (i: number) => filled.reduce((best, j) => (Math.abs(j - i) < Math.abs(best - i) ? j : best), filled[filled.length - 1])
  const pick = (event: PointerEvent<SVGRectElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    setHover(nearest(Math.floor(((event.clientX - box.left) / box.width) * n)))
  }
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = filled.indexOf(hover ?? filled[filled.length - 1])
    const next = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: filled.length - 1 }[event.key]
    if (event.key === 'Escape') setHover(null)
    if (next === undefined) return
    event.preventDefault()
    setHover(filled[Math.max(0, Math.min(filled.length - 1, next))])
  }
  const lp = past.target.length - 1
  const summary = `${label}. ${periodLabel(past.target[0], true)}부터 ${periodLabel(past.target[lp], true)}까지 과거 ${past.target.length}개 시점`
    + `${forecast ? `과 ${periodLabel(forecast.target, true)} 전망` : ''}. 마지막 실제 ${pp(past.y[lp])}%`
    + `${forecast ? `, 전망 ${pp(forecast.pred)}%` : ''}.`
  const tip = hover != null ? bars[hover] : null

  return (
    <div className="chart drv-chart">
      <ul className="legend">
        <li><span className="box-key" style={swatch('base', '')} />{BASE_NAME}</li>
        {groups.map((g) => <li key={g.id}><span className="box-key" style={swatch(g.id, driverColor(g.id))} />{g.name}</li>)}
        <li><span className="line-key" style={{ borderColor: 'var(--ink)' }} />실제 {h}개월 변화율</li>
        {forecast && <li><span className="line-key" style={{ borderColor: 'var(--ink)', background: 'var(--surface)', width: 8, height: 8, borderRadius: '50%', borderWidth: 2, borderStyle: 'solid' }} />전망 변화율</li>}
      </ul>
      <div className="chart-plot" ref={ref} tabIndex={0} role="group" aria-label={`${summary} 왼쪽·오른쪽 화살표로 시점을 옮깁니다.`}
           onKeyDown={move} onFocus={() => setHover((v) => v ?? filled[filled.length - 1])} onBlur={() => setHover(null)}>
        {width > 0 && (
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={summary}>
            {outlookFrom != null && (
              <g>
                <line x1={M.left + slot * outlookFrom} x2={M.left + slot * outlookFrom} y1={M.top - 14} y2={M.top + PH} stroke="var(--ink-3)" strokeWidth={1} strokeDasharray="3 3" />
                <text className="axis-text" x={M.left + slot * outlookFrom + 5} y={M.top - 6} textAnchor="start">전망 →</text>
              </g>
            )}
            {ticks.map((t) => (
              <g key={t}>
                <line x1={M.left} x2={W - M.right} y1={y(t)} y2={y(t)} stroke={t === 0 ? 'var(--axis)' : 'var(--grid)'} strokeWidth={1} />
                <text className="axis-text" x={M.left - 6} y={y(t) + 4} textAnchor="end">{t > 0 ? `+${t}` : t < 0 ? `−${Math.abs(t)}` : '0'}</text>
              </g>
            ))}
            <text className="axis-text" x={M.left - 6} y={M.top - 12} textAnchor="end">%</text>
            {years.map(({ p, i }) => (
              <text key={p} className="axis-text" x={x(i)} y={H - 8} textAnchor={i === 0 ? 'start' : 'middle'}>{i === 0 ? periodLabel(p) : p.slice(0, 4)}</text>
            ))}
            {hover != null && <rect x={x(hover) - slot / 2} y={M.top} width={slot} height={PH} fill="var(--band)" opacity={0.5} />}
            {bars.map((b, i) => {
              // 전망 막대는 빈 달들 사이에 하나라 넓게 그린다(오른쪽 끝을 넘지 않게)
              const bw = b?.kind === 'forecast' ? Math.min(Math.max(barW * 2.2, 10), slot * 2.6) : barW
              const cx = b?.kind === 'forecast' ? Math.min(x(i), W - M.right - bw / 2) : x(i)
              return !b ? null : (
              <g key={b.period} opacity={hover == null || hover === i ? 1 : 0.55}>
                {b.segments.map((s) => Math.abs(s.value) < 1e-9 ? null : (
                  <rect key={s.key} x={cx - bw / 2} width={bw} y={Math.min(y(s.from), y(s.to))} height={Math.max(0.5, Math.abs(y(s.to) - y(s.from)))}
                        style={{ fill: s.color }} stroke="var(--surface)" strokeWidth={bw > 5 ? 0.75 : 0} />
                ))}
              </g>
            )})}
            {line && <path d={`M${line}`} fill="none" stroke="var(--ink)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
            {forecast?.pred != null && (() => {
              const bw = Math.min(Math.max(barW * 2.2, 10), slot * 2.6)
              const cx = Math.min(x(monthNo(forecast.target) - first), W - M.right - bw / 2)
              return (
                <g>
                  <circle cx={cx} cy={y(forecast.pred)} r={4} strokeWidth={2} style={{ fill: 'var(--surface)', stroke: 'var(--ink)' }} />
                  <text className="end-label" x={cx - bw / 2 - 4} y={y(forecast.pred) + 4} textAnchor="end">{pp(forecast.pred)}%</text>
                </g>
              )
            })()}
            {tip?.y != null && hover != null && (
              <circle cx={x(hover)} cy={y(tip.y)} r={4} strokeWidth={2} style={{ fill: 'var(--ink)', stroke: 'var(--surface)' }} />
            )}
            <rect x={M.left} y={M.top} width={PW} height={PH} fill="transparent" onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setHover(null)} />
          </svg>
        )}
        {tip && hover != null && (
          <div className="tooltip drv-tip" style={W < 480 ? { left: 0, right: 0, maxWidth: 'none' } : x(hover) > W / 2 ? { right: `${W - x(hover) + 12}px` } : { left: `${x(hover) + 12}px` }}>
            <div className="tooltip-title">
              {periodLabel(tip.period, true)}까지 {h}개월 · {tip.kind === 'forecast' ? `전망(${periodLabel(tip.decided, true)} 초 기준)` : `${periodLabel(tip.decided, true)} 초 예측`}
            </div>
            {tip.kind === 'past' && <div className="tooltip-row"><span className="line-key" style={{ borderColor: 'var(--ink)' }} /><strong>{pp(tip.y)}</strong><span>실제 변화율(%)</span></div>}
            <div className="tooltip-row"><span className="box-key" style={{ background: 'transparent', border: '1px solid var(--ink-3)' }} /><strong>{pp(tip.pred)}</strong><span>{tip.kind === 'forecast' ? '전망' : '모형 예측'} = 아래의 합</span></div>
            {tip.segments.map((s) => (
              <div className="tooltip-row" key={s.key}><span className="box-key" style={swatch(s.key, s.color)} /><strong>{pp(s.value)}</strong><span>{s.name}</span></div>
            ))}
            {tip.kind === 'past' && <div className="tooltip-note">모형 밖 요인(실제 − 예측) {pp(tip.residual)}%p</div>}
          </div>
        )}
      </div>
    </div>
  )
}

/** 최신 예측의 구성: 기준값과 동인별 기여를 0 을 가운데 둔 가로 막대로, 마지막 줄이 예측. */
export function DriverOutlook({ forecast, groups }: { forecast: NonNullable<DriverBlock['forecast']>; groups: DriverGroup[] }) {
  const rows = [
    { key: 'base', name: BASE_NAME, color: BASE_FILL, value: forecast.base ?? 0 },
    ...groups.map((g) => ({ key: g.id, name: g.name, color: driverColor(g.id), value: forecast.c[g.id] ?? 0 })),
  ]
  const total = forecast.pred ?? rows.reduce((sum, r) => sum + r.value, 0)
  const maxAbs = Math.max(...rows.map((r) => Math.abs(r.value)), Math.abs(total), 0.01)
  const bar = (key: string, value: number, color: string) => {
    const width = (Math.abs(value) / maxAbs) * 50
    return <span className="drv-bar" aria-hidden="true"><i style={{ ...swatch(key, color), width: `${width}%`, ...(value >= 0 ? { left: '50%' } : { right: '50%' }) }} /><b /></span>
  }
  return (
    <ol className="drv-list" aria-label="예측 변화율의 구성(%p)">
      {rows.map((r) => (
        <li key={r.key} className={r.key === 'base' ? 'is-base' : undefined}>
          <span className="drv-name"><span className="box-key" style={swatch(r.key, r.color)} />{r.name}</span>
          {bar(r.key, r.value, r.color)}
          <span className="v">{pp(r.value)}</span>
        </li>
      ))}
      <li className="is-total">
        <span className="drv-name">예측 변화율</span>
        {bar('total', total, 'var(--ink)')}
        <span className="v">{pp(total)}%</span>
      </li>
    </ol>
  )
}
