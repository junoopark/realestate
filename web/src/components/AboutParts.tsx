// 사이트 소개(About)와 개발 기록(Notes)이 함께 쓰는 틀: 번호가 붙은 절, 글이 많은 표, 순서가 있는 단계, 여러 칸의 요점.
import type { ReactNode } from 'react'

/** 절 하나: 번호, 제목, 쉬운 말로 적은 한두 문장, 그 아래 카드들. */
export function Part({ id, no, title, lead, children }: { id: string; no: number; title: string; lead: ReactNode; children: ReactNode }) {
  return (
    <section className="about-part" id={id} aria-labelledby={`${id}-title`}>
      <div className="about-head">
        <span className="about-no" aria-hidden="true">{no}</span>
        <div>
          <h2 id={`${id}-title`}>{title}</h2>
          <p className="about-lead">{lead}</p>
        </div>
      </div>
      <div className="stack">{children}</div>
    </section>
  )
}

/** 글이 많은 표. 좁은 화면에서는 줄마다 한 덩어리로 쌓이고, 칸 이름이 칸 위에 붙는다. */
export function StackTable({ head, rows, widths }: { head: string[]; rows: ReactNode[][]; widths?: (string | undefined)[] }) {
  return (
    <table className="table stack-sm">
      <thead><tr>{head.map((label, index) => <th key={label} scope="col" style={widths?.[index] ? { width: widths[index] } : undefined}>{label}</th>)}</tr></thead>
      <tbody>
        {rows.map((row, rowIndex) => (
          <tr key={rowIndex}>
            {row.map((cell, index) => (index === 0
              ? <th key={index} scope="row">{cell}</th>
              : <td key={index} data-label={head.length > 2 ? head[index] : undefined}>{cell}</td>))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** 순서가 있는 단계. 넓은 화면에서는 옆으로, 좁은 화면에서는 아래로 놓인다. */
export function Flow({ steps }: { steps: [string, string][] }) {
  return <ol className="flow" data-cols={steps.length === 4 ? 4 : 3}>{steps.map(([title, text]) => <li key={title}><strong>{title}</strong><span>{text}</span></li>)}</ol>
}

/** 여러 칸의 요점. cols 를 주면 칸 수를 고정해(넓은 화면 cols, 중간 2, 좁은 화면 1) 마지막 줄에 한 칸만 남지 않게 한다. */
export function Points({ items, cols }: { items: string[][]; cols?: 2 | 3 }) {
  return (
    <div className={cols ? 'about-points fixed' : 'grid-auto about-points'} data-cols={cols}>
      {items.map(([title, text]) => <div key={title} className="point"><strong>{title}</strong><span>{text}</span></div>)}
    </div>
  )
}

/** 번호가 붙은 줄 목록: 번호 · 제목 · 설명. 개수와 화면 폭에 상관없이 줄이 가지런하다. */
export function Rows({ items }: { items: string[][] }) {
  return (
    <ol className="num-rows">
      {items.map(([title, text]) => <li key={title}><strong>{title}</strong><span>{text}</span></li>)}
    </ol>
  )
}

/** 서비스 구성도: 사이트 소개(전체 구조)와 개발 기록이 함께 쓴다. */
export function Architecture() {
  const steps: [string, string][] = [
    ['① 질문 분류', '권유 · 가격 전망 질문은 AI 없이 규칙으로 답'],
    ['② 근거 찾기', '청크 검색(pgvector) + 서버가 지표 계산'],
    ['③ 문장 쓰기', 'Gemini가 찾은 근거만 보고 작성'],
    ['④ 코드 검사', '숫자 · 근거 번호 · 금지 표현 대조'],
    ['⑤ 통과만 전송', '틀리면 1회 재작성, 또 틀리면 근거만'],
  ]
  return (
    <div className="arch table-scroll">
      <svg viewBox="0 84 980 424" role="img" style={{ minWidth: 720 }}
           aria-label="서비스 구성도. 브라우저가 Vercel의 React 화면을 열고, 화면은 같은 주소의 /api 로 Render의 FastAPI 서버를 부른다. 서버 안에서 AI는 다섯 단계로 답을 만든다: 질문 분류, 근거 찾기(pgvector 청크 검색과 지표 계산), Gemini 문장 작성, 코드 검사, 통과한 문장만 전송. 서버는 Supabase의 PostgreSQL을 읽고 쓰며, 공공 통계 Open API와 기관 보도자료를 수집한다. GitHub Actions가 수집과 예측을 시작한다.">
        <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="var(--ink-3)" /></marker></defs>
        <rect className="box" x="20" y="190" width="140" height="76" rx="10" /><text x="90" y="222" textAnchor="middle" fontSize="14" fontWeight="700">사용자 브라우저</text><text className="sub" x="90" y="242" textAnchor="middle">PC · 휴대전화</text>
        <rect className="box main" x="195" y="170" width="185" height="116" rx="10" /><text x="287" y="200" textAnchor="middle" fontSize="14" fontWeight="700">화면 · React</text>
        <text className="sub" x="287" y="220" textAnchor="middle">Vite · TypeScript</text><text className="sub" x="287" y="238" textAnchor="middle">Vercel (CDN · /api 전달·캐시)</text><text className="sub" x="287" y="256" textAnchor="middle">근거 번호 · 대체 문장 표시</text>
        <rect className="box main" x="410" y="100" width="350" height="300" rx="10" /><text x="585" y="126" textAnchor="middle" fontSize="14" fontWeight="700">서버 · FastAPI (Render)</text>
        <text className="sub" x="585" y="144" textAnchor="middle">숫자 계산 · 수집 · AI 처리 · Swagger (/api/docs)</text>
        <text x="426" y="170" fontSize="12" fontWeight="700">AI가 답을 만드는 순서 · KHMI에게 묻기</text>
        {steps.map(([head, body], index) => (
          <g key={head}>
            <rect className="box" x="426" y={180 + index * 38} width="318" height="32" rx="6" />
            <text x="438" y={201 + index * 38} fontSize="12" fontWeight="700">{head}</text>
            <text className="sub" x="528" y={201 + index * 38}>{body}</text>
          </g>
        ))}
        <rect className="box" x="810" y="150" width="155" height="70" rx="10" /><text x="887" y="176" textAnchor="middle" fontSize="13" fontWeight="700">Google Gemini</text>
        <text className="sub" x="887" y="194" textAnchor="middle">② 임베딩 · ③ 문장 작성</text><text className="sub" x="887" y="210" textAnchor="middle">키는 서버에만</text>
        <rect className="box main" x="810" y="250" width="155" height="120" rx="10" /><text x="887" y="276" textAnchor="middle" fontSize="13" fontWeight="700">DB · PostgreSQL</text>
        <text className="sub" x="887" y="294" textAnchor="middle">Supabase · 행 수준 보안</text><text className="sub" x="887" y="312" textAnchor="middle">지표 · 정책 · 검토 자료</text>
        <text className="sub" x="887" y="330" textAnchor="middle">pgvector 청크 (② 검색)</text><text className="sub" x="887" y="348" textAnchor="middle">검사 통과한 브리핑 문장</text>
        <rect className="box" x="410" y="440" width="300" height="60" rx="10" /><text x="560" y="464" textAnchor="middle" fontSize="13" fontWeight="700">공공 통계 Open API · 기관 발표</text>
        <text className="sub" x="560" y="484" textAnchor="middle">R-ONE · ECOS · KOSIS · 부처 보도자료</text>
        <rect className="box" x="740" y="440" width="225" height="60" rx="10" /><text x="852" y="464" textAnchor="middle" fontSize="13" fontWeight="700">GitHub Actions</text>
        <text className="sub" x="852" y="484" textAnchor="middle">지표 매일 · 정책 6시간 · 예측 매일</text>
        <path className="wire" d="M160 228H193" markerEnd="url(#arrow)" /><path className="wire" d="M380 228H408" markerEnd="url(#arrow)" /><text className="wire-label" x="394" y="220" textAnchor="middle">/api</text>
        <path className="wire" d="M760 185H808" markerEnd="url(#arrow)" markerStart="url(#arrow)" />
        <path className="wire" d="M760 310H808" markerEnd="url(#arrow)" markerStart="url(#arrow)" />
        <path className="wire" d="M540 400V438" markerEnd="url(#arrow)" /><text className="wire-label" x="532" y="424" textAnchor="end">수집</text>
        <path className="wire" d="M852 440V422H700V402" markerEnd="url(#arrow)" /><text className="wire-label" x="776" y="416" textAnchor="middle">시작 (관리자 토큰)</text>
      </svg>
    </div>
  )
}
