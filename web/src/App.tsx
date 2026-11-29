import { Link, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { About } from './pages/About'
import { Ask } from './pages/Ask'
import { Home } from './pages/Home'
import { Planned } from './pages/Planned'
import { Region } from './pages/Region'

function NotFound() {
  return (
    <div className="wrap section">
      <div className="card prose">
        <h2>찾는 화면이 없습니다</h2>
        <p>주소가 바뀌었거나 잘못 입력됐습니다. <Link to="/">홈으로 가기</Link></p>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="region" element={<Region />} />
        <Route path="forecast" element={<Planned page="forecast" />} />
        <Route path="policy" element={<Planned page="policy" />} />
        <Route path="zone" element={<Planned page="zone" />} />
        <Route path="ask" element={<Ask />} />
        <Route path="about" element={<About />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
