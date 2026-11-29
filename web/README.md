# KHMI AI 화면 (React)

금융빅데이터분석실습 최종 프로젝트의 화면이다. React 19, Vite, TypeScript로 만들었고 빌드 결과는 정적 파일이다.
기존 대시보드(`frontend/`, www.khmi.kr)와는 별도 폴더이며, 합칠지는 아직 정하지 않았다.

## 지금 동작하는 것

| 주소 | 화면 | 상태 |
|---|---|---|
| `/` | 홈 | 기능 안내 |
| `/region` | 지역 브리핑 with AI | 동작. 실제 지표로 숫자를 계산하고 AI 문장은 검증 후 표시 |
| `/ask` | AI 챗봇 | 동작. 검토한 정책 자료에서 근거를 찾아 답하고(RAG), 답의 숫자와 근거 번호를 대조한 뒤 표시 |
| `/forecast` `/policy` `/zone` | 예측 지표, 정책 브리핑, 규제지역 지도 | 준비 중. 만들 내용과 프로토타입 링크만 있음 |
| `/about` | 프로젝트 소개 | 구성과 주소 |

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

`uvicorn --reload` 는 Windows의 OneDrive 폴더에서 새 코드를 올리지 못한 적이 있다. 서버 코드를 고치면 직접 재시작한다.

## 화면이 서버를 부르는 방법

화면은 언제나 같은 출처의 `/api/…` 만 부른다. LLM 키는 화면에 없다.

| 요청 | 개발할 때 (Vite 프록시, `vite.config.ts`) | 배포했을 때 (`vercel.json`) |
|---|---|---|
| `/api/indicators`, `/api/policies`, `/api/knowledge`, `/api/usage` | 운영 서버 `https://www.khmi.kr` | 서버 |
| 그 밖의 `/api/…` (새 AI 주소 `/api/ai/…`) | 로컬 서버 `http://127.0.0.1:8000` | 서버 |

로컬에 지표 DB가 없어도 실제 자료로 화면을 만들 수 있게, 이미 운영 중인 주소는 운영 서버에서 읽는다.
대상을 바꾸려면 `KHMI_API_TARGET`, `KHMI_AI_TARGET` 환경변수를 주고 `npm run dev` 를 실행한다.

## 폴더

```
src/
├─ main.tsx · App.tsx      진입점과 주소별 화면 연결
├─ styles.css              색·글꼴 (5주차 프로토타입의 값을 옮김)
├─ lib/api.ts              서버 호출과 응답 모양, 오류 종류
├─ lib/useApi.ts           불러오는 중·오류·빈 결과·다시 받는 중 상태
├─ components/             머리띠, 상태 표시, 꺾은선 차트
└─ pages/                  홈, 지역 브리핑, 준비 중 화면, 프로젝트 소개
```

## 확인

```bash
npm run lint     # oxlint
npm run build    # 타입 검사 + 빌드 (dist/)
```

서버 쪽 테스트는 저장소 루트에서 `python -m pytest tests/backend` 로 실행한다.
모델·프롬프트·검증 기록은 `docs/ai-log.md` 에 있다.
