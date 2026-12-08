import hmac
import logging
import os

from fastapi import APIRouter, Header, HTTPException, Query, Response

from app.db.session import storage_info
from app.services import http_cache, rag_index
from app.services.content_store import get_content, read_seed
from app.services.policy_collector import collect_all, read_monitor
from app.services.policy_sources import COVERAGE_NOTE, SOURCES
from app.services.policy_briefs import merge_briefs

logger = logging.getLogger(__name__)

router = APIRouter(tags=["qualitative"])


def content_response(key):
    available = True
    try:
        content = get_content(key)
    except Exception:
        available, content = False, read_seed(key)
    if content is None:
        raise HTTPException(status_code=503, detail="검증한 콘텐츠 파일을 아직 준비하지 못했습니다.")
    return content, available


@router.get("/knowledge")
def knowledge():
    content, _ = content_response("knowledge")
    return content


@router.get("/policies")
def policies(response: Response):
    content, available = content_response("policies")
    if available:
        try:
            content = merge_briefs(content)
        except Exception:
            available = False
    # 누구에게나 같은 응답이라 CDN 에 보관한다 (정책 수집은 6시간마다라 10분 보관으로 충분히 새롭다).
    # 저장소에 닿지 못해 검토 자료만으로 답한 응답은 보관하지 않는다: 저장소가 돌아오면 자동 요약이 바로 다시 보여야 한다.
    (http_cache.shared if available else http_cache.private)(response)
    return {**content, "storage": storage_info(available), "sync": {
        "mode": "reviewed_and_automatic" if available else "reviewed_snapshot",
        "verified_at": content.get("verified_at"),
        "note": "자동 요약은 공식 원문에서 추린 문장입니다. 검토 자료의 확인일과 자동 갱신일은 별도로 표시합니다.",
    }}


@router.get("/policies/monitor")
def monitor(limit: int = Query(default=100, ge=1, le=300)):
    try:
        return {**read_monitor(limit), "coverage_note": COVERAGE_NOTE, "storage": storage_info()}
    except Exception:
        return {"items": [], "sources": [{**source, "status": "storage_unavailable", "last_success_at": None, "last_checked_at": None, "error": "저장소에 연결할 수 없습니다.", "item_count": 0} for source in SOURCES], "last_checked_at": None, "coverage_note": COVERAGE_NOTE, "storage": storage_info(False)}


@router.get("/policies/history")
def history(response: Response):
    content, available = content_response("policy-history")
    (http_cache.shared if available else http_cache.private)(response)   # 검토한 연표. 파일로 대신 답한 응답은 보관하지 않는다
    return {
        **content,
        "storage": storage_info(available),
        "sync": {
            "mode": "reviewed_snapshot",
            "verified_at": content.get("verified_at"),
            "note": "공식 발표를 검토해 선정한 정책 변화 연표입니다. 발표일 기준이며 전체 정책 목록이나 현재 적용 규정은 아닙니다.",
        },
    }


@router.get("/policies/ledger", summary="주요 대책 원장과 정책 기조 지수 (검토한 자료)")
def ledger(response: Response):
    """주요 대책(policies: 요약·이전과 비교·상황별 영향·시행 시점·출처), 2016년 이후 정책 기조 지수(stance: 지금 값,
    계단 꼴 points, 사건 events), 분야별 흐름(flows), 수단별 지금 상태(tools), 최근 발표(news)를 한 번에 돌려준다.
    검토한 JSON(backend/data/policy-ledger.json)을 그대로 제공하며 계산하거나 외부 기관을 부르지 않는다. 기준일은 `as_of`.
    정책 기조 지수는 대출·세제·청약·임대차 규칙의 강화·완화만 세고, 규제지역 지정·해제는 `/zones` 에서 따로 본다."""
    content, available = content_response("policy-ledger")
    if available:
        http_cache.shared(response)   # 검토한 자료라 자주 바뀌지 않는다. 저장소에 닿지 못해 파일로 답한 응답은 보관하지 않는다
    return {**content, "storage": storage_info(available)}


@router.get("/zones", summary="규제지역 변경 이력과 시군구별 상태 (검토한 자료)")
def zones(response: Response):
    """조정대상지역·투기과열지구·투기지역과 토지거래허가구역(주택)의 변경 사건(events), 시군구별 지정·해제 이력(history),
    시도별 규제지역 비중의 월별 값(shares)을 돌려준다. 날짜는 효력이 생긴 날 기준이다.
    사건의 `reg`·`ltp` 는 `codes` 와 같은 순서로 시군구마다 한 글자씩 적은 상태 문자열이고, 글자의 뜻은 `state_legend` 에 있다.
    검토한 JSON(backend/data/zones.json)을 그대로 제공하며 계산하거나 외부 기관을 부르지 않는다."""
    content, available = content_response("zones")
    if available:
        http_cache.shared(response)
    return {**content, "storage": storage_info(available)}


@router.post("/policies/refresh")
def refresh(x_admin_token: str | None = Header(default=None)):
    expected = os.getenv("POLICY_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="관리자 수집 기능이 설정되지 않았습니다. 서버에서 POLICY_ADMIN_TOKEN을 설정하세요.")
    if not x_admin_token or not hmac.compare_digest(x_admin_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="관리자 인증이 필요합니다.")
    try:
        result = collect_all()
    except Exception:
        raise HTTPException(status_code=503, detail="정책 수집 결과를 저장할 수 없습니다. 서버의 저장소 연결을 확인하세요.")
    if result["status"] == "busy":
        raise HTTPException(status_code=409, detail="정책 수집이 이미 진행 중입니다.")
    return {**result, "rag": index_collected()}


def index_collected() -> dict:
    """수집이 끝나면 챗봇 색인도 맞춘다: 새로 요약된 발표를 더하고 목록에서 빠진 것을 지운다.
    바뀐 청크만 임베딩하므로 새 발표가 없으면 모델을 부르지 않는다. 색인이 실패해도 수집 결과는 그대로 돌려주고,
    남은 것은 다음 수집 때 이어서 한다."""
    try:
        outcome = rag_index.sync()
    except Exception as exc:  # 모델 한도·연결, DB 문제 모두 수집을 실패로 만들지 않는다
        logger.warning("rag sync after policy refresh failed: %s", exc)
        return {"status": "error"}
    return {key: outcome[key] for key in ("status", "embedded", "pending", "deleted", "chunks") if key in outcome}
