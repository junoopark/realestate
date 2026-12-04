import { useEffect, useRef, useState } from 'react'
import { signIn, useAuth } from '../lib/auth'
import { download, type ExportPayload } from '../lib/export'

const ICON = (
  <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
    <path d="M10 3v9m0 0l-3.5-3.5M10 12l3.5-3.5M4 15.5h12" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

/** 차트 오른쪽 위의 내려받기 버튼. 로그인한 사용자만 내려받는다(기존 KHMI 의 규칙). 로그인 전에는 안내와 로그인 버튼을 보여 준다. */
export function DownloadButton({ payload }: { payload: ExportPayload }) {
  const auth = useAuth()
  const [open, setOpen] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === 'Escape' : !box.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('click', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('click', close)
      document.removeEventListener('keydown', close)
    }
  }, [open])

  const run = async (format: 'xlsx' | 'csv') => {
    setMessage(null)
    try {
      await download(payload, format)
      setOpen(false)
    } catch {
      setMessage(format === 'xlsx' ? '엑셀 파일을 만들지 못했습니다. CSV 로 받아 보세요.' : '파일을 만들지 못했습니다.')
    }
  }

  return (
    <div className="download no-print" ref={box}>
      <button type="button" className="download-button" aria-haspopup="true" aria-expanded={open} aria-label={`${payload.title} 데이터 내려받기`} title="데이터 내려받기"
              onClick={(event) => { event.stopPropagation(); setOpen(!open) }}>
        {ICON}
      </button>
      {open && (
        <div className="download-menu" role="group" aria-label="내려받기">
          {auth.user ? (
            <>
              <p>화면에 보이는 기간·지역 그대로 저장합니다.</p>
              <div className="button-row">
                <button type="button" className="button small" onClick={() => run('xlsx')}>엑셀 (.xlsx)</button>
                <button type="button" className="button small" onClick={() => run('csv')}>CSV</button>
              </div>
            </>
          ) : (
            <>
              <p>로그인하면 이 차트의 데이터를 엑셀이나 CSV 로 내려받을 수 있습니다.</p>
              <button type="button" className="button small primary" disabled={auth.busy} onClick={() => void signIn()}>{auth.busy ? '로그인 중…' : 'Google 계정으로 로그인'}</button>
            </>
          )}
          {message && <p role="alert">{message}</p>}
        </div>
      )}
    </div>
  )
}
