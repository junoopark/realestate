"""Run from Render/backend: python -m app.rag_sync — 검토한 정책 자료를 청크로 나눠 임베딩하고 DB 에 색인한다."""

import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from app.services import llm, rag_index
from app.services.content_store import initialize_storage


def main():
    try:
        initialize_storage()
    except Exception:
        print("저장소 초기화 또는 연결에 실패했습니다. DATABASE_URL과 DB 권한을 확인하세요.")
        return 1
    try:
        # 요청 한도에 걸리면 20초씩, 묶음마다 최대 9번 기다렸다가 이어 간다.
        result = rag_index.sync(patience=9)
    except llm.LLMError as exc:
        print(f"임베딩을 만들지 못했습니다: {exc}. LLM_BASE_URL·LLM_API_KEY 를 확인하세요. 이미 저장한 청크는 그대로 있습니다.")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "ok":
        print("요청 한도 때문에 일부만 색인했습니다. 몇 분 뒤 다시 실행하면 남은 청크부터 이어서 합니다.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
