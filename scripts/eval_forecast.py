"""예측 지표 평가 — 운영 지표 API 의 실제 자료로 서버와 같은 굴림 검증을 돌려 표로 찍는다.

    python scripts/eval_forecast.py                  # 후보 비교, 지역별 표, 80% 범위 적중률, 계산 시간
    python scripts/eval_forecast.py --placebo 200    # 흐름을 없앤 자료로 200번 다시 돌려, 공개 규칙이 우연히 통과시키는 비율을 잰다
    python scripts/eval_forecast.py --save a.json    # 받은 자료를 파일로 남긴다 (같은 숫자를 다시 내려면 --file a.json)
    python scripts/eval_forecast.py --json           # /ai/forecast 응답과 같은 모양을 JSON 으로

서버 코드(app.services.forecast)를 그대로 부른다. 여기서 따로 계산하는 것은 보고용 숫자뿐이다(후보의 검증 구간 오차,
기간별 결과, 해마다의 적중률, 흐름을 없앤 자료). 사양 선택에는 선택 구간(2019-01~2022-12)의 오차만 쓴다.
Windows 에서 한글이 깨지면 PYTHONIOENCODING=utf-8 을 준다.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv

load_dotenv(ROOT / "backend" / ".env")

from app.services import forecast as fc
from app.services.regions import SIDO


def fmt(value, digits=3, width=7):
    return f"{'—':>{width}}" if value is None else f"{value:>{width}.{digits}f}"


def shuffled(metrics, rng):
    """월세 지수의 월별 로그 변화에서 평균을 빼고 순서를 섞는다(모든 지역에 같은 순서). 변화의 크기는 그대로지만 달에서 달로 이어지는 흐름은 없다."""
    target = metrics[fc.TARGET]
    size = len(target["periods"])
    order = rng.permutation(size - 1)
    series = {}
    for name, values in target["series"].items():
        if any(value is None for value in values):
            series[name] = values
            continue
        change = np.diff(np.log(np.array(values, dtype=float)))
        level = np.log(values[0]) + np.concatenate([[0.0], np.cumsum((change - change.mean())[order])])
        series[name] = [float(value) for value in np.exp(level)]
    return {**metrics, fc.TARGET: {**target, "series": series}}


def main():
    parser = argparse.ArgumentParser(description="예측 지표 평가 (실제 자료)")
    parser.add_argument("--file", help="받아 둔 /indicators/bundle 응답(JSON). 없으면 운영 API 에서 받는다")
    parser.add_argument("--save", help="받은 자료를 이 파일로 남긴다")
    parser.add_argument("--placebo", type=int, default=0, metavar="N", help="흐름을 없앤 자료로 N 번 다시 돌린다")
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--json", action="store_true", help="/ai/forecast 응답과 같은 모양을 JSON 으로 출력")
    args = parser.parse_args()

    started = time.perf_counter()
    if args.file:
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
        metrics = {metric["var"]: metric for metric in raw["metrics"] if metric.get("scope") == "sido"} if "metrics" in raw else raw
        source = f"파일 {args.file}"
    else:
        metrics = fc.fetch_panel()
        source = "운영 지표 API"
    fetch_seconds = time.perf_counter() - started
    if args.save:
        Path(args.save).write_text(json.dumps(metrics, ensure_ascii=False), encoding="utf-8")

    started = time.perf_counter()
    out = fc.compute(metrics)
    cold = time.perf_counter() - started
    repeats = []
    for _ in range(5):
        started = time.perf_counter()
        fc.compute(metrics)
        repeats.append(time.perf_counter() - started)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    panel = fc.build_panel(metrics)
    result = fc.backtest(panel)
    months, size = panel.months, len(panel.months)
    place = {month: index for index, month in enumerate(months)}
    model = out["model"]
    print(f"자료: {source} · {months[0]} ~ {months[-1]} ({size}개월) · 수집 {out['data_fetched_at']} · {out['unit']} · 공표 지연 {panel.lags}")
    print(f"시간: 자료 받기 {fetch_seconds:.2f}초 · 계산 첫 회 {cold:.3f}초 · 다시 계산 5회 중간값 {sorted(repeats)[2]:.3f}초")

    # ── 후보 비교 ──
    head = fc.predict_all(panel, fc.HEADLINE)
    actual = result.actual[fc.HEADLINE]
    known_early = np.arange(size) + fc.HEADLINE <= place[fc.TEST_FROM]      # 오차가 검증 구간이 시작하기 전에 이미 알려진 예측 시점
    strict = result.select & known_early
    test_cells = np.isfinite(actual) & np.all([np.isfinite(pred) for pred in head.values()], axis=0) & result.test
    print(f"\n[후보 비교] 3개월 뒤 오차(MAE, 변화율의 %p). 선택에는 '선택 구간'만 쓴다. '검증 구간'은 고른 뒤의 보고용이다.")
    print(f"  선택 구간 {model['validation']['from']}~{model['validation']['to']} ({int(result.select.sum())}칸) · "
          f"엄격 = 그중 오차가 {fc.TEST_FROM} 전에 알려진 시점만 ({int(strict.sum())}칸) · 검증 구간 {model['test']['from']}~{model['test']['to']} ({int(test_cells.sum())}칸)")
    print(f"  {'선택':>6} {'엄격':>6} {'검증':>6}  후보")
    rows = []
    for spec, pred in head.items():
        rows.append((fc.evaluate(pred, actual, result.select)["mae"], fc.evaluate(pred, actual, strict)["mae"],
                     fc.evaluate(pred, actual, test_cells)["mae"], spec))
    naive = [fc.evaluate(0 * actual, actual, cells)["mae"] for cells in (result.select, strict, test_cells)]
    for select, early, test, spec in rows:
        mark = " ← 고름" if spec == result.chosen else ""
        print(f"  {select:6.4f} {early:6.4f} {test:6.4f}  {spec.text}{mark}")
    print(f"  {naive[0]:6.4f} {naive[1]:6.4f} {naive[2]:6.4f}  직전 값 유지 (기준 모델)")
    best_strict = min(rows, key=lambda row: row[1])[3]
    best_test = min(rows, key=lambda row: row[2])[3]
    print(f"  엄격한 구간으로 골라도 같은 사양인가: {'예' if best_strict == result.chosen else '아니오 → ' + best_strict.text}")
    print(f"  검증 구간에서 가장 좋았던 후보(뒤늦게 본 것, 선택에 쓰지 않음): {best_test.text}")

    # ── 고른 사양: 예측 기간별 ──
    print(f"\n[고른 사양의 검증 구간 결과] {model['spec']}")
    print(f"  {'기간':>4} {'모델':>7} {'직전값':>7} {'skill':>7} {'n':>5}  skill > 0 인 지역")
    for h in fc.HORIZONS:
        cells = np.isfinite(result.actual[h] - result.pred[h]) & result.test
        pooled = fc.evaluate(result.pred[h], result.actual[h], cells)
        wins = sum((fc.evaluate(result.pred[h][row], result.actual[h][row], cells[row])["skill"] or 0) > 0 for row in range(len(SIDO)))
        print(f"  {h:>3}개월 {fmt(pooled['mae'], 4)} {fmt(pooled['baseline_mae'], 4)} {fmt(pooled['skill'])} {pooled['n']:>5}  {wins}/{len(SIDO)}")

    # ── 지역별 ──
    errors = np.where(np.arange(size) >= result.start, result.actual[fc.HEADLINE] - result.pred[fc.HEADLINE], np.nan)
    scored = np.isfinite(errors) & result.test
    points = np.abs(fc._points(result.pred[fc.HEADLINE], result.actual[fc.HEADLINE]))
    flat = np.abs(fc._points(0.0, result.actual[fc.HEADLINE]))
    print(f"\n[지역별] 검증 구간 {model['test']['from']}~{model['test']['to']}, 3개월 뒤. 오차 단위는 변화율의 %p. 이긴 비율 = 모델 오차가 직전 값 유지보다 작았던 시점의 비율")
    print(f"  지역 {'모델':>7} {'직전값':>7} {'skill':>7} {'적중률':>6} {'n':>3} {'이긴비율':>6}  공개  신뢰도  {months[-1]} → {out['target_period']} 예측 (80% 범위) 경보")
    for row, item in enumerate(out["regions"]):
        check = item["backtest"]
        won = float((points[row] < flat[row])[scored[row]].mean()) if scored[row].any() else None
        if item["published"]:
            tail = f"{item['now']:.1f} → {item['point']:.1f} ({item['change_pct']:+.1f}%, {item['lo']:.1f}~{item['hi']:.1f}) {item['alert']}"
        else:
            tail = f"{'—' if item['now'] is None else item['now']} · {item['reason']}"
        print(f"  {item['region']} {fmt(check['mae'], 4)} {fmt(check['baseline_mae'], 4)} {fmt(check['skill'])} "
              f"{fmt(check['coverage80'], 3, 6)} {check['n']:>3} "
              f"{fmt(won, 2, 6)}    {'예' if item['published'] else '아니오'}  {item['confidence'] or '—':<4} {tail}")
    test = model["test"]
    print(f"  합계 {fmt(test['mae'], 4)} {fmt(test['baseline_mae'], 4)} {fmt(test['skill'])} {fmt(test['coverage80'], 3, 6)} {test['n']:>3}")
    summary = out["summary"]
    skills = [item["backtest"]["skill"] for item in out["regions"] if item["backtest"]["skill"] is not None]
    print(f"  공개 {summary['published']}/{len(SIDO)} · 비공개 {summary['withheld'] or '없음'} · 급등 경계 {summary['up'] or '없음'} · 급락 경계 {summary['down'] or '없음'}")
    print(f"  skill 최소 {min(skills):.3f} · 중간값 {float(np.median(skills)):.3f} · 최대 {max(skills):.3f}")

    # ── 80% 범위의 적중률과 치우침: 해마다 ──
    print("\n[80% 범위] 예측 시점마다 그때 알려진 오차만으로 만든 범위에 실제 값이 든 비율, 그리고 오차의 치우침(실제 − 예측, 변화율의 %p)")
    signed = -fc._points(result.pred[fc.HEADLINE], result.actual[fc.HEADLINE])
    for year in sorted({month[:4] for month, used in zip(months, scored.any(axis=0)) if used}):
        in_year = result.test & np.array([month.startswith(year) for month in months])
        hits, counts = fc.coverage(errors, in_year, fc.HEADLINE)
        cells = scored & in_year
        seoul = f"{hits[0] / counts[0]:.3f}" if counts[0] else "—"
        seoul_bias = f"{signed[0][cells[0]].mean():+.3f}" if cells[0].any() else "—"
        print(f"  {year}: 적중률 {hits.sum() / counts.sum():.3f} ({hits.sum()}/{counts.sum()}) · 서울 {seoul} · "
              f"평균 오차 {signed[cells].mean():+.3f} · 서울 {seoul_bias}")
    hits, counts = fc.coverage(errors, result.test, fc.HEADLINE)
    above = below = 0
    for row in range(len(SIDO)):
        for t in np.flatnonzero(scored[row]):
            limits = fc.band(errors[row, :max(0, t - fc.HEADLINE + 1)])
            if limits:
                above += errors[row, t] > limits[1]
                below += errors[row, t] < limits[0]
    print(f"  전체: 적중률 {hits.sum() / counts.sum():.3f} ({hits.sum()}/{counts.sum()}) · 범위 위로 벗어남 {above} · 아래로 벗어남 {below}")

    # ── 경보: 예측이 가리킨 단계와 실제로 일어난 단계 ──
    names = ("up", "mid", "down")
    table = np.zeros((3, 3), dtype=int)
    for row, t in zip(*np.nonzero(scored)):
        said = fc.alert_of(fc._round((np.exp(result.pred[fc.HEADLINE][row, t]) - 1) * 100, 1))
        real = fc.alert_of(fc._round((np.exp(result.actual[fc.HEADLINE][row, t]) - 1) * 100, 1))
        table[names.index(said), names.index(real)] += 1
    print(f"\n[경보] 검증 구간의 예측 {int(table.sum())}건. 행 = 예측이 가리킨 단계, 열 = 3개월 뒤 실제 변화율로 본 단계 "
          f"(up ≥ {fc.ALERT_UP:+.1f}%, down ≤ {fc.ALERT_DOWN:+.1f}%)")
    print(f"  {'':>10} {'실제 up':>8} {'실제 mid':>8} {'실제 down':>8}")
    for index, name in enumerate(names):
        print(f"  {'예측 ' + name:>10} {table[index, 0]:>8} {table[index, 1]:>8} {table[index, 2]:>8}")
    for index, name in ((0, "up"), (2, "down")):
        flagged, happened = int(table[index].sum()), int(table[:, index].sum())
        right = int(table[index, index])
        print(f"  {name}: 경보 {flagged}건 중 실제로 그랬던 것 {right}건" + (f" ({right / flagged:.0%})" if flagged else "")
              + f" · 실제 {happened}건 중 미리 가리킨 것 {right}건" + (f" ({right / happened:.0%})" if happened else ""))

    # ── 흐름을 없앤 자료 ──
    if args.placebo:
        rng = np.random.default_rng(args.seed)
        published, pooled_skill, region_skill = [], [], []
        started = time.perf_counter()
        for _ in range(args.placebo):
            fake = fc.compute(shuffled(metrics, rng))
            published.append(fake["summary"]["published"])
            pooled_skill.append(fake["model"]["test"]["skill"])
            region_skill.append([item["backtest"]["skill"] for item in fake["regions"]])
        region_skill = np.array(region_skill, dtype=float)
        low_label = float(((region_skill > 0) & (region_skill < 0.10)).sum() / max(1, (region_skill > 0).sum()))
        print(f"\n[흐름을 없앤 자료 {args.placebo}회] 월별 변화의 순서를 섞어 달에서 달로 이어지는 흐름을 없앴다. 여기서는 어떤 모델도 직전 값 유지를 이길 까닭이 없다. "
              f"({time.perf_counter() - started:.0f}초, seed {args.seed})")
        print(f"  공개된 지역 수(17개 중): 평균 {np.mean(published):.2f} · 최소 {min(published)} · 최대 {max(published)}"
              f"  → 지역이 우연히 공개되는 비율 {np.mean(published) / len(SIDO):.1%}")
        print(f"  합친 skill: 평균 {np.mean(pooled_skill):+.3f} · 최소 {min(pooled_skill):+.3f} · 최대 {max(pooled_skill):+.3f}")
        print(f"  지역 skill: 중간값 {np.median(region_skill):+.3f} · 95% {np.quantile(region_skill, 0.95):+.3f} · "
              f"99% {np.quantile(region_skill, 0.99):+.3f} · 최대 {region_skill.max():+.3f}")
        print(f"  우연히 공개된 지역 가운데 신뢰도 '낮음'(skill < 0.10)인 비율: {low_label:.1%} · skill 이 0.10 이상인 경우 {int((region_skill >= 0.10).sum())}/{region_skill.size}")
        real = np.array([item["backtest"]["skill"] for item in out["regions"]], dtype=float)
        reached = (region_skill >= real).sum(axis=0)             # 섞은 자료의 같은 지역 skill 이 실제 skill 이상이었던 횟수
        print(f"  실제 자료의 지역 skill 이 섞은 자료의 같은 지역 skill 을 모두 넘는 지역: {int((reached == 0).sum())}/{len(SIDO)}"
              f" · 실제 최소 {real.min():.3f} vs 섞은 자료 최대 {region_skill.max():.3f}")
        for row in np.flatnonzero(reached):
            print(f"    {SIDO[row]}: 실제 {real[row]:.3f} · 섞은 자료 {args.placebo}회 중 {int(reached[row])}회가 그 이상 (최대 {region_skill[:, row].max():.3f})")
        print(f"  실제 자료의 합친 skill {out['model']['test']['skill']:.3f} · 섞은 자료에서 그 이상이었던 횟수 "
              f"{int((np.array(pooled_skill) >= out['model']['test']['skill']).sum())}/{args.placebo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
