"""연구 모형 학습 재현 — 연구 입력표를 그대로 넣었을 때 결정월 두 개의 개별 모형 예측이 연구 결과(모형결과_10차, 학습창 4년)와 같은지,
그리고 공개 규칙·범위·최근값 채우기가 설계대로인지 본다. 고정 자료는 tests/model/make_fixtures.py 로 만든다.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")
pytest.importorskip("xgboost")

from model import predict, rolling  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
ATOL = 1e-6


@pytest.fixture(scope="module")
def research_design():
    return rolling.design(pd.read_csv(FIXTURES / "research_inputs.csv.gz", encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def research_predictions():
    return pd.read_csv(FIXTURES / "research_predictions.csv.gz", encoding="utf-8")


@pytest.mark.parametrize("h,t", [(3, "2023-06"), (3, "2025-12"), (6, "2023-06"), (6, "2025-12")])
def test_individual_models_match_research(research_design, research_predictions, h, t):
    d = research_design
    period = pd.Period(t, "M")
    te = d.df.index[(d.df["결정월"] == period).values]
    mine, info = rolling.fit_predict(d, period, h, 4, d.X.loc[te])
    mine = mine.set_index("region")
    ref = research_predictions[(research_predictions["h"] == h) & (research_predictions["t"] == t)]
    assert info["rows"] == 48 * 17

    reg = ref[ref["task"] == "reg"].pivot(index="region", columns="model", values="pred")
    for ours, theirs in (("ar", "AR(Ridge)"), ("rf", "RF"), ("et", "ET"), ("xgb", "XGB")):
        np.testing.assert_allclose(mine.loc[reg.index, ours], reg[theirs], atol=ATOL, err_msg=f"{ours} h={h} t={t}")

    for task, key in (("up", "p_up"), ("dn", "p_down")):
        clf = ref[ref["task"] == task].pivot(index="region", columns="model", values="pred")
        np.testing.assert_allclose(mine.loc[clf.index, key], clf[rolling.TREES].mean(axis=1), atol=ATOL, err_msg=f"{key} h={h} t={t}")
        np.testing.assert_allclose(mine.loc[clf.index, key + "_ar"], clf["AR(Logit)"], atol=ATOL, err_msg=f"{key}_ar h={h} t={t}")
    np.testing.assert_allclose(mine["e2"], 0.5 * mine[["rf", "et", "xgb"]].mean(axis=1) + 0.5 * h * d.df.loc[te, "past1"].values)


def test_train_rows_use_only_known_answers(research_design):
    d = research_design
    t = pd.Period("2024-01", "M")
    rows = d.df.loc[rolling.train_index(d, t, 6, 4)]
    assert rows["결정월"].max() == t - 6
    assert rows["결정월"].min() == t - 6 - 47
    assert rows["G6"].notna().all()


def test_band_needs_twelve_errors():
    assert predict.band_of(np.arange(11.0)) is None
    lo, hi = predict.band_of(np.arange(11.0).tolist() + [np.nan, 11.0])
    assert lo == pytest.approx(1.1) and hi == pytest.approx(9.9)


def test_band_coverage_is_out_of_sample():
    t = pd.period_range("2021-01", periods=30, freq="M").astype(str)
    g = pd.DataFrame({"t": t, "y": np.arange(30.0), "e2": 0.0})
    hit, n = predict.band_coverage(g, 3)
    assert n == 16                                # 범위에는 결정월 t−3 까지의 오차 12개가 필요해 15번째 달부터 잰다
    assert hit == 0                               # 오차가 계속 커지는 계열이라 과거 오차의 범위에 들지 않는다


def _stats(n=40, skill=0.2):
    return {"n": n, "skill": skill}


def test_publish_rules():
    row = pd.Series({"e2": 1.0, "e1": 1.2, "trend": 0.8, "ar": 0.5, "rf": 1.0, "et": 1.1, "xgb": 1.5, "p_up": 0.6, "p_down": 0.1})
    t = pd.Period("2026-11", "M")
    ok = predict.horizon_entry(row, 100.0, 3, t, _stats(), (-0.5, 0.7))
    assert ok["published"] and ok["target_period"] == "2027-01"
    assert ok["point"] == 101.0 and ok["lo"] == 100.5 and ok["hi"] == 101.7
    assert ok["alert"] == "up"
    assert not predict.horizon_entry(row, 100.0, 3, t, _stats(n=20), (-0.5, 0.7))["published"]
    assert not predict.horizon_entry(row, 100.0, 3, t, _stats(skill=-0.01), (-0.5, 0.7))["published"]
    assert not predict.horizon_entry(row, 100.0, 3, t, _stats(), None)["published"]


def test_carry_forward_fills_from_recent_months_only():
    regions = ["서울", "부산"]
    months = pd.period_range("2026-01", "2026-06", freq="M").astype(str)
    table = pd.DataFrame([(r, m) for r in regions for m in months], columns=["region", "결정월"])
    table["구간"] = "분석"
    for c in ["R_last", "past1", "past3", "past6", "G3", "r3", "G6", "r6"]:
        table[c] = 1.0
    table["V_a"] = [1, 2, 3, 4, np.nan, np.nan] + [1, np.nan, np.nan, np.nan, np.nan, np.nan]
    d = rolling.design(table)
    Xte, carried, missing = predict.carry_forward(d, pd.Period("2026-06", "M"))
    assert Xte["V_a"].tolist()[0] == 4             # 서울: 2달 전 값
    assert np.isnan(Xte["V_a"].tolist()[1])        # 부산: 3달 안에 값이 없다
    assert carried == {"V_a": 2} and missing == ["V_a"]
