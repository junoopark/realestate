"""동인별 기여도 — E2 변화율 예측을 Shapley 값으로 6개 동인 · 자기 추세 · 지역 특성으로 나눈다.

방법(TreeSHAP, 경로 의존형)
  - RF·ET 는 shap.TreeExplainer(feature_perturbation="tree_path_dependent"), XGB 는 XGBoost 내장 TreeSHAP(pred_contribs).
    둘 다 근사 없이 정확한 Shapley 값이고, 기준값(base) + 특성별 값의 합 = 그 모형의 예측이 정확히 성립한다.
    '변수를 뺀다' = 그 달 학습창(직전 4년)의 분포로 기대값을 낸다. 배경 표본을 따로 뽑지 않아 매번 같은 값이 나온다.
  - E2 = 0.5 · (RF·ET·XGB 평균) + 0.5 · h · past1 이므로 E2 의 Shapley 값 = 0.5 · 세 모형 값의 평균 + 단순추세 항의 값.
    단순추세 항은 past1 하나의 선형식이라 그 Shapley 값은 0.5 · h · (past1 − 학습창 평균 past1) 이고, 나머지는 기준값에 들어간다.
  - 특성 값을 동인별로 더한다. 동인 분류는 사이트의 동인 사전(web/src/data/drivers.json)과 같다.
    월세지수 자신의 과거 변화(past1·3·6)는 '자기 추세', 지역 더미는 '지역 특성'으로 따로 둔다.
연구(DFMBA analysis/shap_eval.py)는 학습창에서 뽑은 100행을 배경으로 한 interventional TreeSHAP 을 썼다.
운영에서는 XGBoost 3.1 과 맞는 shap 판(0.49)이 XGB 의 interventional 계산을 못 하고, 배경 표본에 따라 값이 바뀌지 않게 경로 의존형을 쓴다.

과거: 백테스트 결정월마다 그때 학습한 모형으로 그 달 예측을 나누고, 실제 변화율 − 예측은 '모형 밖 요인'으로 둔다
      → 기준값 + 동인별 기여 + 모형 밖 요인 = 실제 h개월 변화율.
전망: 최신 결정월 예측을 나눈다 → 기준값 + 동인별 기여 = 예측 변화율.
전국: 시도 기여를 전국 예측과 같은 가중치로 더한다(Shapley 값은 선형이라 가중합의 Shapley 값 = Shapley 값의 가중합).
"""

import numpy as np
import pandas as pd

GROUPS = [
    ("demand", "임차수요 압력"),
    ("supply", "주택공급·재고"),
    ("finance", "매매·전세 시장"),
    ("rental", "임대시장 수급"),
    ("trigger", "시장심리"),
    ("macro", "금리·대출·거시경제"),
    ("momentum", "자기 추세"),
    ("region", "지역 특성"),
]
GROUP_IDS = [g for g, _ in GROUPS]

# 변수 → 동인 (web/src/data/drivers.json 의 variables[].driver 와 같게. V078 LTV·DSTI 규제는 사전에 없어 금리·대출 쪽에 둔다)
DRIVER_OF = {
    **dict.fromkeys(["V009", "V010", "V011", "V012", "V013", "V015", "V017"], "demand"),
    **dict.fromkeys(["V021", "V022", "V023", "V024", "V038", "V072", "V076", "V077"], "supply"),
    **dict.fromkeys(["V002", "V003", "V004", "V007", "V026", "V031", "V036"], "finance"),
    **dict.fromkeys(["V001", "V005", "V006", "V032", "V033", "V034", "V035"], "rental"),
    **dict.fromkeys(["V037", "V061", "V062", "V063"], "trigger"),
    **dict.fromkeys(["V043", "V044", "V045", "V046", "V047", "V048", "V049", "V050", "V056", "V057", "V059", "V060",
                     "V064", "V066", "V067", "V069", "V070", "V071", "V074", "V078"], "macro"),
}
METHOD = ("TreeSHAP(경로 의존형, 정확한 Shapley 값): RF·ET 는 shap, XGB 는 XGBoost 내장. "
          "E2 = 0.5·트리 3종 평균 + 0.5·단순추세 의 기여 = 0.5·세 모형 기여의 평균 + 단순추세 항(자기 추세). "
          "기준값은 그 달 학습창(직전 4년)의 평균 예측, 과거의 '모형 밖 요인'은 실제 − 예측")


def group_of(feature: str) -> str:
    if feature in ("past1", "past3", "past6"):
        return "momentum"
    if feature.startswith("R_"):
        return "region"
    var = feature.split("_")[0]
    if var not in DRIVER_OF:
        raise KeyError(f"동인을 모르는 설명변수: {feature}")
    return DRIVER_OF[var]


def tree_shap(name: str, estimator, X: np.ndarray) -> tuple[np.ndarray, float]:
    """적합한 나무 모형의 (행 × 특성 Shapley 값, 기준값). X 는 빈칸을 채운 뒤의 값."""
    if name == "XGB":
        import xgboost as xgb
        contribs = estimator.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)
        return contribs[:, :-1], float(contribs[0, -1])
    import shap
    explainer = shap.TreeExplainer(estimator, feature_perturbation="tree_path_dependent")
    values = explainer.shap_values(X, check_additivity=False)
    return np.asarray(values), float(np.ravel(explainer.expected_value)[0])


def e2_contributions(fitted: dict, features: list[str], X: np.ndarray, past1: np.ndarray, past1_mean: float, h: int) -> pd.DataFrame:
    """fitted = {'RF'|'ET'|'XGB': 적합한 파이프라인(채우기 → 나무)}. 결과 열: base + 동인별 기여(GROUP_IDS). 행 합 = E2 예측."""
    values, bases = [], []
    for name in ("RF", "ET", "XGB"):
        pipe = fitted[name]
        v, b = tree_shap(name, pipe.steps[-1][1], pipe.steps[0][1].transform(X))
        values.append(v)
        bases.append(b)
    tree = np.mean(values, axis=0)
    phi = 0.5 * tree
    j = features.index("past1")
    phi[:, j] += 0.5 * h * (past1 - past1_mean)
    out = pd.DataFrame({"base": 0.5 * float(np.mean(bases)) + 0.5 * h * past1_mean}, index=range(len(X)))
    groups = np.array([group_of(f) for f in features])
    for g in GROUP_IDS:
        out[g] = phi[:, groups == g].sum(axis=1)
    return out


# ── 결과 JSON 의 drivers 칸 ───────────────────────────────────────────────

COLUMNS = ["base", *GROUP_IDS]


def _r(values, digits=3):
    return [None if v is None or not np.isfinite(v) else round(float(v), digits) for v in values]


def _target(t: str, h: int) -> str:
    return str(pd.Period(t, "M") - 1 + h)


def region_block(bt: pd.DataFrame, live_row: pd.Series | None, h: int, t: pd.Period, published: bool) -> dict:
    """한 지역 · 한 기간: 과거(백테스트 결정월마다) + 전망(최신 결정월)."""
    g = bt.sort_values("t")
    past = {"t": list(g["t"].astype(str)), "target": [_target(x, h) for x in g["t"].astype(str)],
            "y": _r(g["y"]), "pred": _r(g["e2"]), "base": _r(g["c_base"]),
            "c": {k: _r(g[f"c_{k}"]) for k in GROUP_IDS}, "residual": _r(g["y"] - g["e2"])}
    forecast = None
    if live_row is not None and published:
        forecast = {"t": str(t), "target": str(t - 1 + h), "pred": _r([live_row["e2"]])[0], "base": _r([live_row["c_base"]])[0],
                    "c": {k: _r([live_row[f"c_{k}"]])[0] for k in GROUP_IDS}}
    return {"past": past, "forecast": forecast}


def build(backtests: dict, live: dict, t: pd.Period, regions: list[dict], nation_rows: dict | None = None) -> dict:
    """backtests/live = {h: 표(c_base · c_<동인> 열 포함)}. regions = 결과 JSON 의 regions(공개 여부를 읽는다).
    nation_rows = {h: (전국 백테스트 기여 표, 전국 최신 기여 행 | None, 공개 여부)}."""
    published = {(r["region"], e["h"]): bool(e["published"]) for r in regions for e in r["horizons"]}
    out = {}
    for r in regions:
        region = r["region"]
        blocks = {}
        for h in backtests:
            bt = backtests[h][backtests[h]["region"] == region]
            lv = live[h].set_index("region")
            blocks[str(h)] = region_block(bt, lv.loc[region] if region in lv.index else None, h, t, published.get((region, h), False))
        out[region] = blocks
    if nation_rows:
        out["전국"] = {str(h): region_block(bt, row, h, t, pub) for h, (bt, row, pub) in nation_rows.items()}
    return {"method": METHOD, "groups": [{"id": g, "name": n} for g, n in GROUPS], "regions": out}


def combine_contributions(rows: pd.DataFrame, weights: pd.Series) -> dict | None:
    """한 결정월의 시도 기여 행 → 가중합(전국). 가중치가 있는 시도가 하나라도 빠지면 None."""
    g = rows.set_index("region")
    if not set(weights.index) <= set(g.index):
        return None
    return {c: float(weights @ g.loc[weights.index, c]) for c in ["e2", *[f"c_{k}" for k in COLUMNS]]}
