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
from scipy.optimize import nnls
from sklearn.metrics import average_precision_score, brier_score_loss

from model import drivers, rolling

SCHEMA = "khmi-research-forecast/1"
MODEL_VERSION = "dfmba10-e2-w4-d1"   # -d1: 결과에 동인별 기여(drivers) 추가 — 예측값은 같다
WINDOW = 4
HORIZONS = (3, 6)
EVAL_START = "2021-01"
MIN_TEST = 24
MIN_BAND = 12
BAND_Q = (0.1, 0.9)
MAX_CARRY = 3
ALERT_P = 0.5
NATION = "전국"
WEIGHT_MONTHS = 60        # 전국 가중치를 추정하는 최근 기간(월간 변화 수)
MIN_WEIGHT_MONTHS = 24
NATION_COLUMNS = ("zero", "trend", "ar", "rf", "et", "xgb", "e1", "e2")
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
        # 전국(시도 예측의 가중합)은 확률이 없다: 시도별 확률은 더해서 만들 수 없다
        p_up, p_down = float(row.get("p_up", np.nan)), float(row.get("p_down", np.nan))
        has_p = np.isfinite(p_up) and np.isfinite(p_down)
        alert = ("up" if p_up >= ALERT_P and p_up >= p_down else "down" if p_down >= ALERT_P else "mid") if has_p else None
        entry.update({"change_pct": _r(change, 2), "lo_pct": _r(lo, 2), "hi_pct": _r(hi, 2),
                      "point": _r(now * (1 + change / 100), 2), "lo": _r(now * (1 + lo / 100), 2), "hi": _r(now * (1 + hi / 100), 2),
                      "p_up": _r(p_up, 3) if has_p else None, "p_down": _r(p_down, 3) if has_p else None, "alert": alert,
                      "models": {"e1": _r(row["e1"], 2), "trend": _r(row["trend"], 2), "ar": _r(row["ar"], 2),
                                 **{m: _r(row[m], 2) for m in ("rf", "et", "xgb")}}})
    return entry


# ── 전국: 17개 시도 예측의 가중합 ─────────────────────────────────────────
# 부동산원 전국 지수는 시도 지수의 가중 결합이다. 시도 지수의 월간 변화로 전국 월간 변화를 맞추는 가중치(음수 없음, 합 1)를
# 그때까지 공표된 자료로 추정하면, 2021~2026 표본 외에서 3개월 변화 오차 0.003%p · 6개월 0.008%p 로 전국 변화를 재현한다.
# 그래서 전국을 따로 학습하지 않고 시도 예측(E2 등 변화율)을 같은 가중치로 더한다. 백테스트도 같은 방법으로 만들어 공개 규칙을 그대로 쓴다.

def sido_levels(df: pd.DataFrame) -> pd.DataFrame:
    """입력표의 R_last(결정월 t 의 t−1 지수) → 행 = 지수 달(PeriodIndex), 열 = 시도."""
    table = df.pivot_table(index="결정월", columns="region", values="R_last")
    table.index = pd.PeriodIndex(table.index, freq="M") - 1
    return table.sort_index()


def nation_weights(levels: pd.DataFrame, nation: pd.Series, upto: pd.Period) -> pd.Series | None:
    """upto 달까지 최근 WEIGHT_MONTHS 개월의 월간 로그 변화로 '전국 변화 ≈ Σ 가중치 × 시도 변화' 를 맞춘 가중치. 자료가 모자라면 None."""
    months = pd.period_range(upto - WEIGHT_MONTHS, upto, freq="M")
    s, n = levels.reindex(months), nation.reindex(months)
    ds = np.log(s).diff().iloc[1:] * 100
    dn = np.log(n).diff().iloc[1:] * 100
    ok = ds.notna().all(axis=1) & dn.notna()
    if ok.sum() < MIN_WEIGHT_MONTHS:
        return None
    a, b = ds[ok].values, dn[ok].values
    w, _ = nnls(np.vstack([a, 1e3 * np.ones(a.shape[1])]), np.append(b, 1e3))   # 마지막 줄: 합 1 (무겁게)
    return pd.Series(w, index=ds.columns)


def combine(rows: pd.DataFrame, weights: pd.Series) -> dict | None:
    """한 결정월의 시도 예측 행(region 열) → 가중합. 가중치가 있는 시도가 하나라도 빠지면 None."""
    g = rows.set_index("region")
    if not set(weights.index) <= set(g.index):
        return None
    return {c: float(weights @ g.loc[weights.index, c]) for c in NATION_COLUMNS if c in g.columns}


def nation_backtest(bt: pd.DataFrame, levels: pd.DataFrame, nation: pd.Series, h: int) -> pd.DataFrame:
    """시도 백테스트 → 전국 백테스트. 결정월 t 의 가중치는 t−1 까지 공표된 지수로만 추정한다(그때 알던 것만)."""
    out = []
    for t, rows in bt.groupby("t"):
        tp = pd.Period(t, "M")
        weights = nation_weights(levels, nation, tp - 1)
        base, target = nation.get(tp - 1), nation.get(tp - 1 + h)
        if weights is None or base is None or target is None or not (np.isfinite(base) and np.isfinite(target)):
            continue
        combined = combine(rows, weights)
        if combined is not None:
            out.append({"t": t, "region": NATION, "y": (target / base - 1) * 100, **combined})
    return pd.DataFrame(out, columns=["t", "region", "y", *NATION_COLUMNS])


def nation_forecast(d: rolling.Design, nation: pd.Series, backtests: dict, live: dict, t: pd.Period, horizons) -> dict | None:
    levels = sido_levels(d.df)
    weights = nation_weights(levels, nation, t - 1)
    now = nation.get(t - 1)
    if weights is None or now is None or not np.isfinite(now):
        return None
    entries = []
    for h in horizons:
        g = nation_backtest(backtests[h], levels, nation, h)
        combined = combine(live[h], weights)
        row = pd.Series(combined if combined is not None else {"e2": np.nan})
        if not len(g):
            g = pd.DataFrame({"t": [], "y": [], "e2": [], "zero": [], "ar": []})
        entries.append(horizon_entry(row, float(now), h, t, region_stats(g, h), band_of((g["y"] - g["e2"]).values)))
    return {"region": NATION, "now": _r(now, 2), "horizons": entries,
            "weights": {r: _r(w, 4) for r, w in weights.sort_values(ascending=False).items() if w >= 5e-5},
            "weights_period": f"{t - 1 - WEIGHT_MONTHS}~{t - 1}"}


def nation_contributions(d: rolling.Design, nation: pd.Series, backtests: dict, live: dict, t: pd.Period, horizons,
                         nation_result: dict) -> dict:
    """전국의 동인별 기여: 시도 기여를 전국 예측과 같은 가중치(결정월마다 그때 알던 지수로 추정)로 더한다.
    → {h: (과거 표: t · y · e2 · c_…, 최신 행 | None, 공개 여부)}"""
    levels = sido_levels(d.df)
    published = {e["h"]: e["published"] for e in nation_result["horizons"]}
    weights_now = nation_weights(levels, nation, t - 1)
    out = {}
    for h in horizons:
        rows = []
        for tm, g in backtests[h].groupby("t"):
            tp = pd.Period(tm, "M")
            w = nation_weights(levels, nation, tp - 1)
            base, target = nation.get(tp - 1), nation.get(tp - 1 + h)
            if w is None or base is None or target is None or not (np.isfinite(base) and np.isfinite(target)):
                continue
            c = drivers.combine_contributions(g, w)
            if c is not None:
                rows.append({"t": tm, "y": (target / base - 1) * 100, **c})
        past = pd.DataFrame(rows, columns=["t", "y", "e2", *[f"c_{k}" for k in drivers.COLUMNS]])
        now = drivers.combine_contributions(live[h], weights_now) if weights_now is not None else None
        out[h] = (past, pd.Series(now) if now else None, bool(published.get(h)))
    return out


# ── 전체 ─────────────────────────────────────────────────────────────────

def forecast(table: pd.DataFrame, *, source: dict, decision_month: str | None = None, window: int = WINDOW,
             horizons=HORIZONS, eval_start: str = EVAL_START, quick: bool = False, log=print,
             nation: pd.Series | None = None) -> tuple[dict, dict]:
    """입력표 → (결과 JSON, {h: 백테스트 표}). decision_month 를 주면 그 결정월을 최신으로 본다(비교·재현용).
    nation(전국 지수, 행 = PeriodIndex)을 주면 시도 예측의 가중합으로 전국 예측(result['nation'])도 낸다."""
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
        bt = rolling.backtest(d, h, window, eval_start, quick, log=log, explain=True)
        backtests[h] = bt
        live[h], train[h] = rolling.fit_predict(d, t, h, window, Xte, quick, explain=True)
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

    nation_result = None
    if nation is not None:
        if decision_month:    # 그 결정월에 몰랐던 전국 지수는 쓰지 않는다
            nation = nation[nation.index <= t - 1]
        nation_result = nation_forecast(d, nation, backtests, live, t, horizons)
        log(f"전국: {'시도 예측 가중합' if nation_result else '가중치를 추정할 자료가 모자라 내지 않음'}")
    contributions = drivers.build(backtests, live, t, regions,
                                  nation_contributions(d, nation, backtests, live, t, horizons, nation_result) if nation_result else None)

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
            "nation": f"전국은 따로 학습하지 않고 17개 시도 예측 변화율을 가중합한다. 가중치는 최근 {WEIGHT_MONTHS}개월 시도·전국 지수의 "
                      "월간 변화로 추정(음수 없음, 합 1)하고, 백테스트도 같은 방법으로 만들어 공개·범위 규칙을 그대로 쓴다. 급등·급락 확률은 내지 않는다",
        },
        "carried_features": [{"feature": c, "months": k} for c, k in sorted(carried.items())],
        "missing_features": missing,
        "regions": regions,
        **({"nation": nation_result} if nation_result else {}),
        "summary": summary,
        "drivers": contributions,
        "notes": [n for n in [
            "연구 모형의 결과이며 확정된 전망이 아닙니다.",
            "변화율은 마지막으로 공표된 달의 지수 대비 h개월 뒤 달의 지수 변화(%)입니다.",
            "공개는 백테스트에서 직전 값 유지보다 오차가 작았다는 뜻이며, 예측이 정확하다는 뜻이 아닙니다.",
            "정책기조 변수는 아직 넣지 않았습니다.",
            f"최신 결정월에 아직 공표되지 않은 설명변수 {len(carried)}개는 최근 값(최대 {MAX_CARRY}개월 전)을 그대로 썼습니다." if carried else None,
        ] if n],
    }
    return result, backtests
