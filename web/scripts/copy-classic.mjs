// 통합 전의 정적 화면(../frontend)을 public/classic 으로 복사한다. 빌드와 개발 서버를 켜기 전에 실행된다(package.json 의 prebuild · predev).
// 이전 화면(전반기 대시보드, 발표 자료, API 실습)을 /classic/ 아래에서 그대로 볼 수 있게 하기 위해서다.
// 복사본은 저장소에 올리지 않는다(.gitignore). 원본 폴더가 없으면 조용히 건너뛴다.
// frontend/.vercel-web 은 Vercel 이 이 앱의 빌드 결과를 내보내려고 만드는 폴더라 복사하지 않는다(frontend/vercel.json).
import { cpSync, existsSync, rmSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const source = resolve(here, '../../frontend')
const target = resolve(here, '../public/classic')

if (!existsSync(source)) {
  console.log('[classic] ../frontend 가 없어 이전 화면을 복사하지 않았습니다.')
} else {
  rmSync(target, { recursive: true, force: true })
  cpSync(source, target, { recursive: true, filter: (path) => !path.endsWith('vercel.json') && !path.endsWith('.gitkeep') && !path.includes('.vercel-web') })
  console.log('[classic] 이전 화면을 public/classic 으로 복사했습니다.')
}
