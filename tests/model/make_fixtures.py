"""tests/model/fixtures 만들기 — 입력표 대조(test_inputs.py)와 모형 재현(test_rolling.py)이 쓰는 고정 자료.

  bundle.json.gz              서비스 지표 번들(/indicators/bundle?set=all)에서 입력표가 실제로 읽는 계열만 남긴 것
  research_inputs.csv.gz      DFMBA 10차 analysis/output/모형입력표_10차_values.csv (파일 그대로)
  research_predictions.csv.gz DFMBA 10차 모형결과_10차/predictions_h3·h6.csv 중 학습창 4년, 결정월 PREDICTION_MONTHS,
                              최종 모형에 쓰는 개별 모형(AR · RF · ET · XGB)만

사용: python tests/model/make_fixtures.py <번들 URL·파일> <DFMBA 경로>
고정 자료를 바꾸면 test_inputs.py 의 REVISED(개정 허용 시작월)도 다시 확인한다.
"""

import gzip
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from model import inputs, panel  # noqa: E402

OUT = Path(__file__).resolve().parent / "fixtures"
PREDICTION_MONTHS = ["2023-06", "2025-12"]
PREDICTION_MODELS = ["AR(Ridge)", "AR(Logit)", "RF", "ET", "XGB"]


def write_gz(name: str, text: str):
    """gzip 머리의 시각을 0으로 둬서, 내용이 같으면 파일도 같게(다시 만들어도 git 변경이 생기지 않게)."""
    (OUT / name).write_bytes(gzip.compress(text.encode("utf-8"), compresslevel=9, mtime=0))


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    bundle = panel.load_bundle(sys.argv[1])
    used = set()
    original = panel.series

    def recording(b, var, contains, scope):
        used.add((var, contains, scope))
        return original(b, var, contains, scope)

    panel.series = recording
    try:
        inputs.build_inputs(bundle)
    finally:
        panel.series = original

    keep = [m for m in bundle["metrics"] if any(m["var"] == v and m["scope"] == s and c in m["column"] for v, c, s in used)]
    OUT.mkdir(exist_ok=True)
    slim = {"generated": bundle.get("generated"), "set": bundle.get("set"), "metrics": keep}
    if bundle.get("gj_merged"):       # 광주·전남 통합값(API 로 받을 때만 있다)
        slim["gj_merged"] = bundle["gj_merged"]
    write_gz("bundle.json.gz", json.dumps(slim, ensure_ascii=False, separators=(",", ":")))
    print(f"bundle.json.gz: 계열 {len(keep)}개 (번들 생성 {bundle.get('generated')})")

    # 파일 글자를 그대로 압축한다. read_csv → to_csv 를 거치면 마지막 자리가 달라질 수 있고, 그것만으로도 트리 분할이 바뀐다
    raw = (Path(sys.argv[2]) / "analysis" / "output" / "모형입력표_10차_values.csv").read_bytes()
    (OUT / "research_inputs.csv.gz").write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    print(f"research_inputs.csv.gz: 원본 {len(raw) // 1024}KB")

    parts = []
    for h in (3, 6):
        p = pd.read_csv(Path(sys.argv[2]) / "analysis" / "output" / "모형결과_10차" / f"predictions_h{h}.csv", encoding="utf-8-sig")
        parts.append(p[(p["W"] == 4) & p["t"].isin(PREDICTION_MONTHS) & p["model"].isin(PREDICTION_MODELS)]
                     [["h", "t", "region", "task", "model", "pred"]])
    predictions = pd.concat(parts, ignore_index=True)
    write_gz("research_predictions.csv.gz", predictions.to_csv(index=False, float_format="%.12g", lineterminator="\n"))
    print(f"research_predictions.csv.gz: {len(predictions)}행 (결정월 {PREDICTION_MONTHS})")


if __name__ == "__main__":
    main()
