import { Suspense, lazy, type ComponentType } from 'react'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { Loading } from './components/States'
import { Home } from './pages/Home'

// 홈만 처음에 받고, 나머지 화면은 열 때 받는다 (첫 화면이 가벼워진다).
const page = <T extends string>(load: () => Promise<Record<T, ComponentType>>, name: T) => lazy(() => load().then((module) => ({ default: module[name] })))
const Region = page(() => import('./pages/Region'), 'Region')
const RegionCompare = page(() => import('./pages/RegionCompare'), 'RegionCompare')
const RegionReport = page(() => import('./pages/RegionReport'), 'RegionReport')
const Forecast = page(() => import('./pages/Forecast'), 'Forecast')
const Signals = page(() => import('./pages/Signals'), 'Signals')
const Policy = page(() => import('./pages/Policy'), 'Policy')
const PolicyNews = page(() => import('./pages/PolicyNews'), 'PolicyNews')
const PolicyHistory = page(() => import('./pages/PolicyHistory'), 'PolicyHistory')
const Zones = page(() => import('./pages/Zones'), 'Zones')
const Dashboard = page(() => import('./pages/Dashboard'), 'Dashboard')
const Ask = page(() => import('./pages/Ask'), 'Ask')
const About = page(() => import('./pages/About'), 'About')
const Notes = page(() => import('./pages/Notes'), 'Notes')
const Learn = page(() => import('./pages/Learn'), 'Learn')
const Usage = page(() => import('./pages/Usage'), 'Usage')

function NotFound() {
  return (
    <div className="wrap section">
      <div className="card prose">
        <h2>찾는 화면이 없습니다</h2>
        <p>주소가 바뀌었거나 잘못 입력됐습니다. <Link to="/">홈으로 가기</Link> · <a href="/classic/index.html">이전 화면 보기</a></p>
      </div>
    </div>
  )
}

const Waiting = () => <div className="wrap section"><div className="card"><Loading label="화면을 불러오고 있습니다…" /></div></div>

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="region" element={<Suspense fallback={<Waiting />}><Region /></Suspense>} />
        <Route path="region/compare" element={<Suspense fallback={<Waiting />}><RegionCompare /></Suspense>} />
        <Route path="region/report" element={<Suspense fallback={<Waiting />}><RegionReport /></Suspense>} />
        <Route path="forecast" element={<Suspense fallback={<Waiting />}><Forecast /></Suspense>} />
        <Route path="signals" element={<Suspense fallback={<Waiting />}><Signals /></Suspense>} />
        <Route path="policy" element={<Suspense fallback={<Waiting />}><Policy /></Suspense>} />
        <Route path="policy/news" element={<Suspense fallback={<Waiting />}><PolicyNews /></Suspense>} />
        <Route path="policy/history" element={<Suspense fallback={<Waiting />}><PolicyHistory /></Suspense>} />
        <Route path="policy/zones" element={<Suspense fallback={<Waiting />}><Zones /></Suspense>} />
        <Route path="dashboard" element={<Suspense fallback={<Waiting />}><Dashboard /></Suspense>} />
        <Route path="dashboard/:driver" element={<Suspense fallback={<Waiting />}><Dashboard /></Suspense>} />
        <Route path="ask" element={<Suspense fallback={<Waiting />}><Ask /></Suspense>} />
        <Route path="about" element={<Suspense fallback={<Waiting />}><About /></Suspense>} />
        {/* 개발 기록: 메뉴에는 없고 사이트 소개의 맨 아래에서만 간다 */}
        <Route path="about/notes" element={<Suspense fallback={<Waiting />}><Notes /></Suspense>} />
        <Route path="learn" element={<Suspense fallback={<Waiting />}><Learn /></Suspense>} />
        <Route path="usage" element={<Suspense fallback={<Waiting />}><Usage /></Suspense>} />
        {/* 통합 전의 주소: 새 화면으로 넘긴다 (배포에서는 vercel.json 이 먼저 넘긴다) */}
        <Route path="index.html" element={<Navigate to="/" replace />} />
        <Route path="policies.html" element={<Navigate to="/policy/news" replace />} />
        <Route path="learn.html" element={<Navigate to="/learn" replace />} />
        <Route path="about.html" element={<Navigate to="/about" replace />} />
        <Route path="usage.html" element={<Navigate to="/usage" replace />} />
        <Route path="zone" element={<Navigate to="/policy/zones" replace />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
