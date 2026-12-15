// 부동산 정책 › KHMI에게 묻기 (AI 챗봇). 검토한 정책 자료에서 근거를 찾아(RAG) 답하고, 답의 숫자와 근거 번호를 대조한 뒤 보여 준다.
// 답하지 않는 경우도 화면의 상태로 다룬다: 자료에 없음 · 사라·팔라는 질문 · 가격 전망 질문(예측 모델 결과만) · 검사를 통과하지 못해 근거만.
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { ApiError, askQuestion, type AskResult, type AskSource } from '../lib/api'
import { dateText } from '../lib/format'

const SUGGESTED = [
  '서울에서 집 살 때 대출은 얼마까지 돼?',
  '전세사기 피해자 지원은 어떻게 돼?',
  '8·13 대책 내용이 뭐야?',
  '계약갱신청구권은 언제 시행됐어?',
  '서울 월세는 요즘 어떻고 관련 정책은 뭐가 있어?',
  '서울 월세 앞으로 오를까?',
  '지금 서울에서 집 사도 될까?',
]
const KIND_LABEL: Record<string, string> = { policy: '주요 정책', brief: '새 발표 · 원문 발췌', ledger: '정책 기조와 대책', zone: '규제지역 이력', history: '정책 연혁', era: '시기 구분', term: '용어', guide: '절차·지표', indicator: '지표(서버 계산)', forecast: '예측' }
const MAX_LENGTH = 300

type Turn = { id: number; question: string; status: 'loading' | 'done' | 'error' | 'stopped'; result?: AskResult; message?: string }

function SourceItem({ source, highlighted }: { source: AskSource; highlighted: boolean }) {
  const meta = [KIND_LABEL[source.kind] ?? source.kind, source.agency, dateText(source.published_at) || null].filter(Boolean).join(' · ')
  return (
    <li className={highlighted ? 'source is-cited' : 'source'}>
      <b>{source.n}</b>
      <div>
        <div className="source-title">{source.title}</div>
        <div className="source-meta">{meta}</div>
        <details>
          <summary>근거 글 보기</summary>
          <p className="source-text">{source.excerpt}</p>
        </details>
        <div className="source-links">
          {source.url && <a href={source.url} target="_blank" rel="noreferrer">{source.source_name ?? '공식 원문'} ↗</a>}
          {source.link && <Link to={source.link}>{source.kind === 'forecast' ? '예측 지표에서 보기 →' : source.link.startsWith('/dashboard') ? '부동산 데이터에서 보기 →' : '이 지역의 동향 보기 →'}</Link>}
        </div>
      </div>
    </li>
  )
}

function Answer({ result }: { result: AskResult }) {
  const [picked, setPicked] = useState<number[]>([])
  const cited = result.sources.filter((source) => source.cited)
  const others = result.sources.filter((source) => !source.cited)
  const answered = result.kind === 'answer'

  return (
    <div className="answer">
      <div className="answer-head">
        {answered && <span className="chip chip-plain">AI 답변</span>}
        {result.kind === 'no_evidence' && <span className="chip chip-plain">자료에서 찾지 못함</span>}
        {result.kind === 'advice' && <span className="chip chip-warn">판단은 드리지 않습니다</span>}
        {result.kind === 'forecast' && <span className="chip chip-plain">예측 결과</span>}
        {result.kind === 'sources_only' && <span className="chip chip-plain">근거 자료만 보여 드립니다</span>}
        {result.followed && <span className="note">앞 질문 “{result.followed}”에 이어서 읽었습니다</span>}
      </div>

      {result.note && <p className={result.kind === 'no_evidence' ? 'answer-empty' : 'brief-note'}>{result.note}</p>}

      {result.sentences.length > 0 && (
        <>
          <ul className="sentences">
            {result.sentences.map((sentence) => (
              <li key={sentence.text}>
                {sentence.text}
                {sentence.sources.map((n) => <button key={n} type="button" className="fact-ref" aria-label={`근거 ${n} 보기`} onClick={() => setPicked(sentence.sources)}>{n}</button>)}
              </li>
            ))}
          </ul>
        </>
      )}

      {result.links.length > 0 && (
        <div className="answer-links">
          {result.links.map((link) => <Link key={link.to + link.label} to={link.to} className="button">{link.label}</Link>)}
        </div>
      )}

      {cited.length > 0 && (
        <section className="sources" aria-label="답의 근거">
          <h3>근거 {cited.length}건</h3>
          <ol>{cited.map((source) => <SourceItem key={source.n} source={source} highlighted={picked.includes(source.n)} />)}</ol>
        </section>
      )}
      {others.length > 0 && (
        <details className="sources" open={result.kind === 'sources_only'}>
          <summary>{answered ? `함께 찾았지만 답에 쓰지 않은 자료 ${others.length}건` : `찾은 자료 ${others.length}건`}</summary>
          <ol>{others.map((source) => <SourceItem key={source.n} source={source} highlighted={false} />)}</ol>
        </details>
      )}

      {answered && (
        <p className="brief-meta">
          AI가 정책 자료를 근거로 쓴 답입니다. 틀릴 수 있으니 번호를 눌러 근거를 확인해 주세요.
        </p>
      )}
    </div>
  )
}

export function Ask() {
  const [params, setParams] = useSearchParams()
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const running = useRef<AbortController | null>(null)
  const counter = useRef(0)
  const last = useRef<HTMLLIElement>(null)
  const field = useRef<HTMLTextAreaElement>(null)
  const busy = turns.some((turn) => turn.status === 'loading')

  const send = (text: string) => {
    const question = text.replace(/\s+/g, ' ').trim()
    if (question.length < 2 || running.current) return
    const id = ++counter.current
    // 바로 앞 질문(답이 온 것만)을 함께 보낸다. 이어지는 질문인지는 서버가 좁게 판단한다.
    const previous = [...turns].reverse().find((turn) => turn.status === 'done')?.question
    const controller = new AbortController()
    running.current = controller
    setInput('')
    setTurns((list) => [...list, { id, question, status: 'loading' }])
    const settle = (patch: Partial<Turn>) => {
      if (running.current === controller) running.current = null
      setTurns((list) => list.map((turn) => (turn.id === id ? { ...turn, ...patch } : turn)))
    }
    askQuestion(question, controller.signal, previous).then(
      (result) => settle({ status: 'done', result }),
      (error: unknown) => {
        if (controller.signal.aborted) settle({ status: 'stopped' })
        else settle({ status: 'error', message: error instanceof ApiError ? error.message : '알 수 없는 오류가 났습니다.' })
      },
    )
  }

  // 홈·정책 화면에서 넘어온 질문(?q=)은 한 번만 보낸다. 개발 모드(StrictMode)는 이 효과를 두 번 실행하므로 ref 로 막는다.
  // 화면을 떠날 때 요청을 취소하지 않는다: 개발 모드의 가짜 '떠남'이 방금 보낸 질문을 취소해 버리기 때문이다.
  // 떠난 뒤 도착한 답은 그냥 버려진다.
  const opened = useRef(false)
  useEffect(() => {
    const asked = params.get('q')
    if (!asked || opened.current) return
    opened.current = true
    setParams({}, { replace: true })
    send(asked.slice(0, MAX_LENGTH))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    last.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [turns.length])

  // 질문 칸은 한 줄로 시작해 글이 늘면 함께 커진다 (높이의 상한은 CSS 의 max-height).
  useEffect(() => {
    const box = field.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${box.scrollHeight}px`
  }, [input])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    send(input)
  }
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      send(input)
    }
  }

  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>KHMI에게 묻기 <small>with AI</small></h1>
            <p>부동산 정책·지표·용어를 물으면 공식 자료를 근거로 답합니다. 근거 번호를 누르면 원문을 확인할 수 있고, 사고팔지에 대한 판단은 하지 않습니다.</p>
          </div>
        </div>
      </div>
      <SubNav of="policy" />
      <div className="wrap section chat">
        {turns.length === 0 && (
          <section className="card" aria-labelledby="suggested-title">
            <h2 id="suggested-title">이런 것을 물어볼 수 있습니다</h2>
            <p className="card-sub">답할 수 있는 것: 2016년 이후 주요 주택정책, 최근 발표한 정책, 거래 절차와 용어, 지역 지표</p>
            <p className="card-sub">답하지 않는 것: 세율·청약 가점·법인 규정 같은 세부 규칙, 사고팔지에 대한 판단, 가격 단정</p>
            <div className="suggested">
              {SUGGESTED.map((question) => <button key={question} type="button" className="button" onClick={() => send(question)}>{question}</button>)}
            </div>
          </section>
        )}

        <ol className="turns" aria-live="polite">
          {turns.map((turn, index) => (
            <li key={turn.id} ref={index === turns.length - 1 ? last : undefined}>
              <p className="question"><span className="sr-only">질문: </span>{turn.question}</p>
              <div className="card">
                {turn.status === 'loading' && (
                  <div className="state" role="status">
                    <p className="state-label">자료를 찾고 답을 쓰는 중입니다…</p>
                    <div className="skeleton" aria-hidden="true"><span style={{ width: '92%' }} /><span style={{ width: '78%' }} /><span style={{ width: '60%' }} /></div>
                    <button type="button" className="button" onClick={() => running.current?.abort()}>멈추기</button>
                  </div>
                )}
                {turn.status === 'stopped' && <p className="state-label">답변을 멈췄습니다.</p>}
                {turn.status === 'error' && (
                  <div className="state state-error" role="alert">
                    <p className="state-title">답을 받지 못했습니다</p>
                    <p className="state-label">{turn.message}</p>
                    <button type="button" className="button" disabled={busy} onClick={() => send(turn.question)}>다시 질문</button>
                  </div>
                )}
                {turn.status === 'done' && turn.result && <Answer result={turn.result} />}
              </div>
            </li>
          ))}
        </ol>

        {/* 홈의 질문창(.ask-form)과 이름이 겹쳐 그 모양(높이 42px 알약)을 물려받던 것을 따로 떼었다 */}
        <div className="composer">
          <form className="composer-box" onSubmit={submit}>
            <label htmlFor="question" className="sr-only">질문</label>
            <textarea ref={field} id="question" rows={1} maxLength={MAX_LENGTH} value={input} placeholder="궁금한 정책을 물어보세요" enterKeyHint="send"
                      onChange={(event) => setInput(event.target.value)} onKeyDown={onKey} />
            <span className="composer-count" aria-hidden="true">{input.length > MAX_LENGTH - 100 ? `${input.length}/${MAX_LENGTH}` : ''}</span>
            <button type="submit" className="composer-send" aria-label={busy ? '답하는 중' : '보내기'} title={busy ? '답하는 중' : '보내기'} disabled={busy || input.trim().length < 2}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
            </button>
          </form>
          <p className="composer-hint">Enter 보내기 · Shift+Enter 줄바꿈</p>
        </div>
        <p className="ask-note">
          질문은 답을 만들기 위해 Google Gemini로 보내집니다. 주민등록번호·계좌번호 같은 개인정보는 입력하지 마세요. 질문은 데이터베이스에 저장하지 않으며, 이 화면의 대화는 새로 고치면 사라집니다.
          {turns.length > 0 && !busy && <> <button type="button" className="text-button" onClick={() => setTurns([])}>대화 지우기</button></>}
        </p>
      </div>
    </>
  )
}
