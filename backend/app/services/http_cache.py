"""응답을 어디까지 보관하게 할지 (Cache-Control). 브라우저 → CDN(Vercel) → 서버 메모리 → DB 순으로 가까운 곳에서 답한다.

- shared(): 누구에게나 같은 응답(코드가 계산한 숫자, 검토한 자료, 검증을 통과한 AI 문장). CDN 이 10분 동안 그대로 내보내고,
  그 뒤 하루는 보관본을 먼저 주고 뒤에서 새로 받으며, 서버에 닿지 않으면 7일까지 보관본으로 답한다.
  서버(무료 요금제)가 쉬고 있어도 방문자는 마지막 정상 응답을 바로 본다.
- private(): 보관하면 안 되는 응답. 규칙 문장으로 대신한 AI 응답(모델이 돌아오면 다시 써야 한다)과 질문에 대한 답.
개인마다 다른 내용은 이 서비스의 GET 응답에 없다(로그인 정보는 서버를 거치지 않는다).
"""

from fastapi import Response

BROWSER = "public, max-age=60"
CDN = "public, max-age=600, stale-while-revalidate=86400, stale-if-error=604800"


def shared(response: Response) -> None:
    response.headers["Cache-Control"] = BROWSER
    response.headers["CDN-Cache-Control"] = CDN


def private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["CDN-Cache-Control"] = "no-store"


def by_source(response: Response, written: dict) -> None:
    """검증을 통과한 AI 문장(source='llm')만 보관하게 한다."""
    (shared if written.get("source") == "llm" else private)(response)
