"""검증을 통과한 AI 문장을 DB 에 보관한다 — 같은 자료에는 모델을 한 번만 부르기 위해서다.

메모리에만 두면 서버가 재시작될 때(무료 요금제는 쉬다가 깨어날 때마다) 사라져, 화면을 여는 사람이 모델 응답을 다시 기다리고
요청 한도도 다시 쓴다. DB 에 두면 재시작 뒤에도 바로 돌려준다.
보관은 부가 기능이다: DB 에 닿지 않으면 조용히 건너뛰고, 부르는 쪽은 평소대로 모델을 부른다.
규칙으로 만든 대체 문장은 보관하지 않는다(모델이 돌아오면 다시 시도해야 하므로).
"""

import logging

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import AiOutput
from app.db.session import get_engine
from app.services.content_store import utc_now

logger = logging.getLogger(__name__)
ENABLED = True   # 테스트는 False 로 두어 실제 DB 에 쓰지 않는다 (tests/backend/conftest.py)


def get(key: str) -> dict | None:
    if not ENABLED:
        return None
    try:
        with Session(get_engine()) as session:
            row = session.get(AiOutput, key)
            return dict(row.payload) if row else None
    except SQLAlchemyError:
        logger.warning("ai_outputs 를 읽지 못했습니다. 모델을 직접 부릅니다.")
        return None


def put(key: str, scope: str, payload: dict) -> None:
    """같은 scope 의 옛 줄을 지우고 새 줄을 넣는다."""
    if not ENABLED:
        return
    try:
        with Session(get_engine()) as session:
            session.execute(delete(AiOutput).where(AiOutput.scope == scope, AiOutput.key != key))
            session.merge(AiOutput(key=key, scope=scope, payload=payload, created_at=utc_now()))
            session.commit()
    except SQLAlchemyError:
        logger.warning("ai_outputs 에 쓰지 못했습니다. 이번 결과는 메모리에만 둡니다.")
