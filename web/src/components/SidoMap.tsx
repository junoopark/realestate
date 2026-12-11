import { useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import korea from '../data/korea-sido.json'
import type { LegendItem } from '../lib/scale'

type Shape = { name: string; code: string; d: string; cx: number; cy: number }
const SHAPES = korea.regions as Shape[]
// 큰 도만 지도 위에 이름을 적는다. 작은 광역시는 겹치므로 옆의 순위표와 말풍선으로 읽는다.
const LABELED = new Set(['경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'])

type Props = {
  /** 지역별 값. 없는 지역은 빈 칸으로 그린다. */
  values: Record<string, number | null | undefined>
  colorOf: (value: number, region: string) => string
  format: (value: number, region: string) => string
  /** 말풍선의 둘째 줄: 무엇의 값인지. */
  caption: string
  label: string
  selected?: string | null
  onSelect?: (region: string) => void
  legend?: LegendItem[]
}

/** 17개 시도 지도. 색은 값의 단계만 나타내고, 정확한 값은 말풍선과 옆의 표가 말한다. */
export function SidoMap({ values, colorOf, format, caption, label, selected, onSelect, legend }: Props) {
  const [tip, setTip] = useState<{ region: string; x: number; y: number } | null>(null)
  const box = useRef<HTMLDivElement>(null)

  const show = (region: string, event?: PointerEvent<SVGPathElement>, node?: SVGPathElement) => {
    const frame = box.current?.getBoundingClientRect()
    if (!frame) return
    // 말풍선이 지도 밖으로 나가지 않게 여기서 자리를 잡는다.
    const place = (x: number, y: number) => setTip({ region, x: Math.max(0, Math.min(x, frame.width - 150)), y: Math.max(0, y) })
    if (event) place(event.clientX - frame.left + 12, event.clientY - frame.top + 12)
    else if (node) {
      const shape = node.getBoundingClientRect()
      place(shape.right - frame.left + 6, shape.top - frame.top)
    }
  }
  const onKey = (event: KeyboardEvent<SVGPathElement>, region: string) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect?.(region)
    }
  }
  const value = tip ? values[tip.region] : null

  return (
    <div className="map" ref={box}>
      <svg viewBox={korea.viewBox} role="group" aria-label={label}>
        {SHAPES.map((shape) => {
          const v = values[shape.name]
          const has = v != null
          return (
            <path key={shape.code} d={shape.d} className={`map-region${has ? '' : ' is-empty'}${selected === shape.name ? ' is-on' : ''}`}
                  style={has ? { fill: colorOf(v, shape.name) } : undefined}
                  tabIndex={has ? 0 : -1} role={onSelect ? 'button' : 'img'} aria-pressed={onSelect ? selected === shape.name : undefined}
                  aria-label={`${shape.name} ${has ? format(v, shape.name) : '자료 없음'}`}
                  onClick={() => has && onSelect?.(shape.name)} onKeyDown={(event) => has && onKey(event, shape.name)}
                  onPointerMove={(event) => show(shape.name, event)} onPointerLeave={() => setTip(null)}
                  onFocus={(event) => show(shape.name, undefined, event.currentTarget)} onBlur={() => setTip(null)} />
          )
        })}
        {/* 고른 지역은 맨 위에 다시 그려 테두리가 이웃 지역에 가리지 않게 한다. */}
        {SHAPES.filter((shape) => shape.name === selected && values[shape.name] != null).map((shape) => (
          <path key={`on-${shape.code}`} d={shape.d} className="map-region is-on" style={{ fill: 'none', pointerEvents: 'none' }} />
        ))}
        {SHAPES.filter((shape) => LABELED.has(shape.name)).map((shape) => (
          <text key={`t-${shape.code}`} className="map-label" x={shape.cx} y={shape.cy + 3}>{shape.name}</text>
        ))}
      </svg>
      {tip && (
        <div className="tooltip" style={{ left: tip.x, top: tip.y }}>
          <div className="tooltip-title">{tip.region}</div>
          <div className="tooltip-row"><strong>{value != null ? format(value, tip.region) : '자료 없음'}</strong><span>{caption}</span></div>
        </div>
      )}
      {legend && legend.length > 0 && (
        <div className="map-legend" aria-hidden="true">
          {legend.map((item) => <span key={item.label}><i style={{ background: item.color }} />{item.label}</span>)}
        </div>
      )}
    </div>
  )
}

type RankProps = {
  values: Record<string, number | null | undefined>
  colorOf: (value: number, region: string) => string
  format: (value: number, region: string) => string
  selected?: string | null
  onSelect?: (region: string) => void
  label: string
  /** 값 뒤에 붙는 칸들 (예: 전망의 급등·급락 확률). 머리글과 칸마다의 내용 */
  extra?: { heads: string[]; cells: (region: string) => ReactNode[] }
}

/**
 * 지도 옆의 순위표: 값이 큰 순서의 막대. 지도의 색을 숫자로 읽는 자리다.
 * 막대 축은 실제 값의 범위(0 포함)에 맞춘다: 가장 낮은 값이 −1% 이고 가장 높은 값이 +4% 면 0 은 왼쪽에서 1/5 자리.
 * 음수가 없으면 0 이 왼쪽 끝, 양수가 없으면 오른쪽 끝이다.
 */
export function RankList({ values, colorOf, format, selected, onSelect, label, extra }: RankProps) {
  const rows = Object.entries(values).filter((entry): entry is [string, number] => entry[1] != null).sort((a, b) => b[1] - a[1])
  const low = Math.min(0, ...rows.map(([, value]) => value))
  const high = Math.max(0, ...rows.map(([, value]) => value))
  const span = high - low || 1
  const zero = (-low / span) * 100   // 0 의 자리(%)
  return (
    <ol className={`rank-list${extra ? ' has-extra' : ''}`} aria-label={label}>
      {extra && (
        <li className="rank-head" aria-hidden="true">
          <span /><span /><span /><span className="v">상승률</span>
          {extra.heads.map((head) => <span key={head} className="x">{head}</span>)}
        </li>
      )}
      {rows.map(([region, value], index) => {
        const width = (Math.abs(value) / span) * 100
        return (
          <li key={region}>
            <button type="button" className={`rank-row${selected === region ? ' is-on' : ''}`} aria-pressed={selected === region} onClick={() => onSelect?.(region)}>
              <span className="n">{index + 1}</span>
              <span>{region}</span>
              <span className="rank-bar" aria-hidden="true">
                <i style={{ background: colorOf(value, region), width: `${width}%`, ...(value >= 0 ? { left: `${zero}%` } : { right: `${100 - zero}%` }) }} />
                {low < 0 && high > 0 && <b className="rank-zero" style={{ left: `${zero}%` }} />}
              </span>
              <span className="v">{format(value, region)}</span>
              {extra?.cells(region).map((cell, column) => <span key={extra.heads[column]} className="x">{cell}</span>)}
            </button>
          </li>
        )
      })}
    </ol>
  )
}
