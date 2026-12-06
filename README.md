# KHMI AI — Korea Housing Market Intelligence

**시장의 숫자와 정책의 흐름을 한 번에 읽는 주거시장 AI**

[www.khmi.kr](https://www.khmi.kr)

KHMI AI는 흩어져 있는 주택시장 공공 통계와 정책 발표를 한곳에 모아, 먼저 분석해 보여 주고 물으면 근거를 붙여 답하는 서비스입니다. 전반기에 만든 KHMI(공공 통계 대시보드)에 지역별 동향, 시장 특이점, 예측 지표, 정책 기조와 대책, KHMI에게 묻기(AI 챗봇)를 더해 하나로 합쳤습니다.

> **지금 상태 (2026-12-06):** 통합한 화면(`web/`)과 새 API가 운영 주소(www.khmi.kr)에서 동작합니다. 12월 6일에 API 서버를 Render 오리건(`realestate-roh-api-us`)으로 옮긴 뒤로 **운영에서도 AI 문장과 KHMI에게 묻기가 실제 모델로 동작합니다**(싱가포르 서버에서는 Gemini 가 지역을 이유로 호출을 거절했습니다). 남은 일은 [docs/통합-설계.md](docs/통합-설계.md)의 7절에 있습니다. 전반기 화면은 [/classic/](https://www.khmi.kr/classic/index.html)에서 볼 수 있습니다.

---

## 무엇을 할 수 있나

사용자를 유형으로 나누지 않습니다. 하려는 일에 맞는 기능이 기존 메뉴 네 개(Home · 부동산 데이터 · 부동산 정책 · About) 아래에 있습니다.

| 하려는 일 | 볼 화면 |
|---|---|
| 지금 어느 지역, 어느 지표가 평소와 다르게 움직이는지 찾고 정책과 견주기 | 시장 특이점 → 정책 기조와 대책 → 규제지역 지도 → KHMI에게 묻기 |
| 한 지역의 시장 상황, 정책 현황, 주의할 점을 한 장으로 정리하기 | 지역 검토 보고서 → 지역 비교 → 지표 대시보드 → 부동산 기초 |
| 월세 수익 관점에서 지역의 여건과 앞으로 3개월을 살피기 | 지역 비교 → 지역별 동향 → 예측 지표 → 정책 기조와 대책(임대차) |
| 옮겨 갈 지역의 매매·전세·월세 흐름과 계약 절차를 살피기 | 지역별 동향 → 지역 비교(거주 결정) → 부동산 기초(계약 절차) → KHMI에게 묻기 |

이 네 가지는 기능을 정할 때 쓴 사용자 시나리오(정책 담당자, 기관 투자자, 월세 투자자, 이사를 앞둔 개인)에서 나왔습니다. 시나리오별 정상 흐름과 예외 흐름, 비기능 요구사항의 적용 결과는 [docs/시나리오와-요구사항.md](docs/시나리오와-요구사항.md)에 있습니다.

## 지키는 원칙

1. **숫자는 코드가 계산합니다.** AI는 서버가 계산한 숫자로 문장만 씁니다.
2. **문장은 검사를 통과해야 나갑니다.** 숫자·부호·비교·기준 시점·금지 표현을 근거와 대조하고, 틀리면 한 번만 다시 쓰게 합니다. 그래도 틀리면 근거를 그대로 옮긴 문장으로 대신하고 그 사실을 표시합니다.
3. **전망은 예측 모델 결과만 옮깁니다.** 직전 값 유지보다 오차가 작다고 검증된 지역만 공개하고, 80% 범위와 과거 성적을 함께 보여 줍니다.
4. **사고팔 시점은 추천하지 않습니다.** 판단에 쓸 지표와 정책 조건만 정리합니다.
5. **자료에 없으면 멈춥니다.** 챗봇은 가까운 자료가 없으면 추측하지 않습니다.

---

## 주요 기능

| 메뉴 | 화면 | 내용 |
|---|---|---|
| **Home** | 홈 | 질문 칸, **Overview**(지역·기간을 고르면 동향 평가와 3개월 예측, 통계와 최근 정책을 이은 AI 문장, 월세통합가격지수 차트 — 최근 5년, 전년동월 대비 / 지수 전환), KHMI Dashboard(가격 동향 · 주요 금리 동향 · 주요 정책 동향), KHMI Insight(시장 특이점 · 예측 지표 · 정책 기조), 시도별 가격 상승률 지도 |
| **부동산 데이터** | 지표 대시보드 | 6개 동인의 전체 지표: 시계열, 시도 비교, 기간, 수준·전년동기 대비, 내려받기(로그인) |
| | 지역별 동향 `with AI` | 지역을 고르면 AI 동향 문장(근거 번호), 지표 8개의 현재값·변화·순위, 2016년 이후 매매·전세·월세 흐름과 정책 시점. 기간 1·3·6·12·24개월 |
| | 지역 비교 | 17개 시도를 관점(월세 수익 · 거주 결정 · 공급·수요)별 표로 나란히 |
| | 지역 검토 보고서 | 지역 상황 · 정책 현황 · 주의할 점을 한 장으로. 인쇄·PDF·마크다운 복사 |
| | 시장 특이점 | 17개 시도 × 17개 지표 가운데 평소 범위를 벗어난 곳. 열지도, 목록, AI 요약, 지난 24개월 기준선 |
| | 예측 지표 | 아파트 월세 3개월 예측. 한 숫자 대신 80% 범위, 경보 단계와 그 경보의 과거 적중, 예측 모델을 만든 여섯 단계와 고른 지역의 계산 과정 |
| **부동산 정책** | 주요 정책 정리 · 새 발표 모니터링 · 정책 히스토리 | 공식 발표를 6시간마다 수집해 원문 문장을 발췌 · 최근 10년 정책 전환점. 수집 출처와 고르는 기준은 사이트 소개(`/about#policy-sources`)에 있다 |
| | 정책 기조와 대책 `with AI` | 정책 기조 지수, 분야별 흐름, 주요 대책별 AI 브리핑·체크포인트·발표 뒤 지표 |
| | 규제지역 지도 | 2016년 이후 시군구별 규제지역 지정·해제 이력 |
| | KHMI에게 묻기 `with RAG` | 검토한 정책 자료에서 근거를 찾아 번호를 붙여 답함. 근거가 없으면 답하지 않음 |
| **About** | 사이트 소개 · 데이터와 방법 · 부동산 기초 · 이용 통계 | 누구나 읽는 소개로 줄였다(2026-12-06): 왜 만들었나(문제·다른 서비스와 다른 점·원칙 다섯 가지), 어떻게 쓰나(메뉴·하려는 일별 화면), 어떤 자료를 쓰나(출처·받는 방법·정책 발표를 모으고 고르는 기준·품질), AI를 어떻게 쓰나(역할·검증), 개인정보와 보안, 만든 사람. 만든 과정의 기록(SWOT·상태 안내·개선 사례·구조·프롬프트·검사·고친 것·속도·비용·한계)은 메뉴에 없는 **개발 기록**(`/about/notes`)에 따로 두고 사이트 소개의 맨 아래에서만 잇는다 |

통합 전의 화면(전반기 대시보드, [전반기 발표 자료](https://www.khmi.kr/presentation.html), API 연동 실습)은 `frontend/`에 그대로 있으며, 통합 화면을 배포하면 `/classic/` 아래에서 볼 수 있습니다.

---

## 6개 동인

| # | 동인 | 무엇을 보는가 | 주요 지표 |
|---|---|---|---|
| ① | 임차수요 압력 | 집을 빌리려는 사람의 증가 | 인구 · 세대 · 청년층 · 인구이동 · 고용 · 소득 |
| ② | 주택공급 · 재고 | 늘어난 수요를 흡수할 공급 여력 | 인허가 · 착공 · 준공 · 미분양 · 임대주택 |
| ③ | 매매 · 전세 시장 | 인접 시장 가격의 영향 | 매매 · 전세 가격지수, 전세가율, 전월세전환율 |
| ④ | 임대시장 수급 | 임대 수요와 공급의 균형 | 월세 · 전세 수급동향, 실거래량 |
| ⑤ | 시장심리 | 가격 상승 기대 (단기 신호) | 주택시장 소비심리, 주택가격전망 CSI |
| ⑥ | 금리 · 대출 · 거시경제 | 전국 공통의 금융 · 경기 환경 | 기준 · 대출금리, 가계대출, 물가 · 경기 |

①~④는 지역마다 다른 구조, ⑤는 단기 신호, ⑥은 전국 공통 환경으로 구분합니다. 동인 분류는 선행연구에서 반복해 쓰인 변수를 기준으로 한 데이터사전(52개 변수)을 따릅니다.

---

## 데이터

| 구분 | 내용 |
|---|---|
| 지표 출처 | 한국부동산원 R-ONE, 한국은행 ECOS, 통계청 KOSIS, 국토교통부(실거래가 공개시스템 · 공공데이터포털), 행정안전부, 국토연구원 |
| 정책 출처 | 국토교통부 · 금융위원회 · 행정안전부의 공식 발표(자동 수집), 팀이 공식 발표를 읽고 정리한 자료(주요 대책 원장 8건, 규제지역 변경 이력 24건, 정책 히스토리 27건, 부동산 기초) |
| 지역 범위 | 전국 · 17개 시도 · 서울 자치구 3곳(강남구 · 마포구 · 노원구) (지표별로 제공 범위가 다름). 규제지역은 시군구 단위 |
| 기간 | 대부분 2016년 이후, 월 · 분기 · 연 단위 (지표별 공표 주기를 따름) |
| 갱신 | 지표는 매일 09:40, 정책 발표는 6시간마다 자동 수집. 수집 상태는 [/api/indicators/status](https://www.khmi.kr/api/indicators/status)에 공개 |

**표시 원칙**
- 화면의 값은 각 기관이 공표한 기준기간 값입니다. 빈 기간만 정해진 규칙으로 보완하며, 보완 방법은 차트마다 표시합니다.
- 지수 기준시점이 바뀐 계열은 공식 기준시점에 맞춰 연결하고, 연결 방법을 함께 밝힙니다.
- 신고기한 때문에 바뀔 수 있는 최근 값(예: 실거래 신고건수 최근 3개월)은 잠정값으로 구분해 점선으로 표시합니다.
- 모든 숫자에 출처와 기준 월을 붙입니다. 지표마다 공표 시점이 달라 기준 월이 서로 다를 수 있습니다.

**해설 원칙**
- 대시보드의 헤드라인과 설명은 데이터에서 계산한 사실(최신값, 전년동기 대비, 최근 3개월 방향, 최근 3년 범위 내 위치)로만 만듭니다.
- AI가 쓰는 문장은 서버가 계산한 사실 목록만 받아 쓰고, 검사를 통과해야 화면에 나갑니다. 원인 분석, 가격 전망, 매수·매도 권유는 쓰지 않습니다.
- 가격 전망은 검증한 예측 모델의 결과로만 보여 줍니다.

---

## 서비스 구성

```
 사용자 브라우저 ──▶ 화면 · React (Vercel, CDN)
                       │  /api
                       ▼
                    서버 · FastAPI (Render) ──▶ DB · PostgreSQL + pgvector (Supabase)
                       │        ▲
                       │        └── GitHub Actions: 지표 매일 · 정책 발표 6시간마다 수집 시작
                       ├──▶ Google Gemini (문장 작성 · 임베딩, 키는 서버에만)
                       └──▶ 공공 통계 Open API (R-ONE · ECOS · KOSIS · 국토부) · 기관 발표
```

| 구성 | 기술 |
|---|---|
| 화면 | React 19 · react-router · Vite · TypeScript (`web/`). 자체 SVG 차트와 지도, 라이트 / 다크 모드, 반응형 |
| API 서버 | Python · FastAPI · SQLAlchemy · Pydantic (`backend/`) |
| 데이터베이스 | PostgreSQL (Supabase), pgvector(챗봇 검색), 행 수준 보안(RLS) 적용 |
| AI | Google Gemini (`gemini-3.5-flash-lite` 문장 작성, `gemini-embedding-2` 임베딩). 서버에서만 호출하고, 결과를 검사한 뒤 제공 |
| 데이터 수집 | R-ONE · ECOS · KOSIS Open API 수집기(지표 레지스트리), 정책 발표 수집기, [DFMBA](https://github.com/ksroh1913/DFMBA) 전처리 파이프라인 |

### 공개 API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/health` | 서버 상태 |
| GET | `/indicators` · `/indicators/{var}` | 제공 지표 목록 · 지표 시계열 |
| GET | `/indicators/bundle` | 여러 지표 시계열을 한 번에. `set=all`이면 51개 변수 전체 |
| GET | `/indicators/status` | 지표별 수집 상태 · 최근 수집 기록 |
| GET | `/policies` · `/policies/monitor` · `/policies/history` | 주요 정책 자동 요약 · 수집 현황 · 최근 10년 정책 연혁 |
| GET | `/policies/ledger` | 주요 대책 원장, 정책 기조 지수, 분야별 흐름 |
| GET | `/zones` | 규제지역 변경 이력과 시군구별 상태 |
| GET | `/knowledge` | 부동산 기초 학습 자료 |
| GET | `/ai/region/facts` · `/ai/region/brief` | 지역 브리핑의 숫자(코드 계산) · 동향 문장(AI 작성, 검증 후 제공) |
| GET | `/ai/regions/table` | 17개 시도 비교 표 |
| GET | `/ai/region/report` | 지역 검토 보고서 |
| GET | `/ai/signals` · `/ai/signals/brief` | 시장 특이점 목록과 열지도 · AI 요약 |
| GET | `/ai/forecast` | 아파트 월세 3개월 예측과 검증 결과 (LLM 호출 없음) |
| GET | `/ai/forecast/research` · `/ai/forecast/research/backtest` | 연구 모형(DFMBA 10차) 3·6개월 전망 · 지난 예측과 실제 (GitHub Actions 가 학습·예측해 올린 결과) |
| GET · POST | `/ai/forecast/research/meta` · `/ai/forecast/research/runs` | 연구 모형 실행 지문 · 결과 올리기(관리자) |
| GET | `/ai/policy/brief` | 주요 대책의 AI 브리핑 |
| POST | `/ai/ask` | AI 챗봇. 근거 번호가 붙은 답, 또는 "찾지 못함" |
| GET | `/ai/rag/status` | 챗봇이 검색하는 자료의 색인 상태 |
| GET · POST | `/usage` · `/usage/events` | 익명 이용 통계 집계 · 조회 기록 수집 |

API 명세는 서버의 `/docs`(Swagger UI)에서 볼 수 있습니다: [www.khmi.kr/api/docs](https://www.khmi.kr/api/docs)

---

## 개발 환경

Python 3.11 이상과 Node.js가 필요합니다. 터미널 두 개로 서버와 화면을 띄웁니다.

```bash
# API 서버 — http://127.0.0.1:8000/docs
cd backend
pip install -r requirements.txt
cp .env.example .env        # API 키와 DATABASE_URL, LLM_API_KEY 입력 (비워 두면 SQLite · 규칙 문장으로 동작)
python -m app.rag_sync      # 챗봇이 검색할 자료 색인 (처음 한 번)
uvicorn app.main:app --port 8000

# 화면 — http://127.0.0.1:5173
cd web
npm install
npm run dev
```

```bash
python -m pytest tests/backend     # 서버 테스트 (네트워크와 모델 없이)
python tests/ui_app.py             # 화면 흐름: 기본 흐름 · 예외 흐름 · 반응형 (서버와 화면을 띄운 뒤)
cd web && npm run lint && npm run build
```

자세한 실행 방법과 폴더 구성은 [web/README.md](web/README.md)에 있습니다.

| 문서 | 내용 |
|---|---|
| [통합 설계](docs/통합-설계.md) | 기존 KHMI와 KHMI AI를 합친 방식, 메뉴와 주소, 새 API, 배포 전환 |
| [시나리오와 요구사항](docs/시나리오와-요구사항.md) | 사용자 시나리오별 기본·예외 흐름, 비기능 요구사항을 적용한 결과(측정값) |
| [AI 기록](docs/ai-log.md) | 모델, 프롬프트, 검사 규칙, 재 본 것, 틀렸던 것과 고친 것 |
| [데이터베이스](database/README.md) | 테이블 구조, Supabase 연결, 정책 수집, AI 기능 테이블 |
| [정량 지표 파이프라인](docs/indicator-pipeline.md) | 지표 레지스트리, Open API 수집 → DB 캐시 → `/indicators`, 매일 자동 수집 |
| [정성 자료 가이드](docs/qualitative-guide.md) | 부동산 기초 · 정책 자료의 출처와 수집 운영 |
| [이용 통계 가이드](docs/usage-analytics.md) | 익명 조회 기록의 측정 기준과 한계 |
| [작업 설계서](docs/작업설계서.md) | 전반기 설계 결정과 진행 단계 |

---

## 서비스 주소

| 항목 | 주소 |
|---|---|
| 서비스 | https://www.khmi.kr |
| Swagger UI (API 명세) | https://www.khmi.kr/api/docs |
| GitHub 저장소 | https://github.com/junoopark/realestate |
| CDN 경유 API (화면이 부르는 주소) | https://www.khmi.kr/api/indicators/bundle?set=all |
| 지표 수집 상태 | https://www.khmi.kr/api/indicators/status |
| 이용 통계 | https://www.khmi.kr/usage.html |
| 전반기 발표 자료 · API 연동 실습 | https://www.khmi.kr/presentation.html · https://www.khmi.kr/demo.html |
| 5주차 중간발표 프로토타입 | https://khmi-w5.vercel.app |

- 화면(Vercel)과 API 서버(Render · FastAPI) 모두 이 저장소 main 을 배포합니다. `/api/*` 는 Vercel 이 API 서버로 넘기고 응답을 CDN 에 캐시합니다. 그래서 화면·API·Swagger 모두 www.khmi.kr 한 주소로 씁니다(API 서버 자체 주소는 `vercel.json` 의 전달 목적지와 Actions 비밀값에만 있습니다). 전달 규칙은 전환 전에는 `frontend/vercel.json`, 통합 화면으로 전환한 뒤에는 `web/vercel.json` 이 맡습니다.
- 매일 수집은 이 저장소의 GitHub Actions 가 트리거합니다. 09:40 에 API 서버의 수집 API(실거래 건수 → R-ONE·ECOS·KOSIS → 실거래 합계)를, 6시간마다 정책 수집 API 를 부릅니다. 외부 API 호출과 DB 저장은 API 서버가 맡고, 오래 걸리는 실거래 수집은 서버의 백그라운드 작업으로 돌립니다(`POST /indicators/rtms/collect` → `GET /indicators/rtms/job`).
- 정책 수집은 주요 정책 자동 요약까지 같은 작업에서 처리합니다. 새 요약은 `policy_briefs`에 보관해 재배포에도 유지합니다. 선정 기준·처리 한도·배포 절차는 [정성 자료 가이드](docs/qualitative-guide.md#주요-정책-자동-정리)에 있습니다.
- 저장소 비밀값은 `POLICY_API_BASE_URL`·`POLICY_ADMIN_TOKEN`·`SITE_BASE_URL` 3개뿐입니다. 외부 API 키, AI 모델 키, DB 주소(`DATABASE_URL`)는 API 서버(Render) 환경변수에만 둡니다.
- Google 로그인(Supabase Auth)과 이용 기록(`activity_logs`)도 같은 Supabase를 씁니다. 로그인·다운로드는 화면이 supabase-js로 직접 기록하고(RLS: 본인 기록 추가만), 익명 차트·정책 조회는 FastAPI의 `/usage/events`를 거쳐 `usage_events`에 저장합니다. 챗봇의 질문은 DB에 저장하지 않습니다. 측정 기준과 한계는 [이용 통계 가이드](docs/usage-analytics.md)를 참고하세요.

---

## 만든 사람들

KHMI는 KAIST 디지털금융 MBA 졸업생들이 함께 시작한 서비스입니다. KHMI AI는 KAIST 디지털금융MBA 금융빅데이터분석실습 4조(권태혁 · 노경수 · 박민영 · 박준우)의 최종 프로젝트로 만들었습니다.

## 알림

- KHMI AI가 제공하는 정보는 공공 통계와 공식 발표를 정리한 참고 자료이며, 투자 권유나 확정된 가격 전망이 아닙니다. 예측 지표는 검증한 통계 모델의 결과이며 범위와 한계를 함께 표시합니다.
- 각 통계의 저작권은 원 작성기관에 있습니다. 시도·시군구 경계 지도는 통계청 SGIS(2018) 자료를 공공누리 제1유형에 따라 사용했습니다.
