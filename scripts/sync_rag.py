"""Repository-root convenience wrapper: 챗봇이 검색할 자료를 색인한다 (python scripts/sync_rag.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.rag_sync import main

if __name__ == "__main__":
    raise SystemExit(main())
