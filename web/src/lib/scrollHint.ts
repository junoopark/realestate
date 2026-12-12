import { useEffect } from 'react'

/**
 * 옆으로 밀리는 칸(넓은 표·히트맵·하위 메뉴)에 "더 있다"는 표시를 단다. 휴대폰에서 표의 오른쪽 칸이
 * 잘려 보이는데 밀 수 있다는 것을 알기 어려웠다(2026-12-12 모바일 점검).
 *
 * - data-overflow: 내용이 칸보다 넓다 → 표의 행 머리(지역·지표 이름)를 왼쪽에 붙여 둔다
 * - data-more-left / data-more-right: 그쪽으로 더 밀 수 있다 → 가장자리를 흐리게 한다
 * 모양은 base.css 가 정한다. 화면마다 따로 손대지 않도록 Layout 에서 한 번만 건다.
 */
const SELECTOR = '.table-scroll, .heat-wrap, .subnav .wrap, .tabs, .scroll-x'

function mark(el: HTMLElement) {
  const max = el.scrollWidth - el.clientWidth
  const over = max > 1
  el.toggleAttribute('data-overflow', over)
  el.toggleAttribute('data-more-left', over && el.scrollLeft > 1)
  el.toggleAttribute('data-more-right', over && el.scrollLeft < max - 1)
}

export function useScrollHints() {
  useEffect(() => {
    if (typeof ResizeObserver === 'undefined' || typeof MutationObserver === 'undefined') return
    const seen = new WeakSet<HTMLElement>()
    const onScroll = (event: Event) => mark(event.currentTarget as HTMLElement)
    // 칸의 폭이 바뀌거나(화면 회전) 안의 표가 넓어지면(자료 도착) 다시 잰다
    const resize = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const target = entry.target as HTMLElement
        const box = target.matches(SELECTOR) ? target : target.parentElement
        if (box) mark(box)
      }
    })
    const scan = () => {
      document.querySelectorAll<HTMLElement>(SELECTOR).forEach((el) => {
        if (!seen.has(el)) {
          seen.add(el)
          el.addEventListener('scroll', onScroll, { passive: true })
          resize.observe(el)
          if (el.firstElementChild) resize.observe(el.firstElementChild)
        }
        mark(el)
      })
    }
    let frame = 0
    const later = () => {
      if (!frame) frame = requestAnimationFrame(() => { frame = 0; scan() })
    }
    scan()
    const mutation = new MutationObserver(later)
    mutation.observe(document.body, { childList: true, subtree: true })
    return () => {
      mutation.disconnect()
      resize.disconnect()
      if (frame) cancelAnimationFrame(frame)
    }
  }, [])
}

/** 하위 메뉴에서 지금 화면의 칸이 가려져 있으면 보이는 곳으로 민다(쪽 전체는 움직이지 않는다). */
export function revealCurrent(strip: HTMLElement | null) {
  const current = strip?.querySelector<HTMLElement>('[aria-current="page"]')
  if (!strip || !current) return
  // 칸 묶음(.subnav-group)이 position: relative 라 offsetLeft 는 묶음 기준이다 → 화면 좌표로 잰다
  const left = current.getBoundingClientRect().left - strip.getBoundingClientRect().left + strip.scrollLeft
  const right = left + current.offsetWidth
  if (left < strip.scrollLeft || right > strip.scrollLeft + strip.clientWidth) {
    strip.scrollLeft = Math.max(0, left - (strip.clientWidth - current.offsetWidth) / 2)
  }
}
