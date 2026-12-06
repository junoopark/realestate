"""최신 예측과 공개 규칙 — DFMBA predict_latest.py(로컬 브랜치 feat/service-forecast, bb127e3)를 옮겼다.

  - 백테스트: 평가 결정월 2021-01부터 rolling.backtest. 지역별 E2 오차를 직전 값 유지(변화 0) · AR 과 비교한다.
  - 공개: 지역별 E2 오차(MAE)가 직전 값 유지보다 작고 비교 시점이 MIN_TEST 개 이상인 지역만 예측을 싣는다.
  - 80% 범위: 그 지역 백테스트 오차(실제 − E2)의 10%·90% 분위. 적중률은 그때 정답을 알던 오차로만 범위를 만들어 잰 표본 외 값.
  - 최신 결정월 t*: 17개 시도 모두 R_last 가 있는 마지막 결정월. 그 달에 빈 설명변수는 지역별 최근 값(최대 MAX_CARRY 개월 전)을 쓴다.
  - 기간: G_h = 100·[R(t−1+h) / R(t−1) − 1]. 'h개월 뒤'는 마지막으로 공표된 달(t−1)에서 h개월 뒤 달의 지수다.
결과 JSON 형식은 'khmi-research-forecast/1'(연구 쪽과 같음).
"""

from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss

from model import rolling

SCHEMA = "khmi-research-forecast/1"
MODEL_VERSION = "dfmba10-e2-w4"
WINDOW = 4
HORIZONS = (3, 6)
EVAL_START = "2021-01"
MIN_TEST = 24
MIN_BAND = 12
BAND_Q = (0.1, 0.9)
MAX_CARRY = 3
ALERT_P = 0.5
SIDO = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]


def _r(x, digits):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, digits) if np.isfinite(x) else None


# ── 백테스트 요약 ─────────────────────────────────────────────────────────

def band_of(errors):
    errors = np.asarray(errors, float)
    errors = errors[np.isfinite(errors)]
    return tuple(np.quantile(errors, BAND_Q)) if len(errors) >= MIN_BAND else None


def band_coverage(g: pd.DataFrame, h: int) -> tuple[int, int]:
    """한 지역의 표본 외 80% 범위 적중: 결정월 t 의 범위는 s ≤ t−h 예측의 오차로만 만든다."""
    g = g.sort_values("t")
    tp = pd.PeriodIndex(g["t"], freq="M")
    err = (g["y"] - g["e2"]).values
    hit = n = 0
    for i in range(len(g)):
        b = band_of(err[tp <= tp[i] - h])
        if b is None:
            continue
        n += 1
        hit += int(b[0] <= err[i] <= b[1])
    return hit, n


def region_stats(g: pd.DataFrame, h: int) -> dict:
    mae = float((g["y"] - g["e2"]).abs().mean())
    naive = float((g["y"] - g["zero"]).abs().mean())
    ar = float((g["y"] - g["ar"]).abs().mean())
    hit, n_cov = band_coverage(g, h)
    return {"n": int(len(g)), "mae": _r(mae, 4), "baseline_mae": _r(naive, 4), "ar_mae": _r(ar, 4),
            "skill": _r(1 - mae / naive, 3) if naive > 1e-12 else None,
            "skill_vs_ar": _r(1 - mae / ar, 3) if ar > 1e-12 else None,
            "coverage80": _r(hit / n_cov, 3) if n_cov else None, "coverage_n": n_cov}


def alert_record(bt: pd.DataFrame) -> dict:
    """경보(확률 ≥ ALERT_P)의 백테스트 성적. flagged = 경보 수, happened = 실제 사건 수, right = 겹친 수."""
    out = {}
    for event in ("up", "down"):
        said, real = bt[f"p_{event}"] >= ALERT_P, bt[f"y_{event}"] == 1
        out[event] = {"flagged": int(said.sum()), "happened": int(real.sum()), "right": int((said & real).sum())}
    return out


def pooled_stats(bt: pd.DataFrame) -> dict:
    mae = {name: _r((bt["y"] - bt[col]).abs().mean(), 4)
           for name, col in (("baseline", "zero"), ("ar", "ar"), ("trend", "trend"), ("e1", "e1"), ("e2", "e2"))}
    events = {}
    for event in ("up", "down"):
        y = bt[f"y_{event}"].astype(int).values
        events[event] = {"base_rate": _r(y.mean(), 3), "events": int(y.sum()),
                         **{f"{name}_{m}": _r(fn(y, bt[col].values), 3) if y.sum() else None
                            for m, col in (("e1", f"p_{event}"), ("ar", f"p_{event}_ar"))
                            for name, fn in (("pr_auc", average_precision_score), ("brier", brier_score_loss))}}
    return {"from": str(bt["t"].min()), "to": str(bt["t"].max()), "n": int(len(bt)), "mae": mae,
            "skill": _r(1 - mae["e2"] / mae["baseline"], 3) if mae["baseline"] else None,
            "skill_vs_ar": _r(1 - mae["e2"] / mae["ar"], 3) if mae["ar"] else None, "events": events}


# ── 최신 결정월 ───────────────────────────────────────────────────────────

def latest_month(df: pd.DataFrame) -> pd.Period:
    n_regions = df["region"].nunique()
    complete = df.groupby("결정월")["R_last"].apply(lambda s: bool(s.notna().sum() == n_regions))
    return complete[complete].index.max()


def carry_forward(d: rolling.Design, t: pd.Period) -> tuple[pd.DataFrame, dict, list]:
    """결정월 t 행의 빈 설명변수를 같은 지역의 최근 값(최대 MAX_CARRY 개월 전)으로 채운다 → (특성 행, {변수: 거슬러 간 개월}, 남은 빈 변수)."""
    df, X = d.df, d.X
    te = df.index[df["결정월"] == t]
    Xte = X.loc[te].copy()
    carried, missing = {}, []
    for c in d.expl:
        for i in te[Xte[c].isna().values]:
            region = df.at[i, "region"]
            for k in range(1, MAX_CARRY + 1):
                prev = df.index[(df["region"] == region) & (df["결정월"] == t - k)]
                if len(prev) and pd.notna(X.at[prev[0], c]):
                    Xte.at[i, c] = X.at[prev[0], c]
                    carried[c] = max(carried.get(c, 0), k)
                    break
        if Xte[c].isna().any():
            missing.append(c)
    return Xte, carried, missing


def horizon_entry(row: pd.Series, now: float, h: int, t: pd.Period, stats: dict, band) -> dict:
    reason = None
    if stats["n"] < MIN_TEST:
        reason = f"백테스트에서 비교한 시점이 {stats['n']}개로, 기준인 {MIN_TEST}개보다 적습니다."
    elif stats["skill"] is None or stats["skill"] <= 0:
        reason = f"백테스트 기간에 {h}개월 오차가 직전 값 유지보다 작지 않았습니다."
    elif band is None or not np.isfinite(row["e2"]) or not np.isfinite(now):
        reason = "예측값이나 80% 범위를 만들 자료가 부족합니다."
    entry = {"h": h, "target_period": str(t - 1 + h), "published": reason is None, "reason": reason,
             "change_pct": None, "lo_pct": None, "hi_pct": None, "point": None, "lo": None, "hi": None,
             "p_up": None, "p_down": None, "alert": None, "backtest": stats}
    if reason is None:
        change, lo, hi = row["e2"], row["e2"] + band[0], row["e2"] + band[1]
        p_up, p_down = float(row["p_up"]), float(row["p_down"])
        alert = "up" if p_up >= ALERT_P and p_up >= p_down else "down" if p_down >= ALERT_P else "mid"
        entry.update({"change_pct": _r(change, 2), "lo_pct": _r(lo, 2), "hi_pct": _r(hi, 2),
                      "point": _r(now * (1 + change / 100), 2), "lo": _r(now * (1 + lo / 100), 2), "hi": _r(now * (1 + hi / 100), 2),
                      "p_up": _r(p_up, 3), "p_down": _r(p_down, 3), "alert": alert,
                      "models": {"e1": _r(row["e1"], 2), "trend": _r(row["trend"], 2), "ar": _r(row["ar"], 2),
                                 **{m: _r(row[m], 2) for m in ("rf", "et", "xgb")}}})
    return entry


# ── 전체 ─────────────────────────────────────────────────────────────────

def forecast(table: pd.DataFrame, *, source: dict, decision_month: str | None = None, window: int = WINDOW,
             horizons=HORIZONS, eval_start: str = EVAL_START, quick: bool = False, log=print) -> tuple[dict, dict]:
    """입력표 → (결과 JSON, {h: 백테스트 표}). decision_month 를 주면 그 결정월을 최신으로 본다(비교·재현용)."""
    d = rolling.design(table)
    t = pd.Period(decision_month, "M") if decision_month else latest_month(d.df)
    if decision_month:
        for h in horizons:    # 그 결정월에 아직 몰랐던 정답(s > t−h)은 지운다 → 백테스트도 그 결정월에서 본 것과 같아진다
            d.df.loc[d.df["결정월"] > t - h, f"G{h}"] = np.nan
    Xte, carried, missing = carry_forward(d, t)
    log(f"입력표 {d.df.shape}, 설명변수 {len(d.expl)}, 최신 결정월 {t} (지수 기준 {t - 1}), "
        f"최근 값으로 채운 변수 {len(carried)}, 남은 빈 변수 {len(missing)}")

    backtests, live, train = {}, {}, {}
    for h in horizons:
        bt = rolling.backtest(d, h, window, eval_start, quick, log=log)
        backtests[h] = bt
        live[h], train[h] = rolling.fit_predict(d, t, h, window, Xte, quick)
        log(f"  h={h}: 백테스트 {backtests[h]['t'].min()}~{backtests[h]['t'].max()} {len(backtests[h])}건, "
            f"최신 예측 학습 {train[h]['from']}~{train[h]['to']}")

    now = d.df.loc[d.df["결정월"] == t].set_index("region")["R_last"]
    present = set(d.df["region"])
    order = [r for r in SIDO if r in present] + sorted(present - set(SIDO))
    regions = []
    for region in order:
        entries = []
        for h in horizons:
            g = backtests[h][backtests[h]["region"] == region]
            row = live[h].set_index("region").loc[region]
            entries.append(horizon_entry(row, float(now[region]), h, t, region_stats(g, h), band_of((g["y"] - g["e2"]).values)))
        regions.append({"region": region, "now": _r(now[region], 2), "horizons": entries})

    summary = {}
    for h in horizons:
        open_regions = [r["region"] for r in regions for e in r["horizons"] if e["h"] == h and e["published"]]
        bt = backtests[h]
        summary[str(h)] = {
            "target_period": str(t - 1 + h), "published": len(open_regions),
            "withheld": [r["region"] for r in regions if r["region"] not in open_regions],
            "up": [r["region"] for r in regions for e in r["horizons"] if e["h"] == h and e["alert"] == "up"],
            "down": [r["region"] for r in regions for e in r["horizons"] if e["h"] == h and e["alert"] == "down"],
            "backtest": pooled_stats(bt), "alert_record": alert_record(bt[bt["region"].isin(open_regions)]),
            "train": train[h],
        }

    result = {
        "schema": SCHEMA,
        "model_version": MODEL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {**source, "quick": quick},
        "target": "V001", "label": "아파트 월세통합가격지수",
        "decision_month": str(t), "base_period": str(t - 1), "horizons": list(horizons),
        "model": {
            "name": "E2", "spec": "RF·ET·XGB 평균과 단순추세(h × 직전 1개월 변화)를 반씩 섞은 변화율, 급등·급락 확률은 RF·ET·XGB 확률 평균",
            "window_years": window, "n_features": len(d.expl), "features": d.expl, "policy_features": False,
            "baseline": "직전 값 유지(변화 0)", "event_threshold_pct": {"up": rolling.THR_UP, "down": rolling.THR_DN},
            "research": "노경수, DFMBA final-model-v4 10차 (ee2d0be)",
        },
        "rules": {
            "publish": f"백테스트({eval_start} 이후 결정월)에서 지역별 E2 오차(MAE)가 직전 값 유지보다 작고 비교 시점이 {MIN_TEST}개 이상인 지역만 공개",
            "band": f"그 지역 백테스트 오차(실제 − E2)의 {int(BAND_Q[0] * 100)}%·{int(BAND_Q[1] * 100)}% 분위를 예측값에 더한 80% 범위",
            "alert": f"급등(+{rolling.THR_UP:g}% 이상)·급락({rolling.THR_DN:g}% 이하) 확률이 {ALERT_P:g} 이상이면 경보",
        },
        "carried_features": [{"feature": c, "months": k} for c, k in sorted(carried.items())],
        "missing_features": missing,
        "regions": regions,
        "summary": summary,
        "notes": [n for n in [
            "연구 모형의 결과이며 확정된 전망이 아닙니다.",
            "변화율은 마지막으로 공표된 달의 지수 대비 h개월 뒤 달의 지수 변화(%)입니다.",
            "공개는 백테스트에서 직전 값 유지보다 오차가 작았다는 뜻이며, 예측이 정확하다는 뜻이 아닙니다.",
            "정책기조 변수는 아직 넣지 않았습니다.",
            f"최신 결정월에 아직 공표되지 않은 설명변수 {len(carried)}개는 최근 값(최대 {MAX_CARRY}개월 전)을 그대로 썼습니다." if carried else None,
        ] if n],
    }
    return result, backtests
