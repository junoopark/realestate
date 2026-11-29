"""AI 기능 (/ai). 숫자는 서버 코드가 계산하고, LLM 은 문장만 쓴다. LLM 키는 서버에만 있다.

화면은 숫자(/ai/region/facts)를 먼저 받아 바로 보여 주고, 문장(/ai/region/brief)은 준비되는 대로 붙인다.
입력은 17개 시도 × 3개 기간뿐이라 모델 호출 수가 자료 갱신 한 번에 최대 51회로 묶인다.
"""

from fastapi import APIRouter, HTTPException, Query

from app.schemas import RegionBriefOut, RegionFactsOut
from app.services import region_brief
from app.services.regions import SIDO

router = APIRouter(prefix="/ai", tags=["ai"])

REGION = Query(default="서울", description="17개 시도 중 하나 (예: 서울, 경기, 부산)")
MONTHS = Query(default=3, description="동향을 볼 기간(개월): 3 · 6 · 12")


def _run(work, region: str, months: int):
    if region not in SIDO:
        raise HTTPException(404, "17개 시도 이름이 아닙니다. 예: 서울, 경기, 부산")
    if months not in region_brief.WINDOWS:
        raise HTTPException(422, "기간은 3, 6, 12개월 중 하나입니다.")
    try:
        return work(region, months)
    except region_brief.NoData as exc:
        raise HTTPException(404, str(exc))
    except region_brief.UpstreamError:
        raise HTTPException(503, "지표 자료를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")


@router.get("/region/facts", response_model=RegionFactsOut, summary="지역 브리핑의 숫자 (코드 계산)")
def region_facts(region: str = REGION, months: int = MONTHS):
    """월세·전세·매매 가격지수와 수급·전세가율·전월세전환율·미분양의 현재 값, 1년 변화, 17개 시도 순위. LLM 을 부르지 않는다."""
    return _run(region_brief.region_facts, region, months)


@router.get("/region/brief", response_model=RegionBriefOut, summary="지역 동향 문장 (AI 작성 · 검증 후 제공)")
def region_summary(region: str = REGION, months: int = MONTHS):
    """facts 의 숫자만 써서 LLM 이 문장을 쓴다. 숫자·부호·비교·금지 표현 검사를 통과하지 못하면 한 번 다시 요청하고,
    그래도 안 되면 규칙으로 만든 문장을 `source="rule"` 로 돌려준다. 같은 자료에는 결과를 다시 쓴다."""
    return _run(region_brief.region_brief, region, months)
