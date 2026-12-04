// 이용 통계: 집계 숫자만 보여 준다. 계정·세션을 알아볼 수 있는 값은 서버가 응답하지 않는다.
// 기존 KHMI 의 이용 통계 화면(frontend/js/usage.js)을 옮겼다. 조회에 실패하면 0 으로 바꾸지 않고 실패를 알린다.
import { useState } from 'react'
import { SubNav } from '../components/Layout'
import { Empty, ErrorBox, Loading } from '../components/States'
import { fetchUsage, type UsageStats } from '../lib/api'
import { kstText } from '../lib/format'
import { useApi } from '../lib/useApi'

const DAYS = [7, 30, 90] as const
const KINDS = [
  ['indicator_view', '차트 열람', '차트가 화면에 2초 넘게 보인 횟수'],
  ['policy_view', '정책 상세', '정책 카드를 펼쳐 본 횟수'],
  ['policy_open', '원문 클릭', '공식 원문 링크를 누른 횟수'],
  ['download', '내려받기', '로그인한 사용자가 데이터를 저장한 횟수'],
] as const
const SCOPE: Record<string, string> = { nation: '전국', sido: '시도', gu: '서울 구', seoul: '서울', 'sido-map': '시도 지도' }
const number = (value: number | undefined) => (value ?? 0).toLocaleString('ko-KR')

function Bars({ rows }: { rows: { name: string; value: number; note: string }[] }) {
  const max = Math.max(...rows.map((row) => row.value), 1)
  return (
    <div className="bar-list">
      {rows.map((row) => (
        <div key={row.name} className="bar-item" title={row.note}>
          <span className="name">{row.name}</span>
          <span className="bar-track" aria-hidden="true"><i style={{ width: `${(row.value / max) * 100}%` }} /></span>
          <span className="num" style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{number(row.value)}</span>
        </div>
      ))}
    </div>
  )
}

function Stats({ data }: { data: UsageStats }) {
  const total = (kind: string) => (kind === 'download' ? data.totals.download : data.views.totals[kind])
  const days = [...new Set(data.views.daily.map((row) => row.day_kst))].sort().reverse().slice(0, 14)
  const at = (day: string, kind: string) => data.views.daily.find((row) => row.day_kst === day && row.event === kind)?.events ?? 0
  return (
    <>
      <div className="tiles">
        {KINDS.map(([kind, label, hint]) => (
          <div key={kind} className="tile">
            <div className="tile-label">{label}</div>
            <div className="tile-value">{number(total(kind)?.events)}</div>
            <div className="tile-sub">{kind === 'download' ? `사용자 ${number(total(kind)?.users)}명` : `방문 ${number(total(kind)?.sessions)}회`} · {hint}</div>
          </div>
        ))}
      </div>
      <p className="stamp"><span>{data.period.label}</span><span>확인 {kstText(data.checked_at)} (한국 시간)</span><span>익명 방문 {number(data.views.sessions)}회</span></p>

      <div className="section grid-even">
        <section className="card" aria-labelledby="top-indicators">
          <h2 id="top-indicators">많이 본 지표</h2>
          <p className="card-sub">차트 열람 횟수</p>
          {data.views.indicators.length ? <Bars rows={data.views.indicators.map((row) => ({ name: `${row.label} (${SCOPE[row.scope] ?? row.scope})`, value: row.views, note: `마지막 ${kstText(row.last_at)}` }))} />
            : <Empty message="이 기간에 기록된 차트 열람이 없습니다." />}
        </section>
        <section className="card" aria-labelledby="top-policies">
          <h2 id="top-policies">많이 본 정책</h2>
          <p className="card-sub">상세 열람 + 원문 클릭</p>
          {data.views.policies.length ? <Bars rows={data.views.policies.map((row) => ({ name: row.title, value: row.views + row.opens, note: `${row.agency} · 상세 ${row.views} · 원문 ${row.opens}` }))} />
            : <Empty message="이 기간에 기록된 정책 열람이 없습니다." />}
        </section>
        <section className="card" aria-labelledby="top-downloads">
          <h2 id="top-downloads">내려받은 자료</h2>
          <p className="card-sub">로그인한 사용자의 내려받기</p>
          {data.downloads.length ? <Bars rows={data.downloads.map((row) => ({ name: `${row.label} (${SCOPE[row.scope] ?? row.scope}, ${row.format})`, value: row.downloads, note: `사용자 ${row.users}명` }))} />
            : <Empty message="이 기간에 내려받은 자료가 없습니다." />}
        </section>
        <section className="card" aria-labelledby="daily">
          <h2 id="daily">날짜별 기록</h2>
          <p className="card-sub">최근 {days.length}일 (기록이 있는 날)</p>
          {days.length ? (
            <div className="table-scroll">
              <table className="table">
                <thead><tr><th scope="col">날짜</th><th scope="col" className="num">차트 열람</th><th scope="col" className="num">정책 상세</th><th scope="col" className="num">원문 클릭</th></tr></thead>
                <tbody>{days.map((day) => <tr key={day}><th scope="row">{day}</th><td className="num">{at(day, 'indicator_view')}</td><td className="num">{at(day, 'policy_view')}</td><td className="num">{at(day, 'policy_open')}</td></tr>)}</tbody>
              </table>
            </div>
          ) : <Empty message="이 기간에 기록이 없습니다." />}
        </section>
      </div>
      <section className="card prose section">
        <h2>무엇을 어떻게 세나</h2>
        <ul>{data.notes.map((note) => <li key={note}>{note}</li>)}</ul>
        <p className="note">전체 기간 로그인·내려받기 기록 {number(data.all_time.events)}건, 사용자 {number(data.all_time.users)}명{data.all_time.since ? ` (${data.all_time.since.slice(0, 10)}부터)` : ''}. 자료: {data.source}.</p>
      </section>
    </>
  )
}

export function Usage() {
  const [days, setDays] = useState<(typeof DAYS)[number]>(30)
  const usage = useApi(`usage:${days}`, (signal) => fetchUsage(days, signal))
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>이용 통계</h1>
            <p>어떤 지표와 정책을 많이 보는지 집계한 숫자입니다. 개인을 알아볼 수 있는 정보는 저장하지도, 보여 주지도 않습니다.</p>
          </div>
          <div className="seg" role="group" aria-label="기간">
            {DAYS.map((value) => <button key={value} type="button" aria-pressed={days === value} onClick={() => setDays(value)}>최근 {value}일</button>)}
          </div>
        </div>
      </div>
      <SubNav of="/about" />
      <div className="wrap section">
        {usage.status === 'loading' && <div className="card"><Loading label="이용 통계를 불러오고 있습니다…" lines={4} /></div>}
        {usage.status === 'error' && <div className="card"><ErrorBox message={usage.message ?? ''} onRetry={usage.reload} /></div>}
        {usage.data && (usage.data.available ? <div className={usage.refreshing ? 'refreshing' : undefined}><Stats data={usage.data} /></div>
          : <div className="card"><Empty message="지금은 이용 기록 저장소에 연결할 수 없습니다. 잠시 뒤 다시 확인해 주세요." /></div>)}
      </div>
    </>
  )
}
