import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.db.session import get_engine
from app.services import ai_store
from app.services.content_store import initialize_storage


@pytest.fixture(autouse=True)
def no_persistent_ai_outputs(monkeypatch):
    # AI 문장 보관(ai_outputs)은 기본으로 끈다: 테스트가 실제 DB(backend/local.db)에 쓰거나, 앞 테스트의 문장을 읽지 않게.
    # 보관 자체를 확인하는 테스트만 local_database 와 함께 다시 켠다.
    monkeypatch.setattr(ai_store, "ENABLED", False)


@pytest.fixture
def local_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    get_engine.cache_clear()
    initialize_storage()
    yield
    get_engine().dispose()
    get_engine.cache_clear()
