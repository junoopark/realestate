# KHMI AI 화면 (React)

KHMI AI의 화면이다. 전반기에 만든 KHMI 대시보드(`frontend/`)와 5주차 프로토타입(`w5-prototype/`)을 이 React 앱 하나로 합쳤다(2026-12-03).
머리띠와 홈의 짜임은 팀원이 고친 KHMI 홈(정적 화면, PR #24)을 옮긴 것이다(2026-12-04): 메뉴 네 개(Home · 부동산 데이터 · 부동산 정책 · About)와 홈의 Overview · KHMI Dashboard · 지도.
React 19, react-router 7, Vite, TypeScript로 만들었고 빌드 결과는 정적 파일이다. 차트와 지도는 라이브러리 없이 SVG로 직접 그린다.

합친 방식과 주소 표는 [docs/통합-설계.md](../docs/통합-설계.md), 사용자 시나리오와 예외 흐름은 [docs/시나리오와-요구사항.md](../docs/시나리오와-요구사항.md)에 있다.

## 화면

| 주소 | 화면 | 자료 |
|---|---|---|
| `/` | 홈: 질문 칸, Overview(지역·기간별 동향과 전망, 통계와 최근 정책을 이은 문장, 최근 5년 전년동월 대비/지수 차트), KHMI Dashboard(가격 · 주요 금리 · 정책), KHMI Insight, 시도별 가격 상승률 지도 | 지표 묶음, `/ai/region/facts`·`brief`, `/ai/forecast`, `/ai/signals`, `/policies`, `/policies/ledger` |
| `/region` | 지역별 동향: AI 문장, 월세 예측, 지표 표, 2016년 이후 흐름과 정책 시점, 다른 시도와 비교 | `/ai/region/facts`·`brief`, `/ai/forecast`, 지표 묶음 |
| `/region/compare` | 지역 비교: 17개 시도를 관점(월세 수익 · 거주 결정 · 공급·수요)별 표로 | `/ai/regions/table` |
| `/region/report` | 지역 검토 보고서: 지역 상황, 정책 현황, 주의할 점. 인쇄·복사 | `/ai/region/report` |
| `/forecast` | 예측 지표: 서비스 모형(아파트 월세 3개월, 80% 범위, 경보, 검증 결과, 모델을 만든 순서)과 연구 모형(`?model=research`, 3·6개월 전망, 지난 예측과 실제, 백테스트 성적) | `/ai/forecast`, `/ai/forecast/research`·`backtest` |
| `/signals` | 시장 특이점: 지표 × 지역 열지도와 목록, AI 요약 | `/ai/signals`·`/ai/signals/brief` |
| `/policy` | 정책 기조와 대책: 기조 지수, 분야별 흐름, 대책별 AI 브리핑과 점검 지표 | `/policies/ledger`, `/ai/policy/brief` |
| `/policy/news` | 주요 정책 정리(자동 요약). `?tab=monitor` 새 발표 모니터링 (예전 `?tab=sources` 는 `/about#policy-sources` 로 넘긴다) | `/policies`, `/policies/monitor` |
| `/policy/history` | 최근 10년 정책 히스토리 | `/policies/history` |
| `/policy/zones` | 시기별 규제지역 지도 (시군구) | `/zones` |
| `/dashboard`, `/dashboard/:driver` | 지표 대시보드: 6개 동인의 전체 지표, 시도 비교, 내려받기 | 지표 묶음 |
| `/ask` | KHMI에게 묻기(AI 챗봇): 근거 번호가 붙은 답 | `/ai/ask` |
| `/about`, `/learn`, `/usage` | 사이트 소개(문제·쓰는 법·자료·AI·개인정보), 부동산 기초, 이용 통계 | `/knowledge`, `/usage`, `/policies`, 수집 상태 |
| `/about/notes` | 개발 기록: 만든 과정의 기록(SWOT·개선 사례·구조·프롬프트·검사·속도·비용·한계). 메뉴에는 없고 사이트 소개 맨 아래에서만 간다 | 없음 (고정 글) |
| `/classic/…` | 통합 전의 정적 화면 (전반기 대시보드, 발표 자료, API 실습) | `frontend/` 를 빌드 전에 복사 |

이전 주소(`/policies.html`, `/learn.html` 등)는 새 주소로 넘어간다(`vercel.json` 의 redirects, 개발 서버에서는 `App.tsx`).

## 로컬에서 실행

터미널 두 개가 필요하다. 저장소 루트에서 시작한다.

```bash
# 터미널 1 — API 서버 (http://127.0.0.1:8000/docs)
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS·Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # LLM_API_KEY 에 Gemini 키를 넣는다. 비워 두면 규칙 문장만 나오고 챗봇은 답하지 못한다
python -m app.rag_sync          # 챗봇이 검색할 자료를 색인한다 (처음 한 번, 자료가 바뀌면 다시). 1~2분 걸린다
uvicorn app.main:app --port 8000

# 터미널 2 — 화면 (http://127.0.0.1:5173)
cd web
npm install
npm run dev
```

- `uvicorn --reload` 는 Windows의 OneDrive 폴더에서 새 코드를 올리지 못한 적이 있다. 서버 코드를 고치면 직접 재시작한다.
- AI 문장을 미리 만들어 두려면 서버를 띄운 뒤 `python scripts/warm_ai.py` 를 한 번 실행한다. 검증을 통과한 문장이 DB(`ai_outputs`)에 보관돼, 그 뒤에는 서버를 다시 켜도 모델을 부르지 않는다.
- 로그인(데이터 내려받기)은 Supabase 의 Google 로그인이다. 로컬 주소가 Supabase 의 Redirect URL 에 등록돼 있어야 동작한다.

## 화면이 서버를 부르는 방법

화면은 언제나 같은 출처의 `/api/…` 만 부른다. LLM 키와 공공 API 키는 화면에 없다.

| 요청 | 개발할 때 (Vite 프록시, `vite.config.ts`) | 배포했을 때 (`vercel.json`) |
|---|---|---|
| `/api/indicators`, `/api/policies`, `/api/policies/monitor`·`history`, `/api/knowledge`, `/api/usage` | 운영 서버 `https://www.khmi.kr` | 서버 |
| `/api/usage/events` (익명 조회 기록) | 로컬 서버 (운영 통계에 섞이지 않게) | 서버 |
| 그 밖의 `/api/…` (`/api/ai/…`, `/api/policies/ledger`, `/api/zones`) | 로컬 서버 `http://127.0.0.1:8000` | 서버 |

로컬에 지표 DB가 없어도 실제 자료로 화면을 만들 수 있게, 이미 운영 중인 주소는 운영 서버에서 읽는다.
대상을 바꾸려면 `KHMI_API_TARGET`, `KHMI_AI_TARGET` 환경변수를 주고 `npm run dev` 를 실행한다.

## 폴더

```
web/
├─ index.html               테마를 먼저 정하는 스크립트(깜빡임 방지), 글꼴
├─ vercel.json              /api 전달, 이전 주소 넘기기, SPA 주소
├─ scripts/copy-classic.mjs 빌드·개발 전에 ../frontend 를 public/classic 으로 복사
└─ src/
   ├─ main.tsx · App.tsx    진입점과 주소별 화면 연결 (화면 코드는 열 때 받는다)
   ├─ styles/               tokens(색·글꼴, 라이트·다크) · base · charts · pages
   ├─ lib/
   │  ├─ api.ts             서버 호출, 응답 모양, 오류 종류(연결·시간 초과·없음·한도·서버)
   │  ├─ useApi.ts          불러오는 중 · 오류 · 빈 결과 · 다시 받는 중 상태
   │  ├─ bundle.ts          지표 묶음. 브라우저에 보관해 서버에 닿지 않아도 그린다
   │  ├─ series.ts          시계열 계산 (전년동기 대비, 잠정값, 해설 문장)
   │  ├─ auth.ts · export.ts 로그인(Supabase, 누를 때 받는다)과 내려받기(CSV·XLSX)
   │  └─ telemetry.ts · theme.ts · format.ts · scale.ts · text.ts
   ├─ components/           머리띠·메뉴·하위 메뉴 줄(Layout), 상태 표시(States), 꺾은선(LineChart), 시도 지도(SidoMap), 내려받기, 로그인
   ├─ pages/                주소별 화면 15개
   └─ data/                 동인·변수 설명, 시도·시군구 경계(통계청 SGIS 2018)
```

## 확인

```bash
npm run lint     # oxlint
npm run build    # 타입 검사 + 빌드 (dist/)
```

- 서버 테스트: 저장소 루트에서 `python -m pytest tests/backend` (네트워크와 모델 없이 돈다).
- 화면 흐름: 서버와 화면을 띄운 뒤 저장소 루트에서 `python tests/ui_app.py`. 기본 흐름(홈 Overview와 메뉴 네 개), 예외 흐름(서버 장애·자료 없음·AI 문장 대체·요청 한도·받아 둔 자료), 휴대전화 폭과 다크 모드를 실제 브라우저로 본다. playwright 와 Edge 가 필요하다.
- 모델·프롬프트·검증 기록: [docs/ai-log.md](../docs/ai-log.md).

## 배포 (Vercel)

운영 중인 Vercel 프로젝트의 Root Directory 는 `frontend` 다. 그 설정을 바꾸지 않아도 이 앱이 배포되도록 `frontend/vercel.json` 에 빌드 명령을 넣었다(2026-12-04).

| `frontend/vercel.json` | 값 |
|---|---|
| installCommand | `cd ../web && npm ci` |
| buildCommand | `web` 을 빌드해 결과를 `frontend/.vercel-web` 으로 복사 |
| outputDirectory | `.vercel-web` |
| redirects · rewrites | 이전 주소 넘김, `/api` → 서버, 그 밖의 주소 → `index.html` |

프로젝트의 "Include files outside of the Root Directory"가 켜져 있어야 한다(기본값). 나중에 Root Directory 를 `web` 으로 바꾸면(Framework Vite, Build `npm run build`, Output `dist`) `web/vercel.json` 이 쓰인다. 두 파일의 redirects·rewrites 는 같게 둔다.

서버 주소와 캐시 규칙은 두 `vercel.json` 에 있다. 서버(Render)에는 `LLM_API_KEY` 등 `backend/.env.example` 의 값이 환경변수로 있어야 AI 문장과 챗봇이 동작한다.
