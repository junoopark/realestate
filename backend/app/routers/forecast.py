"""예측 지표 (/ai/forecast). 숫자는 예측 모델(코드)이 계산한다. LLM 은 부르지 않는다.

17개 시도의 결과를 한 번에 계산해 메모리에 두고(자료가 바뀔 때만 다시 계산), 요청마다 그 결과를 돌려준다.
검증 구간에서 직전 값 유지보다 오차가 작았던 지역만 예측을 싣는다. 나머지 지역은 이유와 지금까지의 흐름만 싣는다.
"""

from fastapi import APIRouter, HTTPException, Query, Response

from app.schemas import ForecastOut
from app.services import forecast, http_cache
from app.services.regions import SIDO

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/forecast", response_model=ForecastOut, summary="월세통합가격지수 3개월 예측 (모델 계산 · 직전 값 유지보다 나았던 지역만 공개)")
def rent_forecast(response: Response, region: str | None = Query(default=None, description="17개 시도 중 하나 (예: 서울). 비우면 17개 시도 전체")):
    """기준 월에서 본 1~3개월 뒤 지수, 80% 범위, 신뢰도, 경보(up · mid · down)와 굴림 검증 결과(모델 오차 · 직전 값 유지 오차 · skill).
    `published=false` 인 지역은 예측 값이 null 이고 `reason` 에 이유가 있다. 오차의 단위는 3개월 변화율의 퍼센트포인트다."""
    if region is not None and region not in SIDO:
        raise HTTPException(404, "17개 시도 이름이 아닙니다. 예: 서울, 경기, 부산")
    try:
        result = forecast.get_forecast()
    except forecast.UpstreamError:
        raise HTTPException(503, "지표 자료를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    except forecast.NoData as exc:
        raise HTTPException(503, f"예측을 만들 자료가 부족합니다. {exc}")
    http_cache.shared(response)
    if region is None:
        return result
    return {**result, "regions": [item for item in result["regions"] if item["region"] == region]}
