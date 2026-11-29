import { useCallback, useEffect, useState } from 'react'
import { ApiError } from './api'

export type Loaded<T> = {
  /** loading: 첫 요청 중 · ok: 자료 있음 · empty: 자료 없음(404) · error: 장애 */
  status: 'loading' | 'ok' | 'empty' | 'error'
  data: T | null
  /** 조건을 바꿔 다시 받는 동안 true. data 는 이전 조건의 자료이며, 화면은 흐리게 남겨 출렁이지 않게 한다. */
  refreshing: boolean
  message: string | null
  reload: () => void
}

type Settled<T> = { request: string; status: 'ok' | 'empty' | 'error'; data: T | null; message: string | null }

/** key 가 바뀌면 다시 부르고, 늦게 도착한 이전 응답은 버린다. */
export function useApi<T>(key: string, load: (signal: AbortSignal) => Promise<T>): Loaded<T> {
  const [settled, setSettled] = useState<Settled<T> | null>(null)
  const [attempt, setAttempt] = useState(0)
  const request = `${key}#${attempt}`

  useEffect(() => {
    const controller = new AbortController()
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setSettled({ request, status: 'ok', data, message: null })
      },
      (error: unknown) => {
        if (controller.signal.aborted) return
        const known = error instanceof ApiError
        setSettled({
          request,
          status: known && error.kind === 'notfound' ? 'empty' : 'error',
          data: null,
          message: known ? error.message : '알 수 없는 오류가 났습니다.',
        })
      },
    )
    return () => controller.abort()
    // load 는 key 로 결정된다: 요청 식별자(key + 다시 시도 횟수)만 본다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request])

  const reload = useCallback(() => setAttempt((count) => count + 1), [])
  if (settled?.request === request) return { status: settled.status, data: settled.data, refreshing: false, message: settled.message, reload }
  // 아직 응답 전: 이전 자료가 있으면 그대로 두고(refreshing), 없으면 불러오는 중으로 본다.
  const previous = settled?.data ?? null
  return { status: previous ? 'ok' : 'loading', data: previous, refreshing: previous !== null, message: null, reload }
}
