import os
import logging
import threading
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()  # 로컬 개발용. backend/.env 가 있으면 읽어온다 (배포는 Render 환경변수를 쓴다)

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.routers import ai, indicators, qualitative, usage
from app.routers import forecast
from app.services.content_store import initialize_storage


@asynccontextmanager
async def lifespan(app):
    # 시작 시 할 일: 테이블 준비 + 검토한 JSON·지표 레지스트리를 DB 에 반영. 외부 API 수집은 여기서 하지 않는다
    # (수집은 CLI 또는 관리자 API 가 맡는다 — 서버가 켜질 때마다 외부 기관을 부르지 않기 위해).
    try:
        initialize_storage()
    except Exception:
        # DB 연결이 잘못돼도 정적 사본(backend/data)으로 정성 자료는 계속 제공한다.
        logging.getLogger(__name__).error("Storage unavailable; serving reviewed files when possible.")
    try:
        # 챗봇의 검색 테이블. 여기서 실패해도 다른 기능은 그대로 동작한다(챗봇만 503 을 돌려준다).
        from app.services import rag_store
        rag_store.ensure_schema()
    except Exception:
        logging.getLogger(__name__).error("RAG store unavailable; /ai/ask will answer 503.")
    if os.getenv("AI_WARMUP", "").strip() == "1":
        # 시장 훑어보기는 처음 계산할 때 지표 묶음(약 1MB)을 받느라 몇 초가 걸린다. 서버가 깨어날 때 미리 해 두면
        # 첫 방문자가 기다리지 않는다. 실패해도 서버는 그대로 뜨고, 요청이 오면 그때 다시 계산한다.
        threading.Thread(target=_warm_up, name="ai-warmup", daemon=True).start()
    yield


def _warm_up():
    # 예측 화면은 연구 모형 결과(DB)를 읽으므로 서비스 모형(/ai/forecast)은 미리 계산하지 않는다(요청이 오면 그때 계산).
    from app.services import market_scan
    for work in (market_scan.load_scan,):
        try:
            work()
        except Exception:
            logging.getLogger(__name__).warning("AI warm-up skipped: %s", work.__name__)


app = FastAPI(
    title="KHMI — Korea Housing Market Intelligence API",
    version="0.2.0",
    description=(
        "주택시장 지표 대시보드 백엔드. 정량 지표는 한국부동산원 R-ONE·한국은행 ECOS·통계청 KOSIS Open API 에서 받아 "
        "PostgreSQL(Supabase)에 캐시하고 `/indicators` 로 제공합니다. 정성 자료(기초 지식·정책)는 `/knowledge`·`/policies` 입니다. "
        "AI 기능은 `/ai` 입니다 — 숫자는 서버가 계산하고 LLM 은 문장만 쓰며, 검증을 통과한 문장만 내보냅니다."
    ),
    lifespan=lifespan,
    # 문서·Swagger 의 주소를 사이트 주소(https://www.khmi.kr/api/…)로 통일한다. 아래 StripApiPrefix 덕분에 서버 주소로 직접 와도 같은 경로가 통한다
    servers=[{"url": "/api", "description": "www.khmi.kr/api (Vercel CDN 경유) · 서버 주소에서도 같은 경로"}],
    docs_url=None,
    redoc_url=None,
)

# CORS: 허용 출처는 환경변수로 받는다 (배포 시 Vercel 주소를 넣는다)
origins = os.getenv(
    "ALLOWED_ORIGINS", "http://127.0.0.1:5500,http://localhost:5500"
).split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in origins],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 응답 압축: /indicators/bundle?set=all(약 0.7MB JSON)을 전송할 때 크기를 크게 줄인다
app.add_middleware(GZipMiddleware, minimum_size=1000)

class StripApiPrefix:
    """'/api/…' 로 들어온 요청을 '/…' 로 바꿔 넘긴다. 화면 요청은 Vercel 이 /api 를 떼고 넘기지만(frontend/vercel.json),
    서버 주소로 직접 와도 같은 경로가 통하게 해서 Swagger(/api/docs)와 문서의 주소를 사이트 주소 하나로 쓴다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope["type"] in ("http", "websocket") else ""
        if path == "/api" or path.startswith("/api/"):
            raw = scope.get("raw_path") or path.encode()
            scope = {**scope, "path": path[4:] or "/", "raw_path": raw[4:] if raw.startswith(b"/api") and len(raw) > 4 else b"/"}
        await self.app(scope, receive, send)


app.add_middleware(StripApiPrefix)  # 마지막에 넣은 미들웨어가 가장 바깥 — 경로를 먼저 고친 뒤 라우팅한다

app.include_router(indicators.router)
app.include_router(qualitative.router)
app.include_router(usage.router)
app.include_router(ai.router)
app.include_router(forecast.router)


@app.get("/")
def read_root():
    return {"message": "Real Estate Dashboard API 에 오신 것을 환영합니다"}


@app.get("/docs", include_in_schema=False)
def swagger_ui():
    """Swagger UI. 명세는 /api/openapi.json 으로 읽는다 — www.khmi.kr/api/docs 와 서버 주소의 /docs 둘 다에서 열린다."""
    return get_swagger_ui_html(openapi_url="/api/openapi.json", title="KHMI API — Swagger UI")


@app.get("/health")
def health_check():
    return {"status": "ok"}
