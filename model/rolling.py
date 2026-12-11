"""학습 — DFMBA analysis/rolling_models.py 에서 10차 최종 모형(E2 변화율, E1 급등·급락 확률)에 쓰는 부분만 옮겼다.

결정월 t 마다 정답이 확정된 직전 W년 행(결정월 s ≤ t−h, 17개 시도)으로 새로 학습해 t 의 17개 시도를 예측한다.
  특성   모멘텀 past1·3·6 + 설명변수 47열 + 지역 더미(AR 은 모멘텀만). 빈칸은 학습창 중앙값으로 채운다
  회귀   y = G_h(%). AR(Ridge) · RF · ET · XGB, 참고로 직전 값 유지(0) · 단순추세(h × past1)
  분류   급등 G_h ≥ +1, 급락 G_h ≤ −1. AR(Logit) · RF · ET · XGB. 학습창 양성·음성이 MIN_POS 미만이면 모두 학습창 기준율
  결합   E1 = RF·ET·XGB 평균, E2 = 0.5·E1 + 0.5·단순추세 (ensemble_eval.py 의 'E2_트리+추세')
하이퍼파라미터와 시드는 연구와 같다(튜닝 없음). 연구가 비교용으로만 쓴 Ridge·Logit(전체 특성)은 뺐다 — 모형마다 따로 만들고
시드를 고정하므로 빼도 나머지 예측은 바뀌지 않는다.
"""

from dataclasses import dataclass
import time

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 10
THR_UP, THR_DN = 1.0, -1.0
MIN_POS = 5
N_TARGET_COLUMNS = 11            # region · 결정월 · 구간 · R_last · past1·3·6 · G3 · r3 · G6 · r6, 그 뒤가 설명변수
MOMENTUM = ["past1", "past3", "past6"]
TREES = ["RF", "ET", "XGB"]


@dataclass
class Design:
    df: pd.DataFrame             # 입력표(결정월은 Period)
    X: pd.DataFrame              # 특성 표(모멘텀 + 설명변수 + 지역 더미)
    feats: dict                  # {'ar': 모멘텀, 'full': 전체}
    expl: list                   # 설명변수 열 이름


def design(table: pd.DataFrame) -> Design:
    """입력표 → 학습용 표 (rolling_models.load 와 같음)."""
    df = table.reset_index(drop=True).copy()
    df["결정월"] = pd.PeriodIndex(df["결정월"], freq="M")
    expl = list(df.columns[N_TARGET_COLUMNS:])
    dummies = pd.get_dummies(df["region"], prefix="R", dtype=float)
    X = pd.concat([df[MOMENTUM + expl], dummies], axis=1)
    return Design(df, X, {"ar": MOMENTUM, "full": MOMENTUM + expl + list(dummies.columns)}, expl)


def models(task: str, quick: bool = False) -> dict:
    """{이름: (특성 집합, 추정기 생성 함수)}. quick 은 나무 100개(점검용)."""
    from xgboost import XGBClassifier, XGBRegressor
    n_tree = 100 if quick else 300
    tree_kw = dict(n_estimators=n_tree, min_samples_leaf=5, max_features=0.5, n_jobs=-1, random_state=SEED)
    xgb_kw = dict(n_estimators=n_tree, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                  random_state=SEED, n_jobs=4, verbosity=0)
    imp = lambda: SimpleImputer(strategy="median")  # noqa: E731
    alphas = np.logspace(-2, 3, 11)
    if task == "reg":
        return {"AR": ("ar", lambda: make_pipeline(imp(), StandardScaler(), RidgeCV(alphas=alphas))),
                "RF": ("full", lambda: make_pipeline(imp(), RandomForestRegressor(**tree_kw))),
                "ET": ("full", lambda: make_pipeline(imp(), ExtraTreesRegressor(**tree_kw))),
                "XGB": ("full", lambda: make_pipeline(imp(), XGBRegressor(**xgb_kw)))}
    return {"AR": ("ar", lambda: make_pipeline(imp(), StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))),
            "RF": ("full", lambda: make_pipeline(imp(), RandomForestClassifier(**tree_kw))),
            "ET": ("full", lambda: make_pipeline(imp(), ExtraTreesClassifier(**tree_kw))),
            "XGB": ("full", lambda: make_pipeline(imp(), XGBClassifier(**xgb_kw, eval_metric="logloss")))}


def train_index(d: Design, t: pd.Period, h: int, W: int) -> pd.Index:
    """결정월 t 의 학습 행: s ≤ t−h 이고 정답 G_h 가 있는 직전 W년, 결정월·지역 순."""
    y = d.df[f"G{h}"]
    s_hi = t - h
    s_lo = s_hi - 12 * W + 1
    mask = ((d.df["결정월"] >= s_lo) & (d.df["결정월"] <= s_hi)).values & y.notna().values
    return d.df.loc[d.df.index[mask]].sort_values(["결정월", "region"]).index


def fit_predict(d: Design, t: pd.Period, h: int, W: int, Xte: pd.DataFrame, quick: bool = False,
                explain: bool = False) -> tuple[pd.DataFrame, dict]:
    """결정월 t 에서 학습하고 Xte(그 달 17개 시도 행)를 예측한다. 결과 열: region · zero · trend · ar · rf · et · xgb · e1 · e2 ·
    p_up · p_up_ar · p_down · p_down_ar. 둘째 값은 학습 정보(행 수, 결정월 범위, 기준율 대체 여부).
    explain 이면 E2 의 동인별 기여(c_base · c_<동인>, model/drivers.py)도 붙인다. 행마다 c_ 열의 합 = e2."""
    tr = train_index(d, t, h, W)
    y = d.df[f"G{h}"]
    ytr = y.loc[tr].values
    out = pd.DataFrame({"region": d.df.loc[Xte.index, "region"].values}, index=Xte.index)
    out["zero"] = 0.0
    out["trend"] = h * d.df.loc[Xte.index, "past1"].values
    fitted = {}
    for name, (fs, make) in models("reg", quick).items():
        fitted[name] = make().fit(d.X.loc[tr, d.feats[fs]].values, ytr)
        out[name.lower()] = fitted[name].predict(Xte[d.feats[fs]].values)
    out["e1"] = out[["rf", "et", "xgb"]].mean(axis=1)
    out["e2"] = 0.5 * out["e1"] + 0.5 * out["trend"]
    if explain:
        from model import drivers
        F = d.feats["full"]
        parts = drivers.e2_contributions(fitted, F, Xte[F].values, d.df.loc[Xte.index, "past1"].values,
                                         float(np.nanmean(d.X.loc[tr, "past1"].values)), h)
        for c in parts.columns:
            out[f"c_{c}"] = parts[c].values
    fallback = {}
    for event, key, positive in (("up", "p_up", y >= THR_UP), ("down", "p_down", y <= THR_DN)):
        ytr_bin = positive.loc[tr].values.astype(int)
        base_rate = float(ytr_bin.mean()) if len(ytr_bin) else np.nan
        if ytr_bin.sum() < MIN_POS or len(ytr_bin) - ytr_bin.sum() < MIN_POS:
            out[key], out[key + "_ar"], fallback[event] = base_rate, base_rate, True
            continue
        probs = {}
        for name, (fs, make) in models("clf", quick).items():
            probs[name] = make().fit(d.X.loc[tr, d.feats[fs]].values, ytr_bin).predict_proba(Xte[d.feats[fs]].values)[:, 1]
        out[key] = np.mean([probs[m] for m in TREES], axis=0)
        out[key + "_ar"] = probs["AR"]
        fallback[event] = False
    info = {"rows": int(len(tr)), "from": str(t - h - 12 * W + 1), "to": str(t - h), "fallback": fallback}
    return out, info


def first_full(h: int, W: int, y0: pd.Period) -> pd.Period:
    """학습창 W년이 처음 꽉 차는 평가 결정월 = y0 + 12W − 1 + h (rolling_models.first_full)."""
    return y0 + 12 * W - 1 + h


def backtest(d: Design, h: int, W: int, start: str, quick: bool = False, log=print, explain: bool = False) -> pd.DataFrame:
    """평가 결정월(start 이후, 창이 꽉 찬 달부터)마다 표본 외 예측. 행 = 결정월 × 지역, 열 = t · region · y · y_up · y_down + fit_predict 열."""
    y = d.df[f"G{h}"]
    months = sorted(d.df.loc[y.notna(), "결정월"].unique())
    if not months:
        return pd.DataFrame()
    first = max(pd.Period(start, "M"), first_full(h, W, months[0]))
    test = [m for m in months if m >= first]
    rows, t0 = [], time.time()
    for i, t in enumerate(test):
        if len(train_index(d, t, h, W)) < 17 * 12:
            continue
        te = d.df.index[(d.df["결정월"] == t).values]
        pred, _ = fit_predict(d, t, h, W, d.X.loc[te], quick, explain)
        pred.insert(0, "t", str(t))
        pred.insert(2, "y", y.loc[te].values)
        pred["y_up"] = (y.loc[te] >= THR_UP).astype(int).values
        pred["y_down"] = (y.loc[te] <= THR_DN).astype(int).values
        rows.append(pred)
        if log and i % 12 == 0:
            log(f"  h={h}: {t} ({i + 1}/{len(test)}) {time.time() - t0:.0f}s")
    return pd.concat(rows).sort_values(["t", "region"]).reset_index(drop=True)
