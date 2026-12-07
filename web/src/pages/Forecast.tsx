// 부동산 데이터 › 예측 지표. 아파트 월세(월세통합가격지수)의 3·6개월 뒤를 연구 모형(DFMBA 10차) 결과로 보여 준다.
// 숫자는 GitHub Actions 가 연구 모형(model/)으로 계산해 올린 결과이고, 화면은 옮기기만 한다(본문은 ForecastResearch.tsx).
// 예전 서비스 모형(서버가 계산하던 3개월 예측, /ai/forecast)은 2026-12-07 화면에서 내리고 연구 모형으로 바꿨다. 예전 주소의 ?model=research 는 무시한다.
// 직전 값 유지보다 오차가 작다고 검증된 지역·기간만 예측을 공개하고, 아닌 곳은 그 사실만 보여 준다.
import { useSearchParams } from 'react-router-dom'
import { SubNav } from '../components/Layout'
import { isSido } from '../lib/api'
import type { ResearchH } from '../lib/research'
import { ResearchForecastView } from './ForecastResearch'

export function Forecast() {
  const [params, setParams] = useSearchParams()
  const region = isSido(params.get('region')) ? (params.get('region') as string) : '서울'
  const h: ResearchH = params.get('h') === '6' ? 6 : 3
  // 주소에 지역 · 기간을 남겨 링크로 같은 화면을 열 수 있게 한다. 기본값(3개월)은 주소에서 뺀다.
  const update = (next: { region?: string; h?: ResearchH }) => {
    const state = { region, h, ...next }
    setParams({ region: state.region, ...(state.h !== 3 ? { h: String(state.h) } : {}) }, { replace: true })
  }
  return (
    <>
      <div className="page-head">
        <div className="wrap">
          <div>
            <h1>예측 지표</h1>
            <p>
              17개 시도의 아파트 월세가 3개월·6개월 뒤 어느 수준일지를 연구 모형(경제변수 47개를 쓰는 머신러닝 앙상블) 결과로 보여 줍니다.
              한 숫자 대신 80% 범위와 급등·급락 확률, 지난 성적을 함께 봅니다.
            </p>
          </div>
        </div>
      </div>
      <SubNav of="data" />
      <div className="wrap section stack">
        <ResearchForecastView region={region} select={(name) => update({ region: name })} h={h} setH={(value) => update({ h: value })} />
      </div>
    </>
  )
}
