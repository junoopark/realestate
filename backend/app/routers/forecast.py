"""예측 지표 (/ai/forecast). 숫자는 예측 모델(코드)이 계산한다. LLM 은 부르지 않는다.

17개 시도의 결과를 한 번에 계산해 메모리에 두고(자료가 바뀔 때만 다시 계산), 요청마다 그 결과를 돌려준다.
검증 구간에서 직전 값 유지보다 오차가 작았던 지역만 예측을 싣는다. 나머지 지역은 이유와 지금까지의 흐름만 싣는다.

연구 모형 전망(/ai/forecast/research*)은 서버가 계산하지 않는다. GitHub Actions 가 model/ 로 학습·예측해 올린 결과를
DB 에 두고 그대로 내준다(services/research_forecast.py). 기존 3개월 예측과 섞지 않고 나란히 둔다.
"""

import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, Response
from sqlalchemy.exc import SQLAlchemyError

from app.schemas import ForecastOut
from app.schemas_research import (ResearchBacktestOut, ResearchDriversRegionOut, ResearchForecastOut, ResearchMetaOut, ResearchRunIn,
                                  ResearchSaveOut)
from app.services import forecast, http_cache, research_forecast
from app.services.regions import SIDO

NO_RESEARCH = "연구 모형 결과가 아직 없습니다."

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


def _check_region(region: str | None) -> None:
    if region is not None and region not in SIDO:
        raise HTTPException(404, "17개 시도 이름이 아닙니다. 예: 서울, 경기, 부산")


def _require_admin(x_admin_token: str | None) -> None:
    expected = os.getenv("POLICY_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(503, "관리자 기능이 설정되지 않았습니다. 서버에서 POLICY_ADMIN_TOKEN을 설정하세요.")
    if not x_admin_token or not hmac.compare_digest(x_admin_token.encode(), expected.encode()):
        raise HTTPException(401, "관리자 인증이 필요합니다.")


@router.get("/forecast/research", response_model=ResearchForecastOut, response_model_exclude_unset=True, response_model_exclude={"drivers"},
            summary="연구 모형(DFMBA 10차) 월세통합가격지수 3·6개월 전망 (GitHub Actions 가 매일 학습·예측해 올린 결과)")
def research_forecast_result(response: Response, region: str | None = Query(default=None, description="17개 시도 중 하나. 비우면 17개 시도 전체")):
    """지역마다 3·6개월 뒤 변화율(%)·80% 범위·예측 지수·급등/급락 확률·경보와 지역별 백테스트 성적, 기간별 요약(공개·보류 지역, 경보 적중 기록).
    백테스트에서 직전 값 유지보다 오차가 작고 비교 시점이 24개 이상인 지역만 `published=true` 이다. 연구 모형의 결과이며 확정된 전망이 아니다."""
    _check_region(region)
    try:
        result = research_forecast.active_result()
    except research_forecast.NoRun:
        raise HTTPException(503, NO_RESEARCH)
    except SQLAlchemyError:
        raise HTTPException(503, "연구 모형 결과를 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    http_cache.shared(response)
    if region is None:
        return result
    return {**result, "regions": [item for item in result["regions"] if item["region"] == region]}


@router.get("/forecast/research/backtest", response_model=ResearchBacktestOut,
            summary="연구 모형 백테스트: 결정월마다 낸 예측과 실제 변화율 (과거 성적 차트용)")
def research_forecast_backtest(response: Response,
                               region: str | None = Query(default=None, description="17개 시도 중 하나. 비우면 17개 시도 전체"),
                               h: int | None = Query(default=None, ge=1, le=12, description="예측 기간(개월). 비우면 모든 기간")):
    """2021-01 결정월부터 정답이 확정된 달까지. y = 실제 h개월 변화율(%), e2 = 그때 모형이 낸 예측, 직전 값 유지는 늘 0 이다."""
    _check_region(region)
    try:
        result = research_forecast.backtest(region, h)
    except research_forecast.NoRun:
        raise HTTPException(503, NO_RESEARCH)
    except SQLAlchemyError:
        raise HTTPException(503, "연구 모형 백테스트를 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    http_cache.shared(response)
    return result


@router.get("/forecast/research/drivers", response_model=ResearchDriversRegionOut,
            summary="연구 모형 동인별 기여: 과거 h개월 변화율과 최신 예측을 6개 동인 · 자기 추세 · 지역 특성으로 나눈 Shapley 값")
def research_forecast_drivers(response: Response,
                              region: str = Query(default="서울", description="17개 시도 중 하나 또는 전국")):
    """과거(백테스트 결정월마다): 기준값 + 동인별 기여 = 그때의 예측, 실제 − 예측 = 모형 밖 요인.
    전망(최신 결정월): 기준값 + 동인별 기여 = 예측 변화율. 공개하지 않는 예측(`published=false`)은 전망 분해도 null 이다."""
    if region != "전국":
        _check_region(region)
    try:
        result = research_forecast.drivers(region)
    except research_forecast.NoRun:
        raise HTTPException(503, NO_RESEARCH)
    except SQLAlchemyError:
        raise HTTPException(503, "연구 모형 결과를 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    if result is None:
        raise HTTPException(404, "이 실행에는 동인별 기여가 없습니다. 다음 모형 실행 뒤에 생깁니다.")
    http_cache.shared(response)
    return result


@router.get("/forecast/research/meta", response_model=ResearchMetaOut,
            summary="연구 모형 실행 지문 (Actions 가 다시 학습할지 정할 때 본다)")
def research_forecast_meta(response: Response):
    """화면에 내는(active) 실행의 결정월·입력표 지문·만든 시각. 없으면 `active=false`. 캐시하지 않는다."""
    try:
        result = research_forecast.meta()
    except SQLAlchemyError:
        raise HTTPException(503, "연구 모형 실행 정보를 읽지 못했습니다.")
    http_cache.private(response)
    return result


@router.post("/forecast/research/runs", response_model=ResearchSaveOut, status_code=201,
             summary="연구 모형 결과 올리기 (관리자: X-Admin-Token)")
def research_forecast_upload(body: ResearchRunIn, response: Response,
                             force: bool = Query(default=False, description="화면보다 이른 결정월도 받기(되돌릴 때만)"),
                             x_admin_token: str | None = Header(default=None)):
    """본문 = `{"result": forecast.json, "backtests": backtest_h3.csv + backtest_h6.csv 의 줄}`.
    검사(17개 시도 · 기간 · 백테스트 줄 수 · 결정월에 몰랐던 정답 없음) → 저장 → 이전 결과를 내리고 이 결과를 화면에 → 최근 3회만 남김.
    같은 모형 판과 입력표 지문이 이미 있으면 새로 쓰지 않고 200 `unchanged`."""
    _require_admin(x_admin_token)
    try:
        result = research_forecast.save(body, force=force)
    except research_forecast.Rejected as exc:
        raise HTTPException(exc.status, str(exc))
    except SQLAlchemyError as exc:
        raise HTTPException(503, f"연구 모형 결과를 저장하지 못했습니다: {type(exc).__name__}")
    if result["status"] == "unchanged":
        response.status_code = 200
    http_cache.private(response)
    return result
