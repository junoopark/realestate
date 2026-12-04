import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { clearAuthNotice, clearReturnTo, displayName, signIn, signOut, startAuth, useAuth } from '../lib/auth'

const G_ICON = (
  <svg viewBox="0 0 18 18" aria-hidden="true">
    <path fill="#4285F4" d="M17.6 9.2c0-.6-.1-1.2-.2-1.7H9v3.3h4.8a4.1 4.1 0 0 1-1.8 2.7v2.2h2.9c1.7-1.6 2.7-3.9 2.7-6.5z" />
    <path fill="#34A853" d="M9 18c2.4 0 4.5-.8 5.9-2.2l-2.9-2.2c-.8.5-1.8.9-3 .9-2.3 0-4.3-1.6-5-3.7H1v2.3A9 9 0 0 0 9 18z" />
    <path fill="#FBBC05" d="M4 10.8a5.4 5.4 0 0 1 0-3.5V5H1a9 9 0 0 0 0 8.1l3-2.3z" />
    <path fill="#EA4335" d="M9 3.6c1.3 0 2.5.5 3.4 1.3l2.6-2.6A9 9 0 0 0 1 5l3 2.3c.7-2.1 2.7-3.7 5-3.7z" />
  </svg>
)

/** 머리띠의 로그인 버튼 / 계정 메뉴. 로그인은 데이터 내려받기에만 쓴다. */
export function AuthSlot() {
  const auth = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [broken, setBroken] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  // 첫 화면을 그린 뒤에 로그인 상태를 확인한다 (Supabase 라이브러리를 그때 받는다).
  useEffect(() => {
    const idle = window.requestIdleCallback ?? ((run: () => void) => setTimeout(run, 800))
    idle(() => void startAuth())
  }, [])
  // 로그인하고 돌아왔으면 보던 화면으로 되돌린다.
  useEffect(() => {
    if (!auth.returnTo) return
    navigate(auth.returnTo, { replace: true })
    clearReturnTo()
  }, [auth.returnTo, navigate])
  useEffect(() => {
    if (!auth.notice) return
    const timer = setTimeout(clearAuthNotice, 6000)
    return () => clearTimeout(timer)
  }, [auth.notice])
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

  const user = auth.user
  const name = user ? displayName(user) : ''
  const photo = user?.user_metadata?.avatar_url as string | undefined
  return (
    <div className="auth-slot" ref={box}>
      {!user ? (
        <button type="button" className="icon-button auth-login" disabled={auth.busy} aria-label="Google 계정으로 로그인" onClick={() => void signIn()}>
          {G_ICON}<span className="lbl">{auth.busy ? '로그인 중…' : '로그인'}</span>
        </button>
      ) : (
        <>
          <button type="button" className="auth-avatar" aria-haspopup="true" aria-expanded={open} aria-controls="auth-menu" aria-label={`${name} 계정 메뉴`}
                  onClick={(event) => { event.stopPropagation(); setOpen(!open) }}>
            {photo && !broken ? <img src={photo} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)} /> : <span>{name.slice(0, 1)}</span>}
          </button>
          {open && (
            <div className="auth-menu" id="auth-menu">
              <strong>{name}</strong>
              <span>{user.email}</span>
              <button type="button" className="button small" onClick={() => { setOpen(false); void signOut() }}>로그아웃</button>
            </div>
          )}
        </>
      )}
      {auth.notice && <div className="auth-notice" role="status">{auth.notice}</div>}
    </div>
  )
}
