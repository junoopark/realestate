"""AI 기능 (/ai). 숫자는 서버 코드가 계산하고, LLM 은 문장만 쓴다. LLM 키는 서버에만 있다.

화면은 숫자(/ai/region/facts)를 먼저 받아 바로 보여 주고, 문장(/ai/region/brief)은 준비되는 대로 붙인다.
지역 동향 문장은 17개 시도 × 5개 기간 × 3개 가격지수 조합 중 요청받은 것만 만든다.
지역 비교(/ai/regions/table)와 시장 특이점(/ai/signals)은 코드 계산뿐이고, 그 요약(/ai/signals/brief)과
지역 검토 보고서의 요약(/ai/region/report)만 모델을 부른다 — 자료 갱신 한 번에 각각 1회, 17회가 상한이다.
검증을 통과한 문장은 DB(ai_outputs)에 보관해, 서버가 재시작돼도 같은 자료에는 다시 부르지 않는다.
"""

import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response

from app.schemas import AskIn, AskOut, PriceFocus, RagStatusOut, RagSyncOut, RegionBriefOut, RegionFactsOut
from app.schemas_market import PolicyBriefOut, RegionsTableOut, ReportOut, SignalsBriefOut, SignalsOut
from app.services import ask, http_cache, llm, market_scan, policy_brief, rag_index, rag_store, region_brief, region_report, scan_brief
from app.services.regions import SIDO

router = APIRouter(prefix="/ai", tags=["ai"])

REGION = Query(default="서울", description="17개 시도 중 하나 (예: 서울, 경기, 부산). 동향 숫자·문장(/region/facts · /region/brief)은 '전국'도 받는다")
MONTHS = Query(default=3, description="동향을 볼 기간(개월): 1 · 3 · 6 · 12 · 24")


def _run(work, region: str, months: int, focus: PriceFocus):
    if region not in region_brief.REGIONS:
        raise HTTPException(404, "17개 시도 이름이나 '전국'이 아닙니다. 예: 서울, 경기, 전국")
    if months not in region_brief.WINDOWS:
        raise HTTPException(422, "기간은 1, 3, 6, 12, 24개월 중 하나입니다.")
    try:
        return work(region, months, focus=focus)
    except region_brief.NoData as exc:
        raise HTTPException(404, str(exc))
    except region_brief.UpstreamError:
        raise HTTPException(503, "지표 자료를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")


@router.get("/region/facts", response_model=RegionFactsOut, summary="지역 브리핑의 숫자 (코드 계산)")
def region_facts(response: Response, region: str = REGION, months: int = MONTHS, focus: PriceFocus = "rent"):
    """월세·전세·매매 가격지수와 수급·전세가율·전월세전환율·미분양의 현재 값, 1년 변화, 17개 시도 순위. LLM 을 부르지 않는다."""
    result = _run(region_brief.region_facts, region, months, focus)
    http_cache.shared(response)
    return result


@router.get("/region/brief", response_model=RegionBriefOut, summary="지역 동향 문장 (AI 작성 · 검증 후 제공)")
def region_summary(response: Response, region: str = REGION, months: int = MONTHS, focus: PriceFocus = "rent"):
    """facts 의 숫자만 써서 LLM 이 문장을 쓴다. 숫자·부호·비교·금지 표현 검사를 통과하지 못하면 한 번 다시 요청하고,
    그래도 안 되면 규칙으로 만든 문장을 `source="rule"` 로 돌려준다. 같은 자료에는 결과를 다시 쓴다."""
    result = _run(region_brief.region_brief, region, months, focus)
    http_cache.by_source(response, result)
    return result


def _scan(work):
    try:
        return work()
    except market_scan.UpstreamError:
        raise HTTPException(503, "지표 자료를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요.")


@router.get("/regions/table", response_model=RegionsTableOut, summary="17개 시도 비교 표 (코드 계산)")
def regions_table(response: Response):
    """17개 시도 × 주요 지표 17개의 현재 값과 순위, 그리고 표를 읽는 관점(월세 수익 · 거주 결정 · 공급·수요). LLM 을 부르지 않는다."""
    result = _scan(market_scan.regions_table)
    http_cache.shared(response)
    return result


@router.get("/signals", response_model=SignalsOut, summary="시장 특이점: 평소 범위를 벗어난 지표와 지역 (코드 계산)")
def market_signals(response: Response):
    """지역·지표마다 2016년 이후 값들과 견주어 지금 값이 얼마나 드문지를 잰다(중앙값·MAD). 좋고 나쁨이나 방향의 판단이 아니다.
    `matrix` 는 열지도용 전체 값, `signals` 는 평소 범위를 벗어난 것만 크게 벗어난 순서로 담는다. LLM 을 부르지 않는다."""
    result = _scan(market_scan.signals)
    http_cache.shared(response)
    return result


@router.get("/signals/brief", response_model=SignalsBriefOut, summary="시장 특이점 요약 (AI 작성 · 검증 후 제공)")
def market_signals_brief(response: Response):
    """가장 크게 벗어난 사실 몇 개만 보내 3문장을 쓰게 한다. 숫자·부호·금지 표현 검사를 통과하지 못하면 규칙 문장으로 대신한다."""
    result = _scan(scan_brief.signals_brief)
    http_cache.by_source(response, result)
    return result


@router.get("/region/report", response_model=ReportOut, summary="지역 검토 보고서: 지역 상황 · 정책 현황 · 주의할 점")
def region_review(response: Response, region: str = REGION,
                  summary: str = Query(default="llm", pattern="^(llm|rule)$", description="llm: AI 요약(검증 후 제공) · rule: 모델을 부르지 않고 사실만")):
    """숫자·정책 현황·주의할 점은 코드가 만든다. 요약 문장만 LLM 이 쓰고, 검사를 통과하지 못하면 사실을 그대로 옮긴 문장으로 대신한다.
    화면은 `summary=rule` 로 먼저 받아 바로 그리고, AI 요약은 준비되는 대로 바꾼다."""
    if region not in SIDO:
        raise HTTPException(404, "17개 시도 이름이 아닙니다. 예: 서울, 경기, 부산")
    result = _scan(lambda: region_report.report(region, use_llm=summary == "llm"))
    # 사실만 담은 응답과 검증을 통과한 AI 요약은 보관하게 하고, 규칙 문장으로 대신한 요약은 보관하지 않게 한다.
    http_cache.shared(response) if summary == "rule" else http_cache.by_source(response, result["summary"])
    return result


@router.get("/policy/brief", response_model=PolicyBriefOut, summary="정책 브리핑: 대책 하나를 세 문장으로 (AI 작성 · 검증 후 제공)")
def policy_summary(response: Response,
                   id: str = Query(min_length=2, max_length=20, pattern="^[a-z0-9]+$", description="정책 원장의 대책 ID (예: p1015). GET /policies/ledger 의 policies[].id")):
    """팀이 공식 발표를 읽고 정리한 정책 원장의 항목만 근거로 쓴다. 문장의 숫자가 근거에 없으면 한 번 다시 요청하고,
    그래도 안 되면 원장의 문장을 그대로 돌려준다(`source="rule"`). 정책의 옳고 그름, 효과, 가격 전망은 쓰지 않는다."""
    try:
        result = policy_brief.brief(id)
    except policy_brief.NotFound as exc:
        raise HTTPException(404, str(exc))
    http_cache.by_source(response, result)
    return result


@router.post("/ask", response_model=AskOut, summary="AI 챗봇 (검토한 정책 자료를 근거로 답하고, 근거와 대조한 뒤 제공)")
def ask_question(body: AskIn, request: Request):
    """질문과 가까운 자료를 찾아(RAG) 근거 번호를 붙여 답한다. 문장의 숫자가 근거에 없으면 한 번 다시 요청하고,
    그래도 틀리면 답 없이 근거만 돌려준다(`kind="sources_only"`). 자료에 없는 질문은 `no_evidence`,
    사라·팔라는 질문은 `advice`, 가격 전망 질문은 `forecast` 로 답하며 이 셋은 답 문장을 지어내지 않는다."""
    client = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    try:
        return ask.answer(body.question, client, body.previous)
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
