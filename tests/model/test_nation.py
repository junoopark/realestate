"""전국 예측: 17개 시도 예측 변화율의 가중합 (model/predict.py)."""
import numpy as np
import pandas as pd

from model import predict


def synthetic(months=90, seed=0):
    """시도 4곳과, 고정 가중치로 월간 변화를 합친 전국 지수."""
    rng = np.random.default_rng(seed)
    periods = pd.period_range("2019-01", periods=months, freq="M")
    regions = ["서울", "부산", "경기", "세종"]
    true = pd.Series([0.3, 0.2, 0.5, 0.0], index=regions)
    change = pd.DataFrame(rng.normal(0.2, 0.4, (months, 4)), index=periods, columns=regions)
    levels = 100 * np.exp(change.cumsum() / 100)
    nation = 100 * np.exp((change @ true).cumsum() / 100)
    return levels, nation, true


def test_weights_recover_the_fixed_combination_using_only_known_months():
    levels, nation, true = synthetic()
    upto = levels.index[70]
    w = predict.nation_weights(levels, nation, upto)
    assert np.allclose(w.values, true.values, atol=1e-3) and abs(w.sum() - 1) < 1e-6
    # upto 뒤의 자료를 바꿔도 가중치는 같다 (그때 알던 자료만 쓴다)
    later = nation.copy()
    later[later.index > upto] *= 1.5
    assert np.allclose(predict.nation_weights(levels, later, upto).values, w.values)
    # 자료가 모자라면 None
    assert predict.nation_weights(levels, nation, levels.index[10]) is None


def test_nation_backtest_combines_sido_rows_and_targets_the_nation_index():
    levels, nation, true = synthetic()
    h, t = 3, levels.index[75] + 1           # 결정월 t: 지수 기준 t−1
    rows = pd.DataFrame({"t": str(t), "region": levels.columns, "y": 0.0,
                         **{c: [1.0, 2.0, 3.0, 4.0] for c in predict.NATION_COLUMNS}})
    bt = predict.nation_backtest(rows, levels, nation, h)
    assert len(bt) == 1 and bt.at[0, "region"] == "전국"
    assert abs(bt.at[0, "e2"] - (0.3 * 1 + 0.2 * 2 + 0.5 * 3)) < 1e-3
    assert abs(bt.at[0, "y"] - (nation[t - 1 + h] / nation[t - 1] - 1) * 100) < 1e-9
    # 시도가 하나 빠진 결정월은 합치지 않는다
    assert predict.nation_backtest(rows[rows["region"] != "경기"], levels, nation, h).empty


def test_nation_entry_has_no_probabilities():
    row = pd.Series({"e2": 1.0, "e1": 1.0, "trend": 1.0, "ar": 0.5, "rf": 1.0, "et": 1.0, "xgb": 1.0})
    stats = {"n": 40, "mae": 0.1, "baseline_mae": 0.5, "ar_mae": 0.2, "skill": 0.8, "skill_vs_ar": 0.5, "coverage80": 0.8, "coverage_n": 30}
    entry = predict.horizon_entry(row, 100.0, 3, pd.Period("2026-11", "M"), stats, (-0.2, 0.3))
    assert entry["published"] and entry["change_pct"] == 1.0 and entry["point"] == 101.0
    assert entry["p_up"] is None and entry["p_down"] is None and entry["alert"] is None
