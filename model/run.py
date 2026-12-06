"""연구 모형 실행 — 지표 패널 → 입력표 → 백테스트·최신 예측 → 결과 파일.

  python -m model.run [--bundle URL·파일] [--out 폴더] [--decision-month YYYY-MM] [--quick]
  python -m model.run --values 모형입력표.csv      # 입력표를 직접 넣는다(연구 입력표로 재현 확인할 때)

출력(--out, 기본 model-output/): forecast.json · backtest_h3.csv · backtest_h6.csv · inputs.csv
입력표 지문(input_sha256)은 같은 입력이면 다시 학습하지 않으려고 남긴다. 결과를 서비스 DB 에 올리는 일은 3단계(API)에서 더한다.
"""

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import pandas as pd

from model import inputs, panel, predict

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(table: pd.DataFrame) -> str:
    """입력표 지문. 값은 유효숫자 10자리로 적어 계산 순서에 따른 마지막 자리 차이를 무시한다."""
    return hashlib.sha256(table.to_csv(index=False, float_format="%.10g").encode("utf-8")).hexdigest()


def git_commit() -> str | None:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main():
    ap = argparse.ArgumentParser(description="연구 모형(DFMBA 10차) 백테스트와 최신 예측")
    ap.add_argument("--bundle", default=None, help="지표 번들 URL 또는 .json(.gz). 비우면 운영 API")
    ap.add_argument("--values", default=None, help="입력표 CSV 를 직접 쓴다(번들 대신)")
    ap.add_argument("--out", default="model-output")
    ap.add_argument("--decision-month", default=None, help="이 결정월을 최신으로 보고 예측(비교·재현용)")
    ap.add_argument("--quick", action="store_true", help="나무 100개 — 점검용. 서비스에 올릴 결과에는 쓰지 않는다")
    args = ap.parse_args()
    t0 = time.time()

    if args.values:
        table = pd.read_csv(args.values, encoding="utf-8-sig")
        source = {"input": Path(args.values).name}
    else:
        bundle = panel.load_bundle(args.bundle)
        notes = {}
        table = inputs.build_inputs(bundle, notes=notes)
        source = {"input": "indicators/bundle?set=all", "bundle_generated": bundle.get("generated")}
        if notes:       # 광주·전남 통합 뒤 통합값을 비중으로 나눈 변수: {변수: {share_gwangju, months}}
            source["gj_split"] = {v: {"share_gwangju": round(i["share_gwangju"], 6), "months": i["months"]} for v, i in notes.items()}
    source.update({"repo": "realestate", "commit": git_commit(), "input_sha256": fingerprint(table)})

    result, backtests = predict.forecast(table, source=source, decision_month=args.decision_month, quick=args.quick,
                                         log=lambda m: print(m, flush=True))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "inputs.csv", index=False, encoding="utf-8-sig")
    for h, bt in backtests.items():
        bt.to_csv(out / f"backtest_h{h}.csv", index=False, encoding="utf-8-sig")
    with open(out / "forecast.json", "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)

    print(f"\n저장: {out}/ ({time.time() - t0:.0f}s)")
    for h in result["horizons"]:
        s = result["summary"][str(h)]
        b = s["backtest"]
        print(f"== h={h} → {s['target_period']}  공개 {s['published']}/{len(result['regions'])}  "
              f"MAE E2 {b['mae']['e2']} · AR {b['mae']['ar']} · 직전 값 유지 {b['mae']['baseline']}")
        for r in result["regions"]:
            e = next(x for x in r["horizons"] if x["h"] == h)
            print(f"   {r['region']:<3} {'공개' if e['published'] else '보류'}  {e['change_pct']}% [{e['lo_pct']}, {e['hi_pct']}]  "
                  f"P↑{e['p_up']} P↓{e['p_down']}  skill {e['backtest']['skill']}")


if __name__ == "__main__":
    main()
