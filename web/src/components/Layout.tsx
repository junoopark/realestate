import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { AuthSlot } from './AuthSlot'
import { currentStep, setScenario, useScenario } from '../lib/scenarios'
import { setTheme, useTheme } from '../lib/theme'

type Child = { to: string; label: string; hint?: string; end?: boolean }
type Item = { to: string; label: string; badge?: string; end?: boolean; also?: string[]; children?: Child[] }

// 6개 동인의 이름. 데이터사전(data/drivers.json)과 같은 값이며, 사전 전체는 대시보드를 열 때만 받는다.
const DRIVERS = [
  ['demand', '① 임차수요 압력'], ['supply', '② 주택공급·재고'], ['finance', '③ 매매·전세 시장'],
  ['rental', '④ 임대시장 수급'], ['trigger', '⑤ 시장심리'], ['macro', '⑥ 금리·대출·거시경제'],
] as const

// 통합 메뉴. 기존 KHMI(대시보드·정책·About)와 5주차 프로토타입(지역·정책 브리핑, 챗봇)의 메뉴를 하나로 모았다.
const MENU: Item[] = [
  { to: '/', label: '홈', end: true },
  {
    to: '/region', label: '지역 브리핑', badge: 'with AI', also: ['/forecast'],
    children: [
      { to: '/region', label: '지역 동향', hint: '한 지역의 지표와 AI 문장', end: true },
      { to: '/region/compare', label: '지역 비교', hint: '17개 시도를 같은 기준으로' },
      { to: '/region/report', label: '지역 검토 보고서', hint: '상황·정책·주의할 점' },
      { to: '/forecast', label: '예측 지표', hint: '아파트 월세 3개월' },
    ],
  },
  { to: '/signals', label: '시장 특이점' },
  {
    to: '/policy', label: '정책 브리핑', badge: 'with AI',
    children: [
      { to: '/policy', label: '정책 기조와 대책', hint: '기조 지수와 대책별 점검', end: true },
      { to: '/policy/news', label: '새 발표', hint: '자동 수집·요약' },
      { to: '/policy/history', label: '정책 히스토리', hint: '최근 10년 전환점' },
      { to: '/policy/zones', label: '규제지역 지도', hint: '지정·해제 이력' },
    ],
  },
  {
    to: '/dashboard', label: '지표 대시보드',
    children: [
      { to: '/dashboard', label: 'Overview', hint: '동인별 대표 지표', end: true },
      ...DRIVERS.map(([id, label]) => ({ to: `/dashboard/${id}`, label })),
    ],
  },
  { to: '/ask', label: 'AI 챗봇' },
  {
    to: '/about', label: 'About', also: ['/learn', '/usage'],
    children: [
      { to: '/about', label: '서비스 소개', hint: '사용자, 데이터, 아키텍처, 품질', end: true },
      { to: '/learn', label: '부동산 기초', hint: '용어와 계약 절차' },
      { to: '/usage', label: '이용 통계', hint: '조회와 내려받기' },
    ],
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

function Header() {
  const { pathname } = useLocation()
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
          <span className="brand-name">KHMI <span>AI</span></span>
          <span className="brand-sub">Korea Housing Market Intelligence</span>
        </Link>
        <div className="header-right">
          <nav id="site-nav" className={`site-nav${open ? ' is-open' : ''}`} aria-label="주요 메뉴">
            {MENU.map((item, index) => (
              <div key={item.to} className={`nav-item${isActive(item, pathname) ? ' is-active' : ''}`}>
                <NavLink to={item.to} end={item.end} className="nav-top" aria-current={isActive(item, pathname) ? 'page' : undefined}>
                  {item.label}{item.badge && <small>{item.badge}</small>}
                </NavLink>
                {item.children && (
                  <>
                    <button type="button" className="nav-caret" aria-expanded={menu === item.to} aria-controls={`menu-${index}`}
                            onClick={(event) => { event.stopPropagation(); setMenu(menu === item.to ? null : item.to) }}>
                      <span className="sr-only">{item.label} 하위 메뉴 {menu === item.to ? '닫기' : '열기'}</span>
                    </button>
                    <ul className={`nav-menu${index >= MENU.length - 3 ? ' end' : ''}`} id={`menu-${index}`}>
                      {item.children.map((child) => (
                        <li key={child.to}>
                          <NavLink to={child.to} end={child.end}>{child.label}{child.hint && <small>{child.hint}</small>}</NavLink>
                        </li>
                      ))}
                    </ul>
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

/** 시나리오 안내 줄: 홈에서 시나리오를 고르면 어느 화면에서나 다음 단계를 보여 준다. */
function Guide() {
  const scenario = useScenario()
  const { pathname } = useLocation()
  if (!scenario) return null
  const at = currentStep(scenario, pathname)
  return (
    <aside className="guide no-print" aria-label="시나리오 안내">
      <div className="wrap">
        <span className="guide-who">{scenario.who} 시나리오</span>
        <ol className="guide-steps">
          {scenario.steps.map((step, index) => (
            <li key={step.to}>
              <Link to={step.to} aria-current={index === at ? 'step' : undefined} title={step.hint}><b>{index + 1}</b>{step.label}</Link>
            </li>
          ))}
        </ol>
        <button type="button" className="text-button guide-close" onClick={() => setScenario(null)}>안내 끄기</button>
      </div>
    </aside>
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
  const { pathname } = useLocation()
  return (
    <>
      <a href="#main" className="skip-link">본문으로 건너뛰기</a>
      {/* 화면을 옮기면 머리띠를 새로 그려 열려 있던 메뉴를 닫는다. */}
      <Header key={pathname} />
      <Guide />
      <ScrollManager />
      <main id="main" tabIndex={-1} style={{ outline: 'none' }}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="wrap">
          <p>
            자료: 한국부동산원 R-ONE · 한국은행 ECOS · 통계청 KOSIS · 국토교통부 실거래 · 국토교통부·금융위원회·행정안전부 보도자료.
            가격 전망은 예측 모델 결과로만 보여 드리며, 사고팔 시점은 추천하지 않습니다. 이 사이트의 정보는 참고 자료이며 투자 권유가 아닙니다.
          </p>
          <nav aria-label="바닥 메뉴">
            <Link to="/about">서비스 소개</Link>
            <Link to="/about#data">데이터와 방법</Link>
            <a href="/api/docs" target="_blank" rel="noreferrer">API 문서 (Swagger) ↗</a>
            <a href="https://github.com/junoopark/realestate" target="_blank" rel="noreferrer">GitHub ↗</a>
            <a href="/classic/index.html">이전 화면</a>
          </nav>
        </div>
      </footer>
    </>
  )
}

/** 화면 머리 아래의 하위 메뉴 (지역 브리핑, 정책 브리핑, About 묶음). */
export function SubNav({ of }: { of: '/region' | '/policy' | '/about' }) {
  const item = MENU.find((entry) => entry.to === of)
  if (!item?.children) return null
  return (
    <nav className="subnav no-print" aria-label={`${item.label} 하위 메뉴`}>
      <div className="wrap">
        <span className="subnav-label">{item.label}</span>
        {item.children.map((child) => <NavLink key={child.to} to={child.to} end={child.end}>{child.label}</NavLink>)}
      </div>
    </nav>
  )
}
