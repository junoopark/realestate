// 부동산 데이터 › 지역 비교. 17개 시도를 같은 기준으로 견준다. 관점(월세 수익 · 거주 결정 · 공급·수요)을 고르면 그에 맞는 지표만 보여 준다.
// 숫자와 순위는 모두 서버가 계산한 값(/ai/regions/table)이다. 순위가 높다고 좋다는 뜻은 아니며, 어디를 고르라는 추천도 하지 않는다.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { ErrorBox, Loading } from '../components/States'
import { fetchRegionsTable, fetchResearchForecast, fetchZones, isSido, type RegionsTable, type TableColumn } from '../lib/api'
import { periodLabel, signed } from '../lib/format'
import { RESEARCH_HORIZONS, alertMark, horizonOf } from '../lib/research'
import { useApi } from '../lib/useApi'

type Extra = { key: string; label: string; note: string; period: string | null; values: Record<string, number | null>; display: Record<string, string> }
const MAX_PICK = 3

function Table({ table, extras, columns, picked, toggle }: { table: RegionsTable; extras: Extra[]; columns: string[]; picked: string[]; toggle: (region: string) => void }) {
  const [sort, setSort] = useState<{ key: string; down: boolean } | null>({ key: columns[0], down: true })
  const key = sort && (columns.includes(sort.key) || extras.some((extra) => extra.key === sort.key)) ? sort.key : null
  const shown = columns.map((column) => table.columns.find((item) => item.key === column)).filter((item): item is TableColumn => !!item)
  const valueOf = (region: string, column: string) => extras.find((extra) => extra.key === column)?.values[region] ?? table.rows.find((row) => row.region === region)?.values[column] ?? null
  const rows = !key || !sort ? table.rows : [...table.rows].sort((a, b) => {
    const left = valueOf(a.region, key)
    const right = valueOf(b.region, key)
    if (left == null || right == null) return left == null ? (right == null ? 0 : 1) : -1 // 값이 없는 지역은 아래로
    return sort.down ? right - left : left - right
  })
  const numbers = key ? rows.map((row) => valueOf(row.region, key)).filter((value): value is number => value != null) : []
  const maxAbs = Math.max(...numbers.map(Math.abs), 0) || 1
  const kind = shown.find((item) => item.key === key)?.kind
  const diverges = kind === 'pct' || kind === 'diff' || key === 'net_migration' || key?.startsWith('forecast') || numbers.some((value) => value < 0)
  const bar = (column: string, value: number | null | undefined) => {
    if (key !== column || value == null) return null
    const direction = diverges ? (value < 0 ? 'negative' : 'positive') : 'level'
    return <span className="data-bar-track" data-direction={direction} aria-hidden="true">
      <i style={{ width: `${(Math.abs(value) / maxAbs) * (diverges ? 50 : 100)}%` }} />
    </span>
  }
  const head = (column: string, label: string, title: string) => (
    <th key={column} scope="col" className="num" aria-sort={key === column ? (sort?.down ? 'descending' : 'ascending') : undefined}>
      <button type="button" className="sort" aria-pressed={key === column} title={title}
              onClick={() => setSort(key === column && !sort?.down ? null : { key: column, down: key !== column })}>
        {label}{key === column ? (sort?.down ? ' ▼' : ' ▲') : ''}
      </button>
    </th>
  )
  return (
    <div className="table-scroll">
      <table className="table compare-table">
        <caption className="sr-only">17개 시도 비교 표. 머리글을 누르면 내림차순, 오름차순, 기본 순서로 바뀝니다.</caption>
        <thead>
          <tr>
            <th scope="col">견주기</th>
            <th scope="col">지역</th>
            {shown.map((column) => head(column.key, column.label, `${column.note ?? column.label}${column.period ? ` · ${periodLabel(column.period, true)} 기준` : ''}`))}
            {extras.map((extra) => head(extra.key, extra.label, extra.note))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const on = picked.includes(row.region)
            return (
              <tr key={row.region} className={on ? 'is-on' : undefined}>
                <td><input type="checkbox" checked={on} disabled={!on && picked.length >= MAX_PICK} aria-label={`${row.region} 견주기에 넣기`} onChange={() => toggle(row.region)} /></td>
                <th scope="row"><Link to={`/region?region=${encodeURIComponent(row.region)}`}>{row.region}</Link></th>
                {shown.map((column) => {
                  const value = row.values[column.key]
                  return (
                    <td key={column.key} className="num" title={row.ranks[column.key] ? `17개 시도 중 ${row.ranks[column.key]}위 · ${row.periods[column.key] ?? ''}` : (row.periods[column.key] ?? '')}>
                      {bar(column.key, value)}
                      <span>{row.display[column.key]}</span>
                    </td>
                  )
                })}
                {extras.map((extra) => {
                  const value = extra.values[row.region]
                  return (
                    <td key={extra.key} className="num">
                      {bar(extra.key, value)}
                      <span>{extra.display[row.region] ?? '–'}</span>
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function RegionCompare() {
  const [params, setParams] = useSearchParams()
  const table = useApi('regions-table', () => fetchRegionsTable())
  const research = useApi('forecast-research', () => fetchResearchForecast())
  const zones = useApi('zones', () => fetchZones())
  const view = table.data?.views.find((item) => item.id === params.get('view')) ?? table.data?.views[0]
  // 고른 지역은 화면의 상태로 두고 주소에도 적는다. 주소만 보고 그리면 체크 표시가 한 박자 늦게 바뀐다(주소 갱신이 비동기라서).
  const [picked, setPicked] = useState<string[]>(() => (params.get('pick') ?? '').split(',').filter(isSido).slice(0, MAX_PICK))
  const update = (next: { view?: string; pick?: string[] }) => {
    const pick = next.pick ?? picked
    if (next.pick) setPicked(next.pick)
    setParams({ view: next.view ?? view?.id ?? 'rent', ...(pick.length ? { pick: pick.join(',') } : {}) }, { replace: true })
  }
  const toggle = (region: string) => update({ pick: picked.includes(region) ? picked.filter((name) => name !== region) : [...picked, region].slice(0, MAX_PICK) })

  // 예측과 규제지역은 다른 자료에서 온다. 받지 못해도 표는 그대로 보여 준다.
  const extras: Extra[] = []
  const data = research.data
  if (data && view?.id === 'rent') {
    for (const h of RESEARCH_HORIZONS) {
      const target = data.summary[String(h)]?.target_period ?? null
      const entries = data.regions.map((item) => [item.region, horizonOf(item, h)] as const)
      extras.push({
        key: `forecast${h}`, label: `월세 향후 ${h}개월 예측`, period: target,
        note: `${target ? periodLabel(target, true) : `향후 ${h}개월`}까지의 월세지수 예측 변화(▲▼ 급등·급락 경보). 정확도가 충분하지 않은 지역은 '미공개'입니다.`,
        values: Object.fromEntries(entries.map(([region, entry]) => [region, entry?.published ? (entry.change_pct ?? null) : null])),
        display: Object.fromEntries(entries.map(([region, entry]) => [region, entry?.published ? `${signed(entry.change_pct)}${alertMark(entry.alert)}` : '미공개'])),
      })
    }
  }
  if (zones.data && view?.id !== 'supply') {
    const shares = zones.data.shares.series
    extras.push({
      key: 'zone', label: '규제지역 비중', period: zones.data.as_of, note: `시도 안 시군구 가운데 규제지역(조정대상지역·투기과열지구·투기지역) 비율 · ${zones.data.as_of} 기준`,
      values: Object.fromEntries(Object.entries(shares).map(([region, series]) => [region, (series[series.length - 1] ?? 0) * 100])),
      display: Object.fromEntries(Object.entries(shares).map(([region, series]) => [region, series[series.length - 1] ? `${Math.round(series[series.length - 1] * 100)}%` : '없음'])),
    })
  }

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>지역 비교</h1>
            <p>17개 시도를 같은 기준으로 견줍니다. 보는 목적에 맞는 관점을 고르면 그에 맞는 지표만 나옵니다. 머리글을 누르면 그 지표로 정렬합니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="data" />
      <div className="wrap section stack">
        {table.status === 'loading' && <div className="card"><Loading label="17개 시도의 지표를 계산하고 있습니다…" lines={6} /></div>}
        {table.status === 'error' && <div className="card"><ErrorBox message={table.message ?? ''} onRetry={table.reload} /></div>}
        {table.data && view && (
          <>
            <div className="card">
              <div className="pill-row" role="group" aria-label="관점">
                {table.data.views.map((item) => <button key={item.id} type="button" className="pill" aria-pressed={item.id === view.id} onClick={() => update({ view: item.id })}>{item.label}</button>)}
              </div>
              <p className="card-sub" style={{ marginTop: 10 }}>{view.description}</p>
              <Table key={view.id} table={table.data} extras={extras} columns={view.columns} picked={picked} toggle={toggle} />
              <p className="stamp">
                <span>기준 <b>{table.data.period ? periodLabel(table.data.period, true) : ''}</b> (지표마다 다름 · 머리글에 마우스를 올리면 기준 월)</span>
                <span>자료 한국부동산원 · 통계청 · 국토교통부</span>
              </p>
            </div>
            {picked.length > 0 && (
              <div className="card">
                <h2>고른 지역 {picked.length}곳</h2>
                <div className="grid-auto" style={{ marginTop: 12 }}>
                  {picked.map((region) => {
                    const row = table.data?.rows.find((item) => item.region === region)
                    return (
                      <div key={region} className="tile">
                        <div className="tile-value">{region}</div>
                        <dl className="kv small" style={{ marginTop: 6 }}>
                          {view.columns.slice(0, 5).map((column) => {
                            const meta = table.data?.columns.find((item) => item.key === column)
                            return <div key={column} style={{ display: 'contents' }}><dt>{meta?.short}</dt><dd>{row?.display[column]}{row?.ranks[column] ? ` · ${row.ranks[column]}위` : ''}</dd></div>
                          })}
                        </dl>
                        <p className="row" style={{ marginTop: 8 }}>
                          <Link to={`/region?region=${encodeURIComponent(region)}`} className="button small">지역별 동향</Link>
                          <Link to={`/region/report?region=${encodeURIComponent(region)}`} className="button small">검토 보고서</Link>
                        </p>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
            <div className="grid-even">
              <section className="card prose">
                <h2>이 표를 읽는 방법</h2>
                <ul>{view.reading.map((line) => <li key={line}>{line}</li>)}</ul>
              </section>
              <section className="card prose">
                <h2>알아 둘 점</h2>
                <ul>
                  {table.data.notes.map((note) => <li key={note}>{note}</li>)}
                  <li>어느 지역이 낫다는 판단이나 추천은 하지 않습니다. 정책 조건은 <Link to="/policy">정책 기조와 대책</Link>에서, 평소와 다른 움직임은 <Link to="/signals">시장 특이점</Link>에서 확인할 수 있습니다.</li>
                </ul>
              </section>
            </div>
          </>
        )}
      </div>
    </>
  )
}
