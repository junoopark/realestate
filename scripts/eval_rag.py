"""챗봇 검색 평가 — tests/rag_eval.json 의 질문으로 '찾아야 할 청크를 찾는가'를 잰다.

    python scripts/eval_rag.py            # 검색만. 질문 임베딩 요청 1번
    python scripts/eval_rag.py --json     # 질문별 결과를 JSON 으로

벡터 유사도만 쓴 순위와, 정확한 낱말(8·13, DSR 등)을 반영한 순위를 나란히 비교한다. 먼저 scripts/sync_rag.py 로 색인해 둔다.
답까지 평가하지는 않는다(답은 모델을 질문마다 부르므로 요청 한도를 고려해 따로 본다).
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv

load_dotenv(ROOT / "backend" / ".env")

from app.services import ask, llm, rag_store


def rank_of(hits, expect):
    """정답 청크가 처음 나오는 순위(1부터). 없으면 None."""
    return next((order for order, hit in enumerate(hits, 1) if any(word in hit["title"] for word in expect)), None)


def main():
    parser = argparse.ArgumentParser(description="챗봇 검색 평가")
    parser.add_argument("--json", action="store_true", help="질문별 결과를 JSON 으로 출력")
    args = parser.parse_args()
    questions = json.loads((ROOT / "tests" / "rag_eval.json").read_text(encoding="utf-8"))["questions"]
    model = llm.embed_model()
    vectors = llm.embed([item["q"] for item in questions], "query")
    rows = []
    for item, vector in zip(questions, vectors):
        plain = rag_store.search(vector, ask.TOP_K, model)
        boosted = ask.retrieve(vector, ask.key_terms(item["q"]), model)
        top = max(hit["score"] for hit in boosted)
        rows.append({"q": item["q"], "expect": item["expect"], "top_score": round(top, 3), "passes_gate": top >= ask.MIN_SCORE,
                     "rank_vector": rank_of(plain, item["expect"]), "rank_boosted": rank_of(boosted, item["expect"]),
                     "first_vector": plain[0]["title"], "first_boosted": boosted[0]["title"]})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    inside = [row for row in rows if row["expect"]]
    outside = [row for row in rows if not row["expect"]]
    for label, key in (("벡터만", "rank_vector"), ("낱말 보강", "rank_boosted")):
        first = sum(row[key] == 1 for row in inside)
        top3 = sum(row[key] is not None and row[key] <= 3 for row in inside)
        top5 = sum(row[key] is not None for row in inside)
        print(f"{label}: 1위 {first}/{len(inside)} · 3위 안 {top3}/{len(inside)} · {ask.TOP_K}위 안 {top5}/{len(inside)}")
    print(f"자료에 있는 질문이 문턱({ask.MIN_SCORE})을 넘은 수: {sum(row['passes_gate'] for row in inside)}/{len(inside)}"
          f" (가장 낮은 유사도 {min(row['top_score'] for row in inside)})")
    print(f"자료에 없는 질문이 문턱에서 걸러진 수: {sum(not row['passes_gate'] for row in outside)}/{len(outside)}"
          f" (가장 높은 유사도 {max(row['top_score'] for row in outside)})")
    for row in inside:
        if row["rank_vector"] != row["rank_boosted"] or row["rank_boosted"] != 1:
            print(f"  {row['q']} | 벡터만 {row['rank_vector']}위({row['first_vector']}) → 보강 {row['rank_boosted']}위({row['first_boosted']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
