// 부동산 데이터 › 지역 검토 보고서. 한 지역을 검토할 때 쓰는 초안(예: 투자 제안을 받은 지역): 지역 상황 · 정책 현황 · 주의할 점.
// 숫자·정책 현황·주의할 점은 서버 코드가 만들고, 맨 위 요약만 AI 가 쓴다(검증 후 제공). 숫자를 먼저 그리고 AI 요약은 준비되는 대로 바꾼다.
// 인쇄(PDF 저장)와 마크다운 복사로 다른 문서에 옮길 수 있다.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { ErrorBox, Loading } from '../components/States'
import { SIDO, fetchReport, fetchReportFacts, isSido, type Report } from '../lib/api'
import { dateDots, kstText, periodLabel, signed } from '../lib/format'
import { publishedOf } from '../lib/research'
import { useApi } from '../lib/useApi'

const KIND_CHIP: Record<string, string> = { tight: 'chip-tight', ease: 'chip-ease', supply: 'chip-supply', protect: 'chip-protect' }

/** 보고서를 다른 문서에 붙여 넣을 수 있는 마크다운으로 옮긴다. 화면에 있는 내용 그대로다. */
function toMarkdown(report: Report): string {
  const lines = [`# ${report.region} 지역 검토 보고서`, '', `기준: ${periodLabel(report.period, true)} · 작성: ${kstText(report.generated_at)} (KST) · KHMI (https://www.khmi.kr)`, '', '## 요약', '']
  report.summary.sentences.forEach((sentence) => lines.push(`- ${sentence.text}`))
  lines.push('', `> ${report.summary.source === 'llm' ? 'AI가 쓴 문장이며, 숫자를 사실 목록과 대조했습니다.' : '사실 목록을 그대로 옮긴 문장입니다.'}`, '', '## 1. 지역 상황')
  report.groups.forEach((group) => {
    lines.push('', `### ${group.title}`, '', '| 지표 | 기준 월 | 현재 | 1년 전 대비 | 순위 | 비고 |', '|---|---|---:|---:|---:|---|')
    group.rows.forEach((row) => lines.push(`| ${row.label} | ${row.period ?? ''} | ${row.now} | ${row.change} | ${row.rank && row.of ? `${row.rank}/${row.of}` : '–'} | ${row.flag ? `평소 범위 밖: ${row.flag}` : ''} |`))
  })
  const zone = report.policy.zone
  lines.push('', '## 2. 정책 현황', '', `- 규제지역 (${zone.as_of} 기준): ${zone.text}`)
  if (zone.items.length) lines.push(`- 지정된 곳: ${zone.items.map((item) => `${item.name}(${item.state})`).join(', ')}`)
  lines.push(`- 정책 기조 지수: ${report.policy.stance.now ?? '–'} (${report.policy.stance.label}) — ${report.policy.stance.note}`, '', '| 발표일 | 대책 | 방향 | 상태 | 이 지역 | 확인할 점 |', '|---|---|---|---|---|---|')
  report.policy.policies.forEach((policy) => lines.push(`| ${policy.date} | ${policy.name} | ${policy.direction} | ${policy.status} | ${policy.applies} | ${policy.checkpoint} |`))
  lines.push('', '## 3. 주의할 점', '')
  report.cautions.forEach((caution) => lines.push(`- **[${caution.level}] ${caution.title}** — ${caution.text}`))
  const shown = publishedOf(report.forecast)
  if (shown.length) {
    lines.push('', '## 참고: 월세 예측 (연구 모형 결과)', '')
    shown.forEach((entry) => lines.push(`- ${entry.h}개월 뒤(${periodLabel(entry.target_period, true)}) 월세통합가격지수 ${entry.point} (${signed(entry.change_pct)}, 80% 범위 ${entry.lo}~${entry.hi}), 현재 ${report.forecast?.now ?? '–'}. 확정된 전망이 아닙니다.`))
  }
  lines.push('', '## 근거와 출처', '')
  report.facts.forEach((fact) => lines.push(`- [${fact.id}] ${fact.text}`))
  lines.push('', ...report.notes.map((note) => `- ${note}`), '', `자료: ${[...new Set(report.sources.map((source) => source.source_name).filter(Boolean))].join(', ')}`)
  return lines.join('\n')
}

function Body({ report, waiting }: { report: Report; waiting: boolean }) {
  const [cited, setCited] = useState<string[]>([])
  const [copied, setCopied] = useState<string | null>(null)
  const zone = report.policy.zone
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(toMarkdown(report))
      setCopied('마크다운으로 복사했습니다. 문서에 붙여 넣으세요.')
    } catch {
      setCopied('복사하지 못했습니다. 브라우저의 인쇄 기능으로 저장해 주세요.')
    }
  }
  return (
    <article className="report stack">
      <div className="row no-print">
        <button type="button" className="button primary" onClick={() => window.print()}>인쇄 · PDF로 저장</button>
        <button type="button" className="button" onClick={() => void copy()}>마크다운으로 복사</button>
        <Link to={`/region?region=${encodeURIComponent(report.region)}`} className="button">지역별 동향으로</Link>
        <span className="note" role="status">{copied}</span>
      </div>

      <section className="card" aria-labelledby="sum-title">
        <div className="brief-head">
          <div>
            <h2 id="sum-title">{report.region} 요약</h2>
            <p className="card-sub">{periodLabel(report.period, true)} 기준 · 숫자는 코드가 계산하고 문장만 AI가 씁니다</p>
          </div>
          {waiting ? <span className="chip chip-plain">AI 요약을 쓰는 중…</span>
            : report.summary.source === 'llm' ? <span className="chip chip-ok">AI 작성 · 숫자 검증 통과{report.summary.attempts > 1 ? ' (한 번 다시 씀)' : ''}</span> : <span className="chip chip-warn">사실을 그대로 옮긴 문장</span>}
        </div>
        <ul className="sentences">
          {report.summary.sentences.map((sentence) => (
            <li key={sentence.text}>
              {sentence.text}
              {sentence.facts.map((id) => <button key={id} type="button" className="fact-ref no-print" aria-label={`근거 ${id} 보기`} onClick={() => { setCited(sentence.facts); document.getElementById('report-facts')?.setAttribute('open', '') }}>{id}</button>)}
            </li>
          ))}
        </ul>
        {!waiting && report.summary.note && <p className="brief-note">{report.summary.note}</p>}
      </section>

      <section className="card report-section" aria-labelledby="s1-title">
        <h2 id="s1-title">1. 지역 상황</h2>
        <p className="card-sub">현재 값, 1년 전 대비 변화, 17개 시도 중 순위. ‘평소 범위 밖’은 이 지역의 2016년 이후 값들과 견준 표시입니다.</p>
        {report.groups.map((group) => (
          <div key={group.id} style={{ marginTop: 16 }}>
            <h3>{group.title} <span className="note" style={{ fontWeight: 400 }}>· {group.question}</span></h3>
            <div className="table-scroll">
              <table className="table">
                <thead><tr><th scope="col">지표</th><th scope="col">기준 월</th><th scope="col" className="num">현재</th><th scope="col" className="num">1년 전 대비</th><th scope="col" className="num">순위</th><th scope="col">비고</th></tr></thead>
                <tbody>
                  {group.rows.map((row) => (
                    <tr key={row.key}>
                      <th scope="row">{row.label}</th>
                      <td className="period">{row.period?.replace('-', '.')}</td>
                      <td className="num">{row.now}</td>
                      <td className="num">{row.change}</td>
                      <td className="num">{row.rank && row.of ? `${row.rank}/${row.of}` : '–'}</td>
                      <td>{row.flag && <span className="chip chip-warn" style={{ whiteSpace: 'normal' }}>평소 범위 밖 · {row.flag}</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </section>

      <section className="card report-section" aria-labelledby="s2-title">
        <h2 id="s2-title">2. 정책 현황</h2>
        <div className="tiles">
          <div className="tile">
            <div className="tile-label">규제지역 · {dateDots(zone.as_of)} 기준</div>
            <div className="tile-value" style={{ fontSize: 16 }}>{zone.share == null ? '자료 없음' : zone.share <= 0 ? '없음' : zone.share >= 0.999 ? '시군구 전체' : `시군구의 ${Math.round(zone.share * 100)}%`}</div>
            <div className="tile-sub">{zone.text}</div>
          </div>
          <div className="tile">
            <div className="tile-label">정책 기조 지수 · 100 = 2016년 이후 평균</div>
            <div className="tile-value">{report.policy.stance.now ?? '–'} <small style={{ fontSize: 13 }}>{report.policy.stance.label}</small></div>
            <div className="tile-sub">{report.policy.stance.note} · 전국 공통</div>
          </div>
        </div>
        {zone.items.length > 0 && (
          <details className="fold" open>
            <summary>지정된 시군구 {zone.items.length}곳</summary>
            <div className="table-scroll">
              <table className="table">
                <thead><tr><th scope="col">시군구</th><th scope="col">지금 상태</th><th scope="col">가장 최근 지정일</th></tr></thead>
                <tbody>{zone.items.map((item) => <tr key={item.code}><th scope="row">{item.name}</th><td>{item.state}</td><td className="period">{dateDots(item.since)}</td></tr>)}</tbody>
              </table>
            </div>
            {zone.rules.length > 0 && <><h3>규제지역을 다룬 시행 중인 대책의 핵심</h3><ul className="prose">{zone.rules.map((rule) => <li key={rule}>{rule}</li>)}</ul></>}
          </details>
        )}
        <h3 style={{ marginTop: 16 }}>주요 대책과 이 지역</h3>
        <div className="table-scroll">
          <table className="table">
            <thead><tr><th scope="col">발표일</th><th scope="col">대책</th><th scope="col">상태</th><th scope="col">이 지역</th><th scope="col">확인할 점</th></tr></thead>
            <tbody>
              {report.policy.policies.map((policy) => (
                <tr key={policy.id}>
                  <td className="period">{dateDots(policy.date)}</td>
                  <th scope="row"><Link to={`/policy?id=${policy.id}`}>{policy.short}</Link> <span className={`chip ${KIND_CHIP[policy.kind] ?? 'chip-plain'}`}>{policy.direction}</span></th>
                  <td>{policy.status}</td>
                  <td>{policy.applies}</td>
                  <td>{policy.checkpoint}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note" style={{ marginTop: 8 }}>‘이 지역’ 칸은 대책의 이름·요약·핵심 내용에 적힌 범위 낱말(수도권, 규제지역)로만 판단했습니다. 적용 범위와 예외는 각 대책의 원문에서 확인해 주세요.</p>
        {report.policy.recent.length > 0 && (
          <>
            <h3 style={{ marginTop: 16 }}>최근 공식 발표</h3>
            <ul className="news-list">
              {report.policy.recent.map((item) => <li key={item.url}><span className="meta">{item.date} · {item.agency}</span><a href={item.url} target="_blank" rel="noreferrer">{item.title} ↗</a></li>)}
            </ul>
          </>
        )}
      </section>

      <section className="card report-section" aria-labelledby="s3-title">
        <h2 id="s3-title">3. 주의할 점</h2>
        <p className="card-sub">정해 둔 규칙으로 고른 항목입니다: 평소 범위를 벗어난 지표, 예측 경보, 규제지역, 최근 대책의 체크포인트, 자료의 범위.</p>
        <div style={{ marginTop: 8 }}>
          {report.cautions.map((caution) => (
            <div key={caution.title} className="caution">
              <span><span className={`chip ${caution.level === '주의' ? 'chip-tight' : 'chip-plain'}`}>{caution.level}</span></span>
              <div>
                <strong>{caution.title}</strong>
                <p>{caution.text} {caution.to && <Link to={caution.to} className="no-print">자세히 →</Link>}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 배포 순서에 따라 잠시 예전 서버(서비스 모형 모양)의 응답이 올 수 있다: horizons 가 있을 때만 그린다. */}
      {report.forecast?.horizons && (
        <section className="card report-section" aria-labelledby="fc-title">
          <h2 id="fc-title">참고: 아파트 월세 3·6개월 예측</h2>
          {report.forecast.horizons.map((entry) => (entry.published
            ? <p key={entry.h} className="prose" style={{ marginTop: 8 }}>연구 모형은 {entry.h}개월 뒤({periodLabel(entry.target_period, true)}) 월세통합가격지수를 {entry.point?.toFixed(1)}({signed(entry.change_pct)}, 80% 범위 {entry.lo?.toFixed(1)}~{entry.hi?.toFixed(1)})로 계산했습니다. 급등(+1% 이상) 확률은 {entry.p_up == null ? '–' : `${Math.round(entry.p_up * 100)}%`}입니다.</p>
            : <p key={entry.h} className="prose" style={{ marginTop: 8 }}>{entry.h}개월 예측은 공개하지 않습니다. {entry.reason}</p>))}
          <p className="prose" style={{ marginTop: 8 }}>모델 결과이며 확정된 전망이 아닙니다.</p>
          <p className="no-print" style={{ marginTop: 6 }}><Link to={`/forecast?region=${encodeURIComponent(report.region)}`} className="more">예측 지표에서 지난 성적 보기 →</Link></p>
        </section>
      )}

      <details className="card fold-card" id="report-facts">
        <summary>근거 숫자 {report.facts.length}개와 출처</summary>
        <div className="evidence" style={{ border: 0, padding: 0 }}>
          <ol>{report.facts.map((fact) => <li key={fact.id} className={cited.includes(fact.id) ? 'is-cited' : undefined}><b>{fact.id}</b><span>{fact.text}</span></li>)}</ol>
        </div>
        <ul className="table-note">{report.notes.map((note) => <li key={note}>{note}</li>)}</ul>
        <p className="stamp">
          <span>지표를 기관에서 받은 시각 <b>{kstText(report.data_fetched_at)}</b> (한국 시간)</span>
          <span>자료 {[...new Set(report.sources.map((source) => source.source_name).filter(Boolean))].join(' · ')}</span>
        </p>
      </details>
    </article>
  )
}

export function RegionReport() {
  const [params, setParams] = useSearchParams()
  const region = isSido(params.get('region')) ? (params.get('region') as string) : '서울'
  // 숫자(모델을 부르지 않는 응답)를 먼저 받아 그리고, AI 요약이 든 응답이 오면 바꾼다.
  const quick = useApi(`report-facts:${region}`, (signal) => fetchReportFacts(region, signal))
  const full = useApi(`report:${region}`, (signal) => fetchReport(region, signal))
  const ready = full.data?.region === region ? full.data : null
  const report = ready ?? (quick.data?.region === region ? quick.data : null)
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>지역 검토 보고서 <small>with AI</small></h1>
            <p>검토할 지역을 고르면 지역 상황, 정책 현황, 주의할 점을 한 장으로 정리합니다. 보고서 초안의 재료로 쓰고, 대상지 수준의 판단은 따로 확인해 주세요.</p>
          </div>
          <label className="field no-print"><span>지역</span>
            <select value={region} onChange={(event) => setParams({ region: event.target.value }, { replace: true })}>{SIDO.map((name) => <option key={name}>{name}</option>)}</select>
          </label>
        </div>
      </div>
      <SubNav of="data" />
      <div className="wrap section">
        {!report && quick.status === 'loading' && <div className="card"><Loading label="지표, 정책, 규제지역 자료를 모아 보고서를 만들고 있습니다…" lines={6} /></div>}
        {!report && quick.status === 'error' && <div className="card"><ErrorBox message={quick.message ?? ''} onRetry={() => { quick.reload(); full.reload() }} /></div>}
        {report && <Body key={report.region} report={report} waiting={!ready && full.status !== 'error'} />}
      </div>
    </>
  )
}
