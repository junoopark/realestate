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
