import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 화면은 언제나 같은 출처의 /api/… 를 부른다. 개발할 때는 아래 프록시가 요청을 나눠 보낸다.
//  - 이미 운영 중인 주소(지표·정책 등)는 운영 서버로: 로컬에 지표 DB 가 없어도 실제 자료로 화면을 만든다.
//  - 그 밖의 /api (새로 만드는 AI 주소)는 로컬 FastAPI 로: LLM 키는 backend/.env 에만 있다.
// 배포하면 Vercel 이 /api 전체를 서버로 넘긴다(vercel.json).
const live = process.env.KHMI_API_TARGET ?? 'https://www.khmi.kr'
const local = process.env.KHMI_AI_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // 이용 기록(POST)은 운영 통계에 섞이지 않게 로컬 서버로 보낸다.
      '^/api/usage/events': { target: local, changeOrigin: true },
      '^/api/(indicators|policies/(monitor|history)|policies$|knowledge|usage)': { target: live, changeOrigin: true },
      '/api': { target: local, changeOrigin: true },
    },
  },
})
