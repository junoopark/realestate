// 부동산 정책 › 규제지역 지도. 조정대상지역·투기과열지구·투기지역과 토지거래허가구역(주택)이 언제 어디에 걸려 있었는지 본다.
// 자료는 팀이 정부·지자체 발표 24건으로 만든 변경 이력(/zones)이고, 지도 도형은 통계청 2018년 시군구 경계다.
// 지도의 색은 지정 종류(단계)를 나타내고, 같은 내용이 오른쪽의 지정 현황·지역별 이력과 아래 표에 글자로 있다.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { LineChart } from '../components/LineChart'
import { ErrorBox, Loading } from '../components/States'
import sigungu from '../data/sigungu.json'
import { fetchZones, type Zones as ZonesData } from '../lib/api'
import { dateDots, dateText } from '../lib/format'
import { useApi } from '../lib/useApi'

type Layer = 'reg' | 'ltp'
const SHAPES = sigungu.shapes as { code: string; name: string; d: string }[]
const SIGN_CHIP: Record<string, string> = { '+': 'chip-tight', '−': 'chip-ease', '-': 'chip-ease', '~': 'chip-plain' }
const COUNT_SERIES = [
  { key: 'adj', name: '조정대상지역', color: '#f4b183' }, { key: 'over', name: '투기과열지구', color: '#d9573b' },
  { key: 'spec', name: '투기지역', color: '#8f1f1f' }, { key: 'ltp_sigungu', name: '토지거래허가 (시군구 수)', color: 'var(--series-1)' },
] as const

function ZoneMap({ data, index, layer, wide, selected, onSelect }: { data: ZonesData; index: number; layer: Layer; wide: boolean; selected: string; onSelect: (code: string) => void }) {
  const [hover, setHover] = useState<string | null>(null)
  const event = data.events[index]
  const legend = data.state_legend[layer]
  const state = (code: string) => event[layer][data.codes.indexOf(code)] ?? '0'
  const fill = (code: string) => {
    const key = state(code)
    if (key === '0') return 'var(--band)'
    return legend[key]?.partial ? `url(#zone-${layer}-${key})` : (legend[key]?.color ?? 'var(--band)')
  }
  const label = (code: string) => `${data.names[code] ?? code}: ${legend[state(code)]?.label ?? '지정 없음'}`
  return (
    <div className="zone-map">
      <svg viewBox={wide ? sigungu.viewBox.all : sigungu.viewBox.capital} role="img"
           aria-label={`${dateText(event.date)} 기준 ${layer === 'reg' ? '규제지역' : '토지거래허가구역'} 지도. 조정대상지역 ${event.counts.adj}곳, 투기과열지구 ${event.counts.over}곳, 투기지역 ${event.counts.spec}곳. 지역별 상태는 오른쪽의 지역별 이력에서 확인할 수 있습니다.`}>
        <defs>
          {Object.entries(legend).filter(([, item]) => item.partial).map(([key, item]) => (
            <pattern key={key} id={`zone-${layer}-${key}`} width="26" height="26" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="26" height="26" fill={item.base ?? 'var(--band)'} /><rect width="11" height="26" fill={item.color} />
            </pattern>
          ))}
        </defs>
        {SHAPES.map((shape) => (
          <path key={shape.code} d={shape.d} className={`zone-shape${selected === shape.code ? ' is-on' : ''}`} style={{ fill: fill(shape.code) }}
                onClick={() => onSelect(shape.code)} onPointerEnter={() => setHover(shape.code)} onPointerLeave={() => setHover(null)}>
            <title>{label(shape.code)}</title>
          </path>
        ))}
        {SHAPES.filter((shape) => shape.code === selected).map((shape) => <path key="on" d={shape.d} className="zone-shape is-on" style={{ fill: 'none', pointerEvents: 'none' }} />)}
      </svg>
      <p className="heat-tip" role="status">{hover ? label(hover) : '지역을 누르면 오른쪽에 그 지역의 지정·해제 이력이 나옵니다.'}</p>
      <div className="map-legend" aria-hidden="true">
        {Object.entries(legend).filter(([key]) => key !== '0' && !legend[key].partial).reverse().map(([key, item]) => <span key={key}><i style={{ background: item.color }} />{item.label}</span>)}
        <span><i style={{ background: 'repeating-linear-gradient(45deg, #d9573b 0 3px, #f7d9d1 3px 6px)' }} />일부 지역만 (빗금)</span>
        <span><i style={{ background: 'var(--band)' }} />지정 없음</span>
      </div>
    </div>
  )
}

function Body({ data }: { data: ZonesData }) {
  const last = data.events.length - 1
  const [index, setIndex] = useState(last)
  const [layer, setLayer] = useState<Layer>('reg')
  const [wide, setWide] = useState(false)
  const [selected, setSelected] = useState('11230')
  const [playing, setPlaying] = useState(false)
  const event = data.events[index]

  // 재생: 1.3초마다 다음 변경일로 넘기고, 마지막에서 멈춘다.
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => {
      const next = Math.min(last, index + 1)
      setIndex(next)
      if (next >= last) setPlaying(false)
    }, 1300)
    return () => clearTimeout(timer)
  }, [playing, index, last])
  const go = (next: number) => {
    setPlaying(false)
    setIndex(Math.max(0, Math.min(last, next)))
  }
  const play = () => {
    if (playing) return setPlaying(false)
    setIndex(0)
    setPlaying(true)
  }

  const options = Object.keys(data.history).map((code) => ({ code, name: data.names[code] ?? code })).sort((a, b) => a.name.localeCompare(b.name, 'ko'))
  const at = data.codes.indexOf(selected)
  const now = [data.state_legend.reg[event.reg[at] ?? '0']?.label, event.ltp[at] && event.ltp[at] !== '0' ? data.state_legend.ltp[event.ltp[at]]?.label : null].filter(Boolean).join(' · ')
  const history = data.history[selected] ?? []

  // 규제지역 수 추이: 변경일마다 계단처럼 바뀐다.
  const months = (() => {
    const [startYear, endYear, endMonth] = [2016, Number(data.as_of.slice(0, 4)), Number(data.as_of.slice(5, 7))]
    return Array.from({ length: (endYear - startYear) * 12 + endMonth }, (_, k) => `${startYear + Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, '0')}`)
  })()
  const countAt = (month: string, key: (typeof COUNT_SERIES)[number]['key']) => {
    const found = [...data.events].reverse().find((item) => item.date.slice(0, 7) <= month)
    return found ? (found.counts[key] ?? 0) : 0
  }

  return (
    <>
      <section className="card" aria-label="날짜 고르기">
        <div className="zone-bar">
          <div className="button-row">
            <button type="button" className="button" onClick={() => go(index - 1)} disabled={index === 0} aria-label="이전 변경일">‹ 이전</button>
            <button type="button" className="button" onClick={() => go(index + 1)} disabled={index === last} aria-label="다음 변경일">다음 ›</button>
            <button type="button" className="button" aria-pressed={playing} onClick={play}>{playing ? '멈추기' : '처음부터 재생'}</button>
          </div>
          <div style={{ flex: '1 1 260px', minWidth: 0 }}>
            <p className="zone-date">{dateText(event.date)}</p>
            <p className="card-sub">{event.title}{event.announced !== event.date ? ` · 발표 ${dateText(event.announced)}` : ''}</p>
          </div>
          <p className="note">변경일 {index + 1} / {data.events.length}</p>
        </div>
        <label className="field" style={{ marginTop: 10 }}>
          <span>변경일 고르기 (효력이 생긴 날 기준)</span>
          <input type="range" min={0} max={last} step={1} value={index} onChange={(change) => go(Number(change.target.value))} aria-valuetext={`${dateText(event.date)} ${event.title}`} />
        </label>
        <div className="gauge-scale" aria-hidden="true"><span>{dateDots(data.events[0].date)} {data.events[0].title.split(':')[0]}</span><span>{dateDots(data.events[last].date)}</span></div>
      </section>

      <div className="grid-2">
        <section className="card" aria-label="지도">
          <div className="card-head">
            <div className="seg" role="group" aria-label="보는 규제">
              <button type="button" aria-pressed={layer === 'reg'} onClick={() => setLayer('reg')}>규제지역</button>
              <button type="button" aria-pressed={layer === 'ltp'} onClick={() => setLayer('ltp')}>토지거래허가(주택)</button>
            </div>
            <div className="seg" role="group" aria-label="지도 범위">
              <button type="button" aria-pressed={!wide} onClick={() => setWide(false)}>수도권</button>
              <button type="button" aria-pressed={wide} onClick={() => setWide(true)}>전국</button>
            </div>
          </div>
          <ZoneMap data={data} index={index} layer={layer} wide={wide} selected={selected} onSelect={setSelected} />
        </section>

        <div className="stack">
          <section className="card" aria-labelledby="count-title">
            <h2 id="count-title">이날 기준 지정 현황</h2>
            <div className="count-grid" style={{ marginTop: 10 }}>
              <div className="tile"><div className="tile-label">조정대상지역</div><div className="tile-value">{event.counts.adj}<small style={{ fontSize: 13 }}> 곳</small></div></div>
              <div className="tile"><div className="tile-label">투기과열지구</div><div className="tile-value">{event.counts.over}<small style={{ fontSize: 13 }}> 곳</small></div></div>
              <div className="tile"><div className="tile-label">투기지역</div><div className="tile-value">{event.counts.spec}<small style={{ fontSize: 13 }}> 곳</small></div></div>
              <div className="tile"><div className="tile-label">토지거래허가(주택)</div><div className="tile-value">{event.counts.ltp_sigungu ?? event.counts.ltp}<small style={{ fontSize: 13 }}> 시군구</small></div></div>
            </div>
            <h3 style={{ marginTop: 14 }}>이날 바뀐 것</h3>
            <ul className="change-list">
              {event.changes.map((change) => (
                <li key={change.head + change.body}><b className={`chip ${SIGN_CHIP[change.sign] ?? 'chip-plain'}`} aria-hidden="true">{change.sign}</b><span><strong>{change.head}</strong><br />{change.body}</span></li>
              ))}
            </ul>
            <p className="note" style={{ marginTop: 10 }}>근거: <a href={event.url} target="_blank" rel="noreferrer">{event.source} ↗</a> <span className={`chip ${event.official ? 'chip-ok' : 'chip-warn'}`}>{event.official ? '공식 발표' : '언론 보도로 확인'}</span></p>
            <h3 style={{ marginTop: 14 }}>시도별 규제지역 비중</h3>
            <div className="share-list" style={{ marginTop: 6 }}>
              {event.sido.length ? event.sido.map(([name, share]) => (
                <div key={name} className="share-row"><span>{name}</span><span className="bar-track" aria-hidden="true"><i style={{ width: `${share * 100}%`, background: '#d9573b' }} /></span><span style={{ textAlign: 'right' }}>{Math.round(share * 100)}%</span></div>
              )) : <p className="note">규제지역이 있는 시도가 없습니다.</p>}
            </div>
          </section>

          <section className="card" aria-labelledby="region-title">
            <h2 id="region-title">지역별 이력</h2>
            <label className="field" style={{ marginTop: 10 }}>
              <span>지역 고르기 (한 번이라도 지정된 곳 {options.length}곳)</span>
              <select value={data.history[selected] ? selected : ''} onChange={(change) => setSelected(change.target.value)}>
                {!data.history[selected] && <option value="">{data.names[selected] ?? '지역'} (지정된 적 없음)</option>}
                {options.map((option) => <option key={option.code} value={option.code}>{option.name}</option>)}
              </select>
            </label>
            <p style={{ marginTop: 10 }}><strong>{data.names[selected]}</strong> · {dateDots(event.date)} 기준 {now || '규제지역 아님'}</p>
            {history.length ? (
              <ol className="timeline" style={{ marginTop: 8, fontSize: 13 }}>
                {history.map((row) => <li key={row.date + row.zone + row.action} style={{ gridTemplateColumns: '84px minmax(0, 1fr)' }}><time style={{ paddingTop: 0 }}>{dateDots(row.date)}</time><span>{row.zone} <span className={`chip ${row.action === '지정' ? 'chip-tight' : 'chip-ease'}`}>{row.action}</span></span></li>)}
              </ol>
            ) : <p className="note" style={{ marginTop: 8 }}>2016년 11월 이후 지정된 적이 없습니다.</p>}
          </section>
        </div>
      </div>

      <section className="card" aria-labelledby="trend-title">
        <h2 id="trend-title">규제지역 수 추이</h2>
        <p className="card-sub">발표에 적힌 ‘곳’ 수 기준 · 세로선이 지금 고른 날짜</p>
        <LineChart periods={months} stepped height={250} format={(value) => String(Math.round(value))} label="규제지역 수 추이"
                   series={COUNT_SERIES.map((item) => ({ key: item.key, name: item.name, color: item.color, values: months.map((month) => countAt(month, item.key)) }))}
                   events={[{ index: Math.max(0, months.indexOf(event.date.slice(0, 7))) }]} />
      </section>

      <section className="card prose">
        <h2>자료와 한계</h2>
        <ul>
          {data.notes.map((note) => <li key={note}>{note}</li>)}
          <li>전국 공통의 대출·세금 규칙은 <Link to="/policy">정책 기조 지수</Link>에서, 지역별 지정은 이 지도에서 따로 봅니다.</li>
        </ul>
        <p className="note">지도: {sigungu.source}</p>
      </section>
    </>
  )
}

export function Zones() {
  const zones = useApi('zones', () => fetchZones())
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>시기별 규제지역 지도</h1>
            <p>투기지역·투기과열지구·조정대상지역과 토지거래허가구역(주택)이 언제, 어디에 걸려 있었는지 봅니다. 날짜는 효력이 생긴 날 기준입니다.</p>
          </div>
          <Link to="/policy" className="button">← 정책 기조와 대책으로</Link>
        </div>
      </div>
      <SubNav of="policy" />
      <div className="wrap section stack">
        {zones.status === 'loading' && <div className="card"><Loading label="규제지역 변경 이력을 불러오고 있습니다…" lines={5} /></div>}
        {zones.status === 'error' && <div className="card"><ErrorBox message={zones.message ?? ''} onRetry={zones.reload} /></div>}
        {zones.data && <Body data={zones.data} />}
      </div>
    </>
  )
}
