import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

export type ChartSeries = { key: string; name: string; color: string; values: (number | null)[] }

const M = { top: 14, right: 52, bottom: 30, left: 40 }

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

/** 눈금을 1·2·5 단위의 깔끔한 수로 잡는다. */
function ticksFor(min: number, max: number): number[] {
  const span = max - min || 1
  const power = 10 ** Math.floor(Math.log10(span / 4))
  const step = [1, 2, 5, 10].map((unit) => unit * power).find((size) => span / size <= 5) ?? 10 * power
  const ticks: number[] = []
  for (let value = Math.floor(min / step) * step; value < max + step; value += step) ticks.push(Number(value.toFixed(6)))
  return ticks
}

const monthLabel = (period: string) => `${period.slice(2, 4)}.${period.slice(5, 7)}`
const monthLong = (period: string) => `${period.slice(0, 4)}년 ${Number(period.slice(5, 7))}월`

/** 같은 축을 쓰는 지수 계열의 꺾은선. 마우스·키보드로 달을 고르면 그 달의 모든 계열 값을 보여 준다. */
export function TrendChart({ periods, series, label }: { periods: string[]; series: ChartSeries[]; label: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const [plot, measured] = useWidth()
  const W = measured || 560
  const H = W < 420 ? 220 : 260
  const PLOT_W = W - M.left - M.right
  const PLOT_H = H - M.top - M.bottom
  const count = periods.length
  const all = series.flatMap((item) => item.values).filter((value): value is number => value !== null)
  if (count < 2 || all.length === 0) return null

  const ticks = ticksFor(Math.min(...all), Math.max(...all))
  const low = ticks[0]
  const high = ticks[ticks.length - 1]
  const x = (index: number) => M.left + (index / (count - 1)) * PLOT_W
  const y = (value: number) => M.top + (1 - (value - low) / (high - low)) * PLOT_H
  const path = (values: (number | null)[]) => {
    let drawing = false
    return values
      .map((value, index) => {
        if (value === null) {
          drawing = false
          return ''
        }
        const command = `${drawing ? 'L' : 'M'}${x(index).toFixed(1)} ${y(value).toFixed(1)}`
        drawing = true
        return command
      })
      .join('')
  }
  const ends = series.flatMap((item) => {
    const index = item.values.findLastIndex((value) => value !== null)
    return index < 0 ? [] : [{ ...item, index, value: item.values[index] as number }]
  })
  // 끝 값 라벨이 겹치면 쌓지 않는다: 이야기의 중심 계열(첫 번째)만 적고 나머지는 범례·툴팁·표에 맡긴다.
  const sorted = [...ends].sort((a, b) => y(a.value) - y(b.value))
  const crowded = sorted.some((item, index) => index > 0 && y(item.value) - y(sorted[index - 1].value) < 14)
  const labelled = crowded ? ends.slice(0, 1) : ends
  const xTicks = [...new Set([0, ...Array.from({ length: Math.floor((count - 1) / 6) }, (_, k) => (k + 1) * 6).filter((index) => count - 1 - index >= 3), count - 1])]

  const pick = (event: PointerEvent<SVGRectElement>) => {
    const box = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!box) return
    const position = ((event.clientX - box.left) / box.width) * W
    setHover(Math.max(0, Math.min(count - 1, Math.round(((position - M.left) / PLOT_W) * (count - 1)))))
  }
  const step = (event: KeyboardEvent<HTMLDivElement>) => {
    const current = hover ?? count - 1
    const next = { ArrowLeft: current - 1, ArrowRight: current + 1, Home: 0, End: count - 1 }[event.key]
    if (event.key === 'Escape') setHover(null)
    if (next === undefined) return
    event.preventDefault()
    setHover(Math.max(0, Math.min(count - 1, next)))
  }
  const summary = `${label}. ${monthLong(periods[0])}부터 ${monthLong(periods[count - 1])}까지. 최신값: ${ends.map((item) => `${item.name} ${item.value.toFixed(1)}`).join(', ')}.`

  return (
    <div className="chart">
      <ul className="legend">
        {series.map((item) => (
          <li key={item.key}>
            <span className="line-key" style={{ borderColor: item.color }} />
            {item.name}
          </li>
        ))}
      </ul>
      <div className="chart-plot" ref={plot} tabIndex={0} role="group" aria-label={`${summary} 왼쪽·오른쪽 화살표로 달을 옮깁니다.`}
           onKeyDown={step} onFocus={() => setHover((value) => value ?? count - 1)} onBlur={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={M.left} x2={W - M.right} y1={y(tick)} y2={y(tick)} stroke="var(--grid)" strokeWidth={1} />
              <text className="axis-text" x={M.left - 8} y={y(tick) + 4} textAnchor="end">{tick}</text>
            </g>
          ))}
          <line x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} stroke="var(--axis)" strokeWidth={1} />
          {xTicks.map((index) => (
            <text key={index} className="axis-text" x={x(index)} y={H - M.bottom + 18}
                  textAnchor={index === 0 ? 'start' : index === count - 1 ? 'end' : 'middle'}>{monthLabel(periods[index])}</text>
          ))}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={M.top} y2={H - M.bottom} stroke="var(--ink-3)" strokeWidth={1} />}
          {series.map((item) => (
            <path key={item.key} d={path(item.values)} fill="none" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" style={{ stroke: item.color }} />
          ))}
          {ends.map((item) => (
            <circle key={item.key} cx={x(item.index)} cy={y(item.value)} r={4} strokeWidth={2} style={{ fill: item.color, stroke: 'var(--surface)' }} />
          ))}
          {hover !== null && series.map((item) => {
            const value = item.values[hover]
            return value === null ? null : (
              <circle key={item.key} cx={x(hover)} cy={y(value)} r={4} strokeWidth={2} style={{ fill: item.color, stroke: 'var(--surface)' }} />
            )
          })}
          {labelled.map((item) => (
            <text key={item.key} className="end-label" x={x(item.index) + 9} y={y(item.value) + 4}>{item.value.toFixed(1)}</text>
          ))}
          <rect x={M.left} y={M.top} width={PLOT_W} height={PLOT_H} fill="transparent" onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setHover(null)} />
        </svg>
        {hover !== null && (
          <div className="tooltip" style={x(hover) > W / 2 ? { right: `${((W - x(hover)) / W) * 100 + 2}%` } : { left: `${(x(hover) / W) * 100 + 2}%` }}>
            <div className="tooltip-title">{monthLong(periods[hover])}</div>
            {series.map((item) => (
              <div className="tooltip-row" key={item.key}>
                <span className="line-key" style={{ borderColor: item.color }} />
                <strong>{item.values[hover]?.toFixed(1) ?? '—'}</strong>
                <span>{item.name}</span>
              </div>
            ))}
          </div>
        )}
      </div>
      <details className="chart-table">
        <summary>표로 보기</summary>
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">월</th>
                {series.map((item) => <th scope="col" className="num" key={item.key}>{item.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {periods.map((period, index) => (
                <tr key={period}>
                  <th scope="row">{monthLong(period)}</th>
                  {series.map((item) => <td className="num" key={item.key}>{item.values[index]?.toFixed(1) ?? '—'}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
}
