"""tests/model/fixtures 만들기 — 입력표 패리티 테스트(test_inputs.py)가 쓰는 고정 자료 두 개.

  bundle.json.gz         서비스 지표 번들(/indicators/bundle?set=all)에서 입력표가 실제로 읽는 계열만 남긴 것
  research_inputs.csv.gz DFMBA 10차 analysis/output/모형입력표_10차_values.csv (유효숫자 10자리)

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
    with gzip.open(OUT / "bundle.json.gz", "wt", encoding="utf-8", compresslevel=9) as fh:
        json.dump(slim, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"bundle.json.gz: 계열 {len(keep)}개 (번들 생성 {bundle.get('generated')})")

    research = pd.read_csv(Path(sys.argv[2]) / "analysis" / "output" / "모형입력표_10차_values.csv", encoding="utf-8-sig")
    with gzip.open(OUT / "research_inputs.csv.gz", "wt", encoding="utf-8", newline="", compresslevel=9) as fh:
        research.to_csv(fh, index=False, float_format="%.10g")
    print(f"research_inputs.csv.gz: {research.shape[0]}행 × {research.shape[1]}열")


if __name__ == "__main__":
    main()
