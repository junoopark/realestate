"""AI 기능 (/ai). 숫자는 서버 코드가 계산하고, LLM 은 문장만 쓴다. LLM 키는 서버에만 있다.

화면은 숫자(/ai/region/facts)를 먼저 받아 바로 보여 주고, 문장(/ai/region/brief)은 준비되는 대로 붙인다.
입력은 17개 시도 × 3개 기간뿐이라 모델 호출 수가 자료 갱신 한 번에 최대 51회로 묶인다.
"""

import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, Request

from app.schemas import AskIn, AskOut, RagStatusOut, RagSyncOut, RegionBriefOut, RegionFactsOut
from app.services import ask, llm, rag_index, rag_store, region_brief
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


@router.post("/ask", response_model=AskOut, summary="AI 챗봇 (검토한 정책 자료를 근거로 답하고, 근거와 대조한 뒤 제공)")
def ask_question(body: AskIn, request: Request):
    """질문과 가까운 자료를 찾아(RAG) 근거 번호를 붙여 답한다. 문장의 숫자가 근거에 없으면 한 번 다시 요청하고,
    그래도 틀리면 답 없이 근거만 돌려준다(`kind="sources_only"`). 자료에 없는 질문은 `no_evidence`,
    사라·팔라는 질문은 `advice`, 가격 전망 질문은 `forecast` 로 답하며 이 셋은 답 문장을 지어내지 않는다."""
    client = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    try:
        return ask.answer(body.question, client)
    except ask.Busy as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": "60"})
    except ask.Unavailable as exc:
        raise HTTPException(503, str(exc))


@router.get("/rag/status", response_model=RagStatusOut, summary="챗봇이 검색하는 자료의 색인 상태")
def rag_status():
    try:
        return rag_store.status()
    except Exception:
        raise HTTPException(503, "색인 저장소에 연결할 수 없습니다.")


@router.post("/rag/sync", response_model=RagSyncOut, summary="색인 실행 (관리자)")
def rag_sync(x_admin_token: str | None = Header(default=None)):
    """검토한 자료를 청크로 나눠 임베딩하고 저장한다. 바뀐 청크만 다시 임베딩한다. 정책 수집과 같은 관리자 토큰을 쓴다."""
    expected = os.getenv("POLICY_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(503, "관리자 기능이 설정되지 않았습니다. 서버에서 POLICY_ADMIN_TOKEN을 설정하세요.")
    if not x_admin_token or not hmac.compare_digest(x_admin_token.encode(), expected.encode()):
        raise HTTPException(401, "관리자 인증이 필요합니다.")
    try:
        return rag_index.sync()
    except llm.LLMError as exc:
        raise HTTPException(503, f"임베딩을 만들지 못했습니다: {exc}")
