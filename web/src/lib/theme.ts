// 라이트·다크 테마. 처음 값은 index.html 의 첫 스크립트가 <html data-theme> 에 정해 둔다(깜빡임 방지).
// 저장 키('theme')는 기존 KHMI 화면과 같아, 이전에 고른 테마가 그대로 이어진다.
import { useSyncExternalStore } from 'react'

export type Theme = 'light' | 'dark'
const listeners = new Set<() => void>()

const current = (): Theme => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light')

function saved(): string | null {
  try {
    return localStorage.getItem('theme')
  } catch {
    return null
  }
}

export function setTheme(theme: Theme, save = true) {
  document.documentElement.dataset.theme = theme
  if (save) {
    try {
      localStorage.setItem('theme', theme)
    } catch {
      // 저장이 막혀 있어도 이번 화면에서는 바뀐다.
    }
  }
  listeners.forEach((listener) => listener())
}

// 직접 고른 적이 없으면 OS 설정이 바뀔 때 따라간다.
if (typeof window !== 'undefined') {
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (event) => {
    if (!saved()) setTheme(event.matches ? 'dark' : 'light', false)
  })
}

export function useTheme(): Theme {
  return useSyncExternalStore((listener) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }, current, () => 'light')
}
