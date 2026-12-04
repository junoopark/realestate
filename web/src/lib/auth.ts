// Google 로그인 (Supabase Auth)과 로그인 사용자의 행동 기록(activity_logs). 기존 화면(frontend/js/auth.js · telemetry.js)의 동작을 옮겼다.
// - 여기 있는 키는 공개(publishable) 키다. 데이터는 테이블마다 RLS 로 보호한다. secret 키는 절대 화면에 넣지 않는다.
// - Supabase 라이브러리는 처음 화면을 그린 뒤에 따로 받아, 첫 화면이 늦어지지 않게 한다.
// - 기록이 실패해도 로그인·내려받기 같은 화면 동작은 막지 않는다.
import { useSyncExternalStore } from 'react'
import type { SupabaseClient, User } from '@supabase/supabase-js'

const SUPABASE_URL = 'https://weqwfxmvzqarblikfvmj.supabase.co'
const SUPABASE_KEY = 'sb_publishable_zhUzMa8NNOfDw_AHnYCuKg_07NXULeR'
const PENDING = 'khmi_login_pending' // 로그인 버튼을 눌렀다는 표시 (돌아온 뒤 'login' 기록을 한 번만 남기려고)
const RETURN = 'khmi_login_return'   // 로그인 전에 보던 주소

export type AuthState = { user: User | null; ready: boolean; busy: boolean; notice: string | null; returnTo: string | null }
let state: AuthState = { user: null, ready: false, busy: false, notice: null, returnTo: null }
let client: SupabaseClient | null = null
let starting: Promise<SupabaseClient | null> | null = null
const listeners = new Set<() => void>()

function set(patch: Partial<AuthState>) {
  state = { ...state, ...patch }
  listeners.forEach((listener) => listener())
}

const take = (key: string) => {
  try {
    const value = sessionStorage.getItem(key)
    sessionStorage.removeItem(key)
    return value
  } catch {
    return null
  }
}

function sessionId(): string | null {
  try {
    let id = sessionStorage.getItem('khmi_sid')
    if (!id) {
      id = crypto.randomUUID()
      sessionStorage.setItem('khmi_sid', id)
    }
    return id
  } catch {
    return null
  }
}

/** activity_logs 한 줄. user_id 는 DB 가 로그인 세션에서 채운다(auth.uid()). 조회 권한이 없으므로 insert 뒤에 select 를 붙이지 않는다. */
export async function logActivity(event: 'login' | 'logout' | 'download', options: { target?: string | null; detail?: Record<string, unknown> } = {}) {
  if (!client || !state.user) return
  try {
    const { error } = await client.from('activity_logs').insert({
      event, page: (location.pathname + location.hash).slice(0, 80), target: options.target ?? null, detail: options.detail ?? {},
      session_id: sessionId(), user_agent: navigator.userAgent.slice(0, 200),
    })
    if (error) console.warn('사용 기록을 저장하지 못했습니다:', error.message)
  } catch (error) {
    console.warn('사용 기록을 저장하지 못했습니다:', error)
  }
}

/** Google 에서 돌아온 주소의 ?code= · ?error= 를 지운다. */
function cleanUrl() {
  const url = new URL(location.href)
  const failed = url.searchParams.get('error_description') || url.searchParams.get('error')
  let changed = false
  for (const key of ['code', 'error', 'error_code', 'error_description', 'state']) {
    if (url.searchParams.has(key)) {
      url.searchParams.delete(key)
      changed = true
    }
  }
  if (changed) history.replaceState(history.state, '', url.pathname + url.search + url.hash)
  if (failed) {
    take(PENDING)
    set({ notice: '로그인하지 못했습니다. 다시 시도해 주세요.' })
  }
}

/** 로그인 직후 한 번: 기록을 남기고, 보던 화면으로 되돌린다. */
function afterLogin() {
  if (take(PENDING) !== '1') return
  const back = take(RETURN)
  if (back && back !== location.pathname + location.search + location.hash) set({ returnTo: back })
  void logActivity('login', { detail: { provider: 'google' } })
}

export function startAuth(): Promise<SupabaseClient | null> {
  starting ??= import('@supabase/supabase-js').then(({ createClient }) => {
    client = createClient(SUPABASE_URL, SUPABASE_KEY, { auth: { flowType: 'pkce', persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } })
    client.auth.onAuthStateChange((event, session) => {
      set({ user: session?.user ?? null, ready: true, busy: false })
      // 콜백 안에서 다른 Supabase 호출을 기다리면 멈출 수 있어 다음 차례로 미룬다.
      if (session?.user && (event === 'SIGNED_IN' || event === 'INITIAL_SESSION')) setTimeout(afterLogin, 0)
      if (event === 'INITIAL_SESSION') setTimeout(cleanUrl, 0)
    })
    return client
  }).catch(() => {
    starting = null
    set({ ready: false, notice: '로그인 기능을 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.' })
    return null
  })
  return starting
}

export async function signIn() {
  set({ busy: true, notice: null })
  const supabase = await startAuth()
  if (!supabase) return set({ busy: false })
  try {
    sessionStorage.setItem(PENDING, '1')
    sessionStorage.setItem(RETURN, location.pathname + location.search + location.hash)
  } catch {
    // 저장이 막혀 있으면 로그인 뒤 첫 화면에 남는다.
  }
  // 돌아올 주소는 사이트 첫 화면 하나로 둔다(Supabase 의 허용 주소 목록에 반드시 있는 주소). 보던 화면은 돌아온 뒤 되살린다.
  const { error } = await supabase.auth.signInWithOAuth({ provider: 'google', options: { redirectTo: `${location.origin}/` } })
  if (error) {
    take(PENDING)
    set({ busy: false, notice: '로그인을 시작하지 못했습니다. 잠시 후 다시 시도해 주세요.' })
  }
}

export async function signOut() {
  // 로그아웃하면 기록 권한이 사라지므로 기록을 먼저 남긴다.
  await logActivity('logout')
  await client?.auth.signOut()
}

export const clearAuthNotice = () => set({ notice: null })
export const clearReturnTo = () => set({ returnTo: null })

export function useAuth(): AuthState {
  return useSyncExternalStore((listener) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }, () => state, () => state)
}

export function displayName(user: User): string {
  const meta = user.user_metadata ?? {}
  return meta.full_name || meta.name || (user.email ?? '').split('@')[0] || '사용자'
}
