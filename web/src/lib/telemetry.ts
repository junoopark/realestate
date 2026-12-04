// 자체 이용 통계 (/usage/events). 기존 화면(frontend/js/telemetry.js)의 규칙을 그대로 옮겼다.
// - 고정된 자료 ID와 동작만 보낸다. 계정·IP·검색어·질문 내용·외부 주소는 보내지 않는다.
// - 같은 탭에서 같은 대상·동작은 한 번만 센다. '추적 안 함'(DNT·GPC) 설정이면 아무것도 보내지 않는다.
// - 기록이 실패해도 화면 동작은 막지 않는다.
import { useEffect, type RefObject } from 'react'

type UsageEvent = 'indicator_view' | 'policy_view' | 'policy_open'
type UsagePage = 'index' | 'dashboard' | 'policies' | 'history'
type Pending = { event: { event_id: string; event: UsageEvent; target: string; page: UsagePage }; attempts: number }

const SEEN_KEY = 'khmi_usage_seen_v1'
const SESSION_KEY = 'khmi_usage_sid'
const seen = new Set<string>()
const pending: Pending[] = []
let seenLoaded = false
let flushTimer: ReturnType<typeof setTimeout> | null = null
let inFlight = false
let memorySession: string | null = null

const optedOut = () => {
  const nav = navigator as Navigator & { globalPrivacyControl?: boolean }
  return nav.doNotTrack === '1' || nav.globalPrivacyControl === true
}

function sessionId(): string | null {
  if (memorySession) return memorySession
  try {
    let id = sessionStorage.getItem(SESSION_KEY)
    if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id ?? '')) {
      id = crypto.randomUUID()
      sessionStorage.setItem(SESSION_KEY, id)
    }
    return (memorySession = id)
  } catch {
    try {
      return (memorySession = crypto.randomUUID())
    } catch {
      return null
    }
  }
}

function remember(key: string): boolean {
  if (!seenLoaded) {
    seenLoaded = true
    try {
      const saved = JSON.parse(sessionStorage.getItem(SEEN_KEY) ?? 'null')
      if (saved?.session === sessionId() && Array.isArray(saved.keys)) saved.keys.slice(-1000).forEach((value: unknown) => typeof value === 'string' && seen.add(value))
    } catch {
      // 저장소를 읽지 못하면 이번 화면에서만 중복을 막는다.
    }
  }
  if (seen.has(key)) return false
  seen.add(key)
  if (seen.size > 1000) seen.delete(seen.values().next().value as string)
  try {
    sessionStorage.setItem(SEEN_KEY, JSON.stringify({ session: sessionId(), keys: [...seen] }))
  } catch {
    // 저장하지 못해도 계속한다.
  }
  return true
}

function scheduleFlush(delay = 500) {
  if (!flushTimer && pending.length) {
    flushTimer = setTimeout(() => {
      flushTimer = null
      void flush()
    }, delay)
  }
}

async function flush(leaving = false) {
  if (optedOut()) {
    pending.length = 0
    return
  }
  if (!pending.length || (inFlight && !leaving)) return
  const batch = pending.splice(0, 20)
  if (!leaving) inFlight = true
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 8000)
  let retry = false
  try {
    const response = await fetch('/api/usage/events', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'omit', keepalive: true, signal: controller.signal,
      body: JSON.stringify({ session_id: sessionId(), events: batch.map((item) => item.event) }),
    })
    retry = response.status === 429 || response.status >= 500
  } catch {
    retry = true
  } finally {
    clearTimeout(timeout)
    if (!leaving) inFlight = false
  }
  if (retry && !leaving) for (const item of batch) if (++item.attempts < 3 && pending.length < 200) pending.push(item)
  scheduleFlush(retry ? 2000 : 500)
}

export function recordUsage(event: UsageEvent, target: string, page: UsagePage) {
  if (optedOut() || !sessionId() || pending.length >= 200) return
  if (!/^[a-zA-Z0-9_:-]{1,100}$/.test(target) || !remember(`${event}:${target}`)) return
  let eventId: string
  try {
    eventId = crypto.randomUUID()
  } catch {
    return
  }
  pending.push({ event: { event_id: eventId, event, target, page }, attempts: 0 })
  scheduleFlush()
}

if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => document.visibilityState === 'hidden' && void flush(true))
  window.addEventListener('pagehide', () => void flush(true))
}

/** 차트가 화면에 절반 넘게 2초 동안 보이면 '지표 열람' 한 번으로 센다. */
export function useIndicatorView(ref: RefObject<Element | null>, targets: string[], page: UsagePage) {
  const key = targets.join(',')
  useEffect(() => {
    const node = ref.current
    if (!node || optedOut() || !('IntersectionObserver' in window) || !key) return
    let timer: ReturnType<typeof setTimeout> | null = null
    const observer = new IntersectionObserver(([entry]) => {
      if (timer) clearTimeout(timer)
      timer = null
      if (!entry.isIntersecting || entry.intersectionRatio < 0.5 || document.visibilityState !== 'visible') return
      timer = setTimeout(() => {
        if (!node.isConnected || document.visibilityState !== 'visible') return
        key.split(',').forEach((target) => recordUsage('indicator_view', target, page))
        observer.disconnect()
      }, 2000)
    }, { threshold: [0, 0.5] })
    observer.observe(node)
    return () => {
      if (timer) clearTimeout(timer)
      observer.disconnect()
    }
  }, [ref, key, page])
}
