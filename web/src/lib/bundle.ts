// 51개 변수 전체 묶음(/indicators/bundle?set=all)을 화면들이 함께 쓴다.
// 마지막으로 받은 응답을 브라우저(localStorage)에 보관해, 다시 오면 바로 그리고 새 응답이 오면 바꾼다.
// 서버에 닿지 않으면 보관본을 그대로 보여 주고 그 사실을 알린다 (기존 대시보드의 동작을 옮김, 보관 키도 같다).
import { useEffect, useSyncExternalStore } from 'react'
import { ApiError, fetchBundleAll } from './api'
import type { Bundle } from './series'

const KEY = 'khmiBundle:v1'

export type BundleState = {
  bundle: Bundle | null
  /** loading 첫 요청 중 · ok 방금 받은 자료 · cached 보관본을 보여 주며 새 자료를 받는 중 · stale 서버에 닿지 않아 보관본 · error 자료 없음 */
  status: 'loading' | 'ok' | 'cached' | 'stale' | 'error'
  savedAt: string | null
  message: string | null
}

let state: BundleState = { bundle: null, status: 'loading', savedAt: null, message: null }
let started = false
const listeners = new Set<() => void>()

function set(next: BundleState) {
  state = next
  listeners.forEach((listener) => listener())
}

function readSaved(): { savedAt: string; bundle: Bundle } | null {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    return saved?.bundle?.metrics?.length ? saved : null
  } catch {
    return null
  }
}

/** 같은 내용이면 다시 그리지 않으려고 쓰는 지문 (계열 수 · 마지막 수집 시각 · 패널 적재 시각). */
const signature = (bundle: Bundle) => {
  const last = bundle.metrics.reduce((latest, metric) => (metric.fetched_at && metric.fetched_at > latest ? metric.fetched_at : latest), '')
  return `${bundle.metrics.length}|${last}|${bundle.panel?.loaded_at ?? ''}`
}

async function load() {
  const saved = readSaved()
  if (saved && !state.bundle) set({ bundle: saved.bundle, status: 'cached', savedAt: saved.savedAt, message: null })
  else if (!state.bundle) set({ bundle: null, status: 'loading', savedAt: null, message: null })
  try {
    const fresh = await fetchBundleAll()
    if (!fresh.metrics?.length) throw new ApiError('server', '지표 자료가 비어 있습니다.')
    const now = new Date().toISOString()
    set({ bundle: state.bundle && signature(state.bundle) === signature(fresh) ? state.bundle : fresh, status: 'ok', savedAt: now, message: null })
    try {
      localStorage.setItem(KEY, JSON.stringify({ savedAt: now, bundle: fresh }))
    } catch {
      // 저장 공간이 모자라거나 막혀 있으면 보관하지 않는다.
    }
  } catch (error) {
    const message = error instanceof ApiError ? error.message : '지표 자료를 받지 못했습니다.'
    if (state.bundle) set({ ...state, status: 'stale', message })
    else set({ bundle: null, status: 'error', savedAt: null, message })
  }
}

export function reloadBundle() {
  void load()
}

export function useBundle(): BundleState {
  useEffect(() => {
    if (!started) {
      started = true
      void load()
    }
  }, [])
  return useSyncExternalStore((listener) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }, () => state, () => state)
}

/** 매일 수집하는 계열의 수와 마지막 수집 시각. */
export function liveInfo(bundle: Bundle) {
  const live = bundle.metrics.filter((metric) => metric.live)
  return { count: live.length, lastFetched: live.reduce((latest, metric) => (metric.fetched_at && metric.fetched_at > latest ? metric.fetched_at : latest), '') }
}
