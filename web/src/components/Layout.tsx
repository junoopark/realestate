import { Link, NavLink, Outlet } from 'react-router-dom'

const MENU = [
  { to: '/', label: '홈', end: true },
  { to: '/region', label: '지역 브리핑', withAi: true },
  { to: '/policy', label: '정책 브리핑', withAi: true },
  { to: '/ask', label: 'AI 챗봇' },
  { to: '/about', label: '프로젝트 소개' },
]

export function Layout() {
  return (
    <>
      <header className="site-header">
        <div className="wrap">
          <Link to="/" className="brand">
            <span className="brand-name">KHMI <span>AI</span></span>
            <span className="brand-sub">Korea Housing Market Intelligence</span>
          </Link>
          <nav className="site-nav" aria-label="주요 메뉴">
            {MENU.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end}>
                {item.label}{item.withAi && <> <small>with AI</small></>}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <p className="notice">개발 중 · 지표는 운영 API의 실제 자료입니다 · AI 문장은 숫자 검증을 통과한 것만 보여 드립니다</p>
      <main>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="wrap">
          자료: 한국부동산원 R-ONE · 한국은행 ECOS · 통계청 KOSIS · 국토교통부 실거래 · 정책브리핑·국토교통부·금융위원회 보도자료.
          가격 전망은 예측 모델 결과로만 보여 드리며, 사고팔 시점은 추천하지 않습니다.
        </div>
      </footer>
    </>
  )
}
