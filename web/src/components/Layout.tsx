import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation, type Location } from 'react-router-dom'
import { AuthSlot } from './AuthSlot'
import { setTheme, useTheme } from '../lib/theme'
import { revealCurrent, useScrollHints } from '../lib/scrollHint'

type Child = { to: string; label: string; hint?: string; end?: boolean }
type Group = { title: string; analysis?: boolean; children: Child[] }
type Item = { key: 'home' | 'data' | 'policy' | 'about'; to: string; label: string; end?: boolean; also?: string[]; groups?: Group[] }

// 6개 동인의 이름. 데이터사전(data/drivers.json)과 같은 값이며, 사전 전체는 대시보드를 열 때만 받는다.
const DRIVERS = [
  ['demand', '① 임차수요 압력'], ['supply', '② 주택공급·재고'], ['finance', '③ 매매·전세 시장'],
  ['rental', '④ 임대시장 수급'], ['trigger', '⑤ 시장심리'], ['macro', '⑥ 금리·대출·거시경제'],
] as const

// 주요 메뉴는 기존 KHMI 와 같은 네 개다(Home · 부동산 데이터 · 부동산 정책 · About).
// AI 기능은 따로 메뉴를 만들지 않고 성격에 맞는 메뉴 아래에 둔다: 지역 분석·예측은 부동산 데이터, 정책 분석·질문은 부동산 정책.
const MENU: Item[] = [
  { key: 'home', to: '/', label: 'Home', end: true },
  {
    key: 'data', to: '/dashboard', label: '부동산 데이터', also: ['/region', '/signals', '/forecast'],
    groups: [
      {
        title: '지표 대시보드',
        children: [{ to: '/dashboard', label: 'Overview', hint: '동인별 대표 지표', end: true }, ...DRIVERS.map(([id, label]) => ({ to: `/dashboard/${id}`, label }))],
      },
      {
        title: '지역 분석 · 예측', analysis: true,
        children: [
          { to: '/region', label: '지역별 동향', hint: '한 지역의 지표 요약과 흐름', end: true },
          { to: '/region/compare', label: '지역 비교', hint: '17개 시도를 같은 기준으로' },
          { to: '/region/report', label: '지역 검토 보고서', hint: '시장 · 정책 · 주의할 점' },
          { to: '/signals', label: '시장 특이점', hint: '평소와 다른 움직임 찾기' },
          { to: '/forecast', label: '예측 지표', hint: '월세 3·6개월 예측과 경보' },
        ],
      },
    ],
  },
  {
    key: 'policy', to: '/policy/news?tab=monitor', label: '부동산 정책', also: ['/policy', '/ask'],
    groups: [
      {
        title: '정책 발표',
        children: [
          { to: '/policy/news?tab=monitor', label: '새 발표 모니터링', hint: '6시간마다 수집' },
          { to: '/policy/news', label: '주요 정책 정리', hint: '공식 발표의 핵심 문장' },
          { to: '/policy/history', label: '정책 히스토리', hint: '최근 10년 전환점' },
        ],
      },
      {
        title: '정책 분석', analysis: true,
        children: [
          { to: '/policy', label: '정책 기조와 대책', hint: '기조 지수와 대책별 점검', end: true },
          { to: '/policy/zones', label: '규제지역 지도', hint: '지정 · 해제 이력' },
          { to: '/ask', label: 'KHMI에게 묻기', hint: '정책 · 용어 · 지표 질문' },
        ],
      },
    ],
  },
  {
    key: 'about', to: '/about', label: 'About', also: ['/learn', '/usage'],
    groups: [{
      title: '',
      children: [
        { to: '/about', label: '사이트 소개', end: true },
        { to: '/about#data', label: '데이터 · 방법' },
        { to: '/learn', label: '부동산 기초' },
        { to: '/usage', label: '이용 통계' },
      ],
    }],
  },
]

const ICONS = {
  sun: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>,
  moon: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></svg>,
  menu: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>,
  close: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>,
}

const isActive = (item: Item, pathname: string) =>
  item.end ? pathname === item.to : [item.to, ...(item.also ?? [])].some((base) => pathname === base || pathname.startsWith(base + '/'))

// 메뉴에 올린 자리(#): 같은 화면 안의 자리도 메뉴 한 칸으로 본다.
const MENU_HASHES = new Set(MENU.flatMap((item) => item.groups ?? []).flatMap((group) => group.children).map((child) => child.to.split('#')[1]).filter(Boolean).map((hash) => `#${hash}`))

/** 지금 보고 있는 화면이 이 메뉴 칸인지. 주소의 ?tab= 과 #자리까지 본다 (예: 새 발표 모니터링, 데이터 · 방법). */
function isCurrent(child: Child, location: Pick<Location, 'pathname' | 'search' | 'hash'>) {
  const target = new URL(child.to, 'http://khmi.local')
  const onPath = child.end || target.search || target.hash ? location.pathname === target.pathname : location.pathname === target.pathname || location.pathname.startsWith(target.pathname + '/')
  if (!onPath) return false
  const tab = new URLSearchParams(location.search).get('tab') ?? ''
  const hash = MENU_HASHES.has(location.hash) ? location.hash : ''
  return (target.searchParams.get('tab') ?? '') === tab && target.hash === hash
}

function Header() {
  const location = useLocation()
  const { pathname } = location
  const theme = useTheme()
  const [open, setOpen] = useState(false)       // 좁은 화면의 메뉴
  const [menu, setMenu] = useState<string | null>(null) // 터치 화면에서 연 하위 메뉴
  const header = useRef<HTMLElement>(null)

  useEffect(() => {
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === 'Escape' : !header.current?.contains(event.target as Node)) {
        setMenu(null)
        if (event instanceof KeyboardEvent) setOpen(false)
      }
    }
    document.addEventListener('click', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('click', close)
      document.removeEventListener('keydown', close)
    }
  }, [])

  return (
    <header className="site-header" ref={header}>
      <div className="wrap">
        <Link to="/" className="brand">
          <span className="brand-name">KHMI</span>
          <span className="brand-sub">Korea Housing Market Intelligence</span>
        </Link>
        <div className="header-right">
          <nav id="site-nav" className={`site-nav${open ? ' is-open' : ''}`} aria-label="주요 메뉴">
            {MENU.map((item, index) => (
              <div key={item.key} className={`nav-item${isActive(item, pathname) ? ' is-active' : ''}`}>
                <Link to={item.to} className="nav-top" aria-current={isActive(item, pathname) ? 'page' : undefined}>{item.label}</Link>
                {item.groups && (
                  <>
                    <button type="button" className="nav-caret" aria-expanded={menu === item.key} aria-controls={`menu-${item.key}`}
                            onClick={(event) => { event.stopPropagation(); setMenu(menu === item.key ? null : item.key) }}>
                      <span className="sr-only">{item.label} 하위 메뉴 {menu === item.key ? '닫기' : '열기'}</span>
                    </button>
                    <div className={`nav-menu${index >= MENU.length - 2 ? ' end' : ''}${item.groups.length > 1 ? ' wide' : ''}`} id={`menu-${item.key}`}>
                      {item.groups.map((group) => (
                        <div key={group.title} className="nav-group" data-analysis={group.analysis || undefined} role="group" aria-label={group.title || item.label}>
                          {group.title && <p className="nav-group-title">{group.title}</p>}
                          <ul>
                            {group.children.map((child) => (
                              <li key={child.to}>
                                <Link to={child.to} aria-current={isCurrent(child, location) ? 'page' : undefined}>{child.label}{child.hint && <small>{child.hint}</small>}</Link>
                              </li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            ))}
          </nav>
          <AuthSlot />
          <button type="button" className="icon-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
                  aria-label={theme === 'dark' ? '라이트 모드로 바꾸기' : '다크 모드로 바꾸기'}>
            {theme === 'dark' ? ICONS.sun : ICONS.moon}<span className="lbl">{theme === 'dark' ? '라이트' : '다크'}</span>
          </button>
          <button type="button" className="icon-button nav-toggle" aria-expanded={open} aria-controls="site-nav" onClick={() => setOpen(!open)}>
            {open ? ICONS.close : ICONS.menu}<span className="sr-only">메뉴 {open ? '닫기' : '열기'}</span>
          </button>
        </div>
      </div>
    </header>
  )
}

/** 주소가 바뀌면 맨 위로, #이 있으면 그 자리로 간다. 자료를 받은 뒤에 생기는 자리도 있어 잠깐 기다리며 찾는다. */
function ScrollManager() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (!hash) {
      window.scrollTo(0, 0)
      return
    }
    let tries = 0
    const timer = setInterval(() => {
      const target = document.getElementById(decodeURIComponent(hash.slice(1)))
      if (target || ++tries > 30) clearInterval(timer)
      target?.scrollIntoView({ block: 'start' })
    }, 100)
    return () => clearInterval(timer)
  }, [pathname, hash])
  return null
}

export function Layout() {
  const { pathname, search, hash } = useLocation()
  useScrollHints()
  return (
    <>
      <a href="#main" className="skip-link">본문으로 건너뛰기</a>
      {/* 메뉴의 다른 칸으로 옮기면 머리띠를 새로 그려 열려 있던 메뉴를 닫는다 (같은 화면의 ?tab= · #자리로 옮길 때도). */}
      <Header key={`${pathname}?${new URLSearchParams(search).get('tab') ?? ''}${MENU_HASHES.has(hash) ? hash : ''}`} />
      <ScrollManager />
      <main id="main" tabIndex={-1} style={{ outline: 'none' }}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="wrap">
          <p>
            자료: 한국부동산원 R-ONE · 한국은행 ECOS · 통계청 KOSIS · 국토교통부 실거래 · 국토교통부·금융위원회·행정안전부 보도자료.
            가격 전망은 모형의 예측이며 확정된 값이 아닙니다. 사고팔 시점은 추천하지 않으며, 이 사이트의 정보는 참고 자료이고 투자 권유가 아닙니다.
          </p>
          <nav aria-label="바닥 메뉴">
            <Link to="/about">사이트 소개</Link>
            <Link to="/about#data">데이터 · 방법</Link>
            <a href="/api/docs" target="_blank" rel="noreferrer">API 문서 (Swagger) ↗</a>
            <a href="https://github.com/junoopark/realestate" target="_blank" rel="noreferrer">GitHub ↗</a>
            <a href="/classic/index.html">이전 화면</a>
          </nav>
        </div>
      </footer>
    </>
  )
}

/**
 * 화면 머리 아래의 하위 메뉴. 지금 화면이 속한 묶음의 화면들을 보여 주고, 같은 메뉴의 다른 묶음은 한 칸으로 줄여 끝에 둔다.
 * 화면 수가 적은 메뉴(부동산 정책, About)는 모두 보여 준다.
 */
export function SubNav({ of }: { of: 'data' | 'policy' | 'about' }) {
  const location = useLocation()
  const strip = useRef<HTMLDivElement>(null)
  // 휴대폰에서 지금 화면의 칸이 오른쪽에 잘려 있으면 보이게 민다 (예: 지역 검토 보고서)
  useEffect(() => { revealCurrent(strip.current) }, [location.pathname, location.search])
  const item = MENU.find((entry) => entry.key === of)
  const groups = item?.groups ?? []
  if (!item || !groups.length) return null
  const all = groups.flatMap((group) => group.children).length <= 8
  const here = groups.find((group) => group.children.some((child) => isCurrent(child, location))) ?? groups[0]
  return (
    <nav className="subnav no-print" aria-label={`${item.label} 하위 메뉴`}>
      <div className="wrap" ref={strip}>
        {groups.map((group) => (all || group === here
          ? (
            <span key={group.title} className="subnav-group" data-analysis={group.analysis || undefined}>
              {group.children.map((child) => <Link key={child.to} to={child.to} aria-current={isCurrent(child, location) ? 'page' : undefined}>{child.label}</Link>)}
            </span>
          )
          : <span key={group.title} className="subnav-group" data-analysis={group.analysis || undefined}><Link to={group.children[0].to} className="subnav-jump">{group.title} →</Link></span>
        ))}
      </div>
    </nav>
  )
}
