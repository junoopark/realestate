"""예측 지표: 굴림 검증, 공개 규칙, 80% 범위, 경보, 앞날 자료를 쓰지 않는지. 네트워크는 쓰지 않는다.

정답을 아는 모의 자료로 본다. 흐름이 이어지는 지역(월별 변화가 AR(1))은 모델이 직전 값 유지를 이겨야 하고,
무작위 행보 지역은 이길 수 없어야 한다. 길이는 운영 자료와 같은 2016-01 ~ 2026-10 (130개월)이다.
"""

import copy
import functools
import json
import time
import types

import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from app.services import cache, forecast as fc
from app.services.regions import SIDO
from app.services.trend import trend_word

MONTHS = 130
PERIODS = [f"{2016 + m // 12}-{m % 12 + 1:02d}" for m in range(MONTHS)]
AT = {period: place for place, period in enumerate(PERIODS)}
STEADY, NOISE = SIDO[:9], SIDO[9:]            # 모의 자료에서 흐름이 이어지는 지역 9개 · 무작위 행보 지역 8개
SEEDS = (1, 2, 3, 4)
FETCH, LOAD = fc.fetch_panel, fc.load_panel   # 아래 isolated() 가 바꿔 두기 전의 실제 함수


def metric(var, rows, periods=PERIODS, fetched="2026-12-02T22:08:09+00:00"):
    return {"var": var, "label": var, "scope": "sido", "periods": list(periods), "fetched_at": fetched,
            "series": {name: [None if value is None else float(value) for value in values] for name, values in rows.items()}}


def momentum(rng, size, rho=0.95, sigma=0.0015):
    """월별 로그 변화가 AR(1) 로 이어지는 지수: 최근 흐름이 다음 달에도 이어진다."""
    shocks, growth = rng.normal(0, sigma, size), np.zeros(size)
    for t in range(1, size):
        growth[t] = rho * growth[t - 1] + shocks[t]
    return 100 * np.exp(np.cumsum(growth))


def walk(rng, size, sigma=0.0002):
    """무작위 행보: 월별 변화가 서로 무관하다. 어떤 모델도 직전 값 유지를 꾸준히 이길 수 없다."""
    return 100 * np.exp(np.cumsum(rng.normal(0, sigma, size)))


def bundle(rent, rng):
    """목표 지수에 설명 변수 네 개(목표와 무관한 값)를 붙인 지표 묶음."""
    return {"V001": metric("V001", rent),
            "V026": metric("V026", {name: walk(rng, MONTHS, 0.002) for name in SIDO}),
            "V002": metric("V002", {name: walk(rng, MONTHS, 0.002) for name in SIDO}),
            "V005": metric("V005", {name: 100 + rng.normal(0, 3, MONTHS) for name in SIDO}),
            "V032": metric("V032", {name: 100 + rng.normal(0, 3, MONTHS) for name in SIDO})}


@functools.lru_cache(maxsize=None)
def mixed(seed):
    """(지표 묶음, 3개월 뒤 실제 값). 실제 값은 모델에 주지 않고 따로 둔다. 돌려준 값은 고치지 말고 복사해 쓴다."""
    rng = np.random.default_rng(seed)
    full = {name: (momentum if name in STEADY else walk)(rng, MONTHS + 3) for name in SIDO}
    return bundle({name: values[:MONTHS] for name, values in full.items()}, rng), {name: values[-1] for name, values in full.items()}


@functools.lru_cache(maxsize=None)
def noise(seed):
    rng = np.random.default_rng(seed)
    return bundle({name: walk(rng, MONTHS, 0.002) for name in SIDO}, rng)


@functools.lru_cache(maxsize=None)
def computed(seed):
    return fc.compute(mixed(seed)[0])


def by_region(result):
    return {item["region"]: item for item in result["regions"]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(fc, "fetch_panel", lambda: pytest.fail("network must not be used"))
    monkeypatch.setattr(fc, "load_panel", lambda: mixed(1)[0])
    fc._results.clear()
    cache.clear("ai:")


# ── 패널과 계산 식 ────────────────────────────────────────────────────────

def test_panel_is_aligned_by_month_name_not_by_position():
    data = copy.deepcopy(mixed(1)[0])
    gap = AT["2020-05"]
    demand = data["V005"]
    demand["periods"] = PERIODS[:gap] + PERIODS[gap + 1:]                      # 2020-05 가 통째로 빠진 응답
    demand["series"] = {name: values[:gap] + values[gap + 1:] for name, values in demand["series"].items()}
    data["V001"]["series"]["부산"][10] = None
    data["V001"]["series"]["수도권"] = [1.0] * MONTHS                           # 17개 시도가 아닌 이름은 버린다
    for odd in ("2026-13", "99999-01", "2015-12", "2026Q4", None):             # 읽을 수 없거나 범위 밖인 달은 그 칸만 버린다
        data["V001"]["periods"].append(odd)
        for values in data["V001"]["series"].values():
            values.append(555.0)
    panel = fc.build_panel(data)
    assert panel.months == PERIODS and panel.index.shape == (17, MONTHS)
    assert np.isnan(panel.index[SIDO.index("부산"), 10]) and np.isfinite(panel.index).sum() == 17 * MONTHS - 1
    seoul, original = panel.inputs["V005"][0], mixed(1)[0]["V005"]["series"]["서울"]
    assert np.isnan(seoul[gap]) and seoul[gap + 1] == original[gap + 1] and seoul[gap - 1] == original[gap - 1]
    assert panel.lags == {"V026": 0, "V002": 0, "V005": 0, "V032": 0} and panel.pooled


def test_drift_formula():
    y = np.log(100.0) + 0.004 * np.arange(40)[None, :]                         # 매달 0.4% 씩 오르는 지수
    assert np.allclose(fc.drift_change(y, 3, 1.0, 3)[0, 3:], 0.012)            # 그대로 이어지면 3개월에 1.2%
    assert np.allclose(fc.drift_change(y, 6, 0.7, 3)[0, 6:], 0.004 * (0.7 + 0.49 + 0.343))
    assert np.allclose(fc.drift_change(y, 6, 0.85, 1)[0, 6:], 0.004 * 0.85)
    assert np.isnan(fc.drift_change(y, 6, 1.0, 3)[0, :6]).all()                # 6개월이 쌓이기 전에는 예측이 없다


def test_ridge_matches_the_closed_form():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 4)) * [1, 10, 0.1, 5] + [0, 3, -2, 100]
    y = 0.5 + X @ [0.2, -0.03, 1.5, 0.0] + rng.normal(0, 0.01, 400)
    mean, scale, intercept, (loose, tight) = fc.ridge_path(X, y, (1e-9, 1e4))
    assert np.allclose(mean, X.mean(0)) and np.allclose(scale, X.std(0)) and np.isclose(intercept, y.mean())
    Z = (X - mean) / scale
    assert np.allclose(loose, np.linalg.lstsq(Z, y - y.mean(), rcond=None)[0], atol=1e-8)   # 벌점이 없으면 최소제곱과 같다
    padded = np.linalg.lstsq(np.vstack([Z, 100 * np.eye(4)]), np.append(y - y.mean(), np.zeros(4)), rcond=None)[0]
    assert np.allclose(tight, padded)                                          # 릿지 = 벌점 행(√λ = 100)을 덧붙인 최소제곱
    assert np.abs(tight).sum() < 0.1 * np.abs(loose).sum()                     # 벌점이 크면 계수가 0 쪽으로 준다
    flat = np.column_stack([X[:, 0], np.full(400, 7.0)])                       # 움직이지 않는 변수는 계수 0
    assert fc.ridge_path(flat, y, (1.0,))[3][0][1] == 0


def test_features_at_month_t_read_only_values_up_to_t():
    data = copy.deepcopy(mixed(1)[0])
    for var in ("V005", "V032"):                                               # 수급 지표가 한 달 늦게 공표된 경우
        data[var]["periods"] = PERIODS[:-1]
        data[var]["series"] = {name: values[:-1] for name, values in data[var]["series"].items()}
    panel = fc.build_panel(data)
    assert panel.lags == {"V026": 0, "V002": 0, "V005": 1, "V032": 1}
    features, t, row = fc.build_features(panel), AT["2024-03"], SIDO.index("대구")
    rent, jeonse, sale = (np.log(panel.index[row]), np.log(panel.inputs["V026"][row]), np.log(panel.inputs["V002"][row]))
    demand, jeonse_demand = panel.inputs["V005"][row], panel.inputs["V032"][row]
    expected = [rent[t] - rent[t - 1], rent[t] - rent[t - 3], rent[t] - rent[t - 6], rent[t] - rent[t - 12],
                jeonse[t] - jeonse[t - 3], sale[t] - sale[t - 3],
                (demand[t - 1] - 100) / 100, (demand[t - 1] - demand[t - 4]) / 100, (jeonse_demand[t - 1] - 100) / 100]
    assert np.allclose(features[row, t], expected) and features.shape == (17, MONTHS, len(fc.FEATURES))
    assert np.isfinite(features[:, -1]).all()                                  # 늦은 변수를 밀어 써서 기준 월에도 값이 있다
    assert np.isnan(features[:, 11]).any() and np.isfinite(features[:, 13:]).all()


# ── 앞날 자료를 쓰지 않는지 ───────────────────────────────────────────────

def changed_after(data, t):
    """자리 t 보다 뒤의 값을 모두 바꾼 사본."""
    other = copy.deepcopy(data)
    for item in other.values():
        for values in item["series"].values():
            for place in range(t + 1, len(values)):
                values[place] = values[place] * 1.03 + 2
    return other


def look_ahead(data, t):
    """자리 t 까지의 예측이 t 뒤의 값에 따라 달라지는 후보. 비어 있어야 한다."""
    before, after, found = fc.build_panel(data), fc.build_panel(changed_after(data, t)), []
    for h in fc.HORIZONS:
        one, two = fc.predict_all(before, h), fc.predict_all(after, h)
        assert len(one) == 9 and np.isfinite(one[fc.Spec("pooled-ridge", lam=1.0)][:, AT[fc.EVAL_FROM]:]).all()
        for spec in one:
            if not np.allclose(one[spec][:, :t + 1], two[spec][:, :t + 1], rtol=0, atol=1e-12, equal_nan=True):
                found.append(f"{spec.name} h={h}")
            assert not np.allclose(one[spec][:, t + 1:], two[spec][:, t + 1:], rtol=0, atol=1e-12, equal_nan=True)   # 뒤의 예측은 달라져야 한다
    return found


@pytest.mark.parametrize("month", ["2019-01", "2021-06", "2023-01", "2025-09", "2026-09"])
def test_changing_later_values_does_not_change_an_earlier_prediction(month):
    assert look_ahead(mixed(1)[0], AT[month]) == []


def test_a_feature_built_with_next_month_is_caught(monkeypatch):
    honest = fc.build_features

    def leaky(panel):
        features, y = honest(panel), np.log(panel.index)
        features[:, :-1, 0] = y[:, 1:] - y[:, :-1]            # '1개월 변화' 자리에 다음 달의 변화를 넣는다
        return features

    assert abs(fc.compute(noise(1))["model"]["test"]["skill"]) < 0.05
    monkeypatch.setattr(fc, "build_features", leaky)
    found = look_ahead(mixed(1)[0], AT["2023-01"])
    assert found == ["pooled-ridge h=1", "pooled-ridge h=1", "pooled-ridge h=1", "pooled-ridge h=2", "pooled-ridge h=2",
                     "pooled-ridge h=2", "pooled-ridge h=3", "pooled-ridge h=3", "pooled-ridge h=3"]
    # 같은 누수는 다른 길로도 드러난다: 흐름이 없는 자료에서 모델이 직전 값 유지를 크게 이긴다.
    leaked = fc.compute(noise(1))["model"]
    assert leaked["name"] == "pooled-ridge" and leaked["test"]["skill"] > 0.1


def test_each_model_is_fitted_only_on_rows_whose_target_was_already_published(monkeypatch):
    seen, real = [], fc.ridge_path
    monkeypatch.setattr(fc, "ridge_path", lambda X, y, lambdas: seen.append(len(y)) or real(X, y, lambdas))
    panel = fc.build_panel(mixed(1)[0])
    for h in fc.HORIZONS:
        seen.clear()
        fc.predict_all(panel, h)
        # 설명 변수는 12개월 변화가 생기는 자리 12 부터 있다. 예측 시점 t 의 학습 행 = 17개 지역 × (자리 12 ~ t − h).
        assert seen == [17 * (t - h - 12 + 1) for t in range(AT[fc.EVAL_FROM], MONTHS)]


def test_prediction_equals_one_made_with_the_data_cut_at_that_month():
    data = mixed(1)[0]
    full = fc.build_panel(data)
    for month in ("2019-01", "2023-01", "2025-06"):
        t = AT[month]
        cut = {var: metric(var, {name: values[:t + 1] for name, values in item["series"].items()}, PERIODS[:t + 1]) for var, item in data.items()}
        past = fc.build_panel(cut)
        assert past.months[-1] == month
        for h in fc.HORIZONS:
            now, then = fc.predict_all(full, h), fc.predict_all(past, h)
            for spec in now:
                assert np.allclose(now[spec][:, t], then[spec][:, -1], rtol=0, atol=1e-12) and np.isfinite(then[spec][:, -1]).all()


def test_ridge_prediction_matches_a_slow_independent_calculation():
    """자리 계산을 다시 쓰지 않고, 달마다 손으로 행을 모아 맞춘 값과 비교한다."""
    data = mixed(2)[0]
    value = {var: np.array([item["series"][name] for name in SIDO]) for var, item in data.items()}
    rent = np.log(value["V001"])

    def row(r, t):
        return [rent[r, t] - rent[r, t - 1], rent[r, t] - rent[r, t - 3], rent[r, t] - rent[r, t - 6], rent[r, t] - rent[r, t - 12],
                np.log(value["V026"][r, t] / value["V026"][r, t - 3]), np.log(value["V002"][r, t] / value["V002"][r, t - 3]),
                (value["V005"][r, t] - 100) / 100, (value["V005"][r, t] - value["V005"][r, t - 3]) / 100, (value["V032"][r, t] - 100) / 100]

    panel = fc.build_panel(data)
    for h, lam, t in ((3, 1.0, AT["2019-01"]), (3, 10.0, AT["2024-07"]), (1, 0.1, AT["2026-10"]), (2, 1.0, AT["2022-12"])):
        X, y = [], []
        for s in range(12, t - h + 1):                         # 목표(s + h 달의 값)가 t 달까지 공표된 예측 시점만
            for r in range(17):
                X.append(row(r, s))
                y.append(rent[r, s + h] - rent[r, s])
        X, y = np.array(X), np.array(y)
        Z = (X - X.mean(0)) / X.std(0)
        beta = np.linalg.solve(Z.T @ Z + lam * np.eye(9), Z.T @ (y - y.mean()))
        expected = [y.mean() + ((np.array(row(r, t)) - X.mean(0)) / X.std(0)) @ beta for r in range(17)]
        assert np.allclose(fc.predict_all(panel, h)[fc.Spec("pooled-ridge", lam=lam)][:, t], expected, rtol=0, atol=1e-10)


# ── 공개 규칙 ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seed", SEEDS)
def test_regions_with_persistent_momentum_are_published(seed):
    result = computed(seed)
    regions = by_region(result)
    shown = [name for name in STEADY if regions[name]["published"]]
    assert len(shown) >= 8                                    # 흐름이 있어도 43개 시점에서는 한 곳쯤 우연히 질 수 있다
    for name in shown:
        item = regions[name]
        assert item["reason"] is None and item["backtest"]["skill"] > 0 and item["backtest"]["n"] == 43
        assert item["backtest"]["mae"] < item["backtest"]["baseline_mae"]
        assert item["lo"] <= item["point"] <= item["hi"] and item["confidence"] in ("높음", "보통", "낮음") and item["alert"] in ("up", "mid", "down")
        assert [step["period"] for step in item["path"]] == ["2026-11", "2026-12", "2027-01"]
        assert item["path"][-1] == {"period": "2027-01", "point": item["point"], "lo": item["lo"], "hi": item["hi"]}
        assert all(step["lo"] <= step["point"] <= step["hi"] for step in item["path"])
    test = result["model"]["test"]
    assert (test["from"], test["to"], test["n"]) == ("2023-01", "2026-07", 17 * 43) and test["skill"] > 0.3
    assert (result["base_period"], result["target_period"], result["horizon"]) == ("2026-10", "2027-01", 3)
    assert result["model"]["validation"]["from"] == "2019-01" and result["model"]["validation"]["to"] == "2022-12"
    assert result["model"]["validation"]["mae"] == min(row["validation_mae"] for row in result["model"]["candidates"])
    assert len(result["model"]["candidates"]) == 9 and result["model"]["baseline"] == "직전 값 유지"


def test_the_80_percent_range_brackets_the_held_out_truth_about_that_often():
    inside = total = 0
    for seed in SEEDS:
        truth = mixed(seed)[1]
        for name, item in by_region(computed(seed)).items():
            if item["published"]:
                total += 1
                inside += item["lo"] - 0.05 <= truth[name] <= item["hi"] + 0.05      # 응답은 소수 한 자리로 반올림돼 있다
    assert total >= 32 and 0.65 <= inside / total <= 0.95     # 80% 범위다. 모두 맞히는 범위가 아니다
    rates = [computed(seed)["model"]["test"]["coverage80"] for seed in SEEDS]
    assert all(0.70 <= rate <= 0.90 for rate in rates)        # 굴림 검증에서 잰 적중률도 80% 언저리


@pytest.mark.parametrize("seed", SEEDS)
def test_random_walk_regions_are_withheld(seed):
    result = computed(seed)
    regions = by_region(result)
    for name in NOISE:
        item = regions[name]
        assert item["published"] is False and "직전 값 유지보다 오차가 작지 않았습니다" in item["reason"]
        assert item["backtest"]["skill"] < 0 and item["backtest"]["mae"] > item["backtest"]["baseline_mae"] and item["backtest"]["n"] == 43
        assert all(item[key] is None for key in ("point", "lo", "hi", "change_pct", "confidence", "alert", "word"))
        assert all(step["point"] is None and step["lo"] is None and step["hi"] is None for step in item["path"]) and len(item["path"]) == 3
        # 예측만 감춘다. 지금까지의 흐름과 검증 결과는 그대로 보여 준다.
        assert item["now"] == round(mixed(seed)[0]["V001"]["series"][name][-1], 1)
        assert item["history"]["periods"] == PERIODS[-24:] and len(item["history"]["values"]) == 24
        assert [entry["label"] for entry in item["context"]] == ["월세 3개월 변화", "월세 1년 변화", "전세 3개월 변화", "매매 3개월 변화", "월세 수급", "전세 수급"]
    summary = result["summary"]
    assert set(NOISE) <= set(summary["withheld"]) and summary["published"] + len(summary["withheld"]) == 17
    assert set(summary["up"]) | set(summary["down"]) <= {name for name in STEADY if regions[name]["published"]}


@pytest.mark.parametrize("seed", (1, 2))
def test_pure_noise_gives_no_skill_overall(seed):
    """흐름이 없는 자료에서는 모델이 직전 값 유지보다 나을 수 없다. 낫다고 나오면 어딘가에서 앞날 자료가 샌 것이다."""
    result = fc.compute(noise(seed))
    assert abs(result["model"]["test"]["skill"]) < 0.05
    assert result["model"]["validation"]["mae"] > 0.97 * result["model"]["validation"]["baseline_mae"]
    # 지역 하나하나는 skill 이 0 근처에서 흔들려 우연히 0 을 넘기도 한다(공개 규칙의 한계). 넘더라도 크지 않다.
    assert max(item["backtest"]["skill"] for item in result["regions"]) < 0.15


def test_labels_can_be_recomputed_from_the_numbers_in_the_response():
    for result in [computed(seed) for seed in SEEDS] + [fc.compute(noise(1))]:
        json.dumps(result, allow_nan=False)                   # NaN 이나 numpy 값이 섞여 있지 않다
        for item in result["regions"]:
            check = item["backtest"]
            assert item["published"] == (check["skill"] > 0 and check["n"] >= 24)
            if not item["published"]:
                continue
            assert item["confidence"] == ("높음" if check["skill"] >= 0.30 else "보통" if check["skill"] >= 0.10 else "낮음")
            assert item["alert"] == ("up" if item["change_pct"] >= 1.5 else "down" if item["change_pct"] <= -1.0 else "mid")
            assert item["word"] == trend_word(item["change_pct"], 3)      # 동향 평가와 같은 눈금(월평균 변화율)으로 읽는다
            assert abs((item["point"] / item["now"] - 1) * 100 - item["change_pct"]) < 0.2       # 셋 다 반올림한 값이라 조금 다를 수 있다
            assert abs(check["skill"] - (1 - check["mae"] / check["baseline_mae"])) < 0.01


def test_backtest_numbers_match_a_direct_calculation():
    data = mixed(3)[0]
    result = computed(3)
    assert result["model"]["name"] in ("drift", "pooled-ridge") and result["model"]["spec"] in [row["spec"] for row in result["model"]["candidates"]]
    panel = fc.build_panel(data)
    chosen = next(spec for spec in fc.predict_all(panel, 3) if spec.text == result["model"]["spec"])
    pred = fc.predict_all(panel, 3)[chosen]
    first, last = AT["2023-01"], AT["2026-07"]                # 마지막 예측 시점은 3개월 뒤(2026-10)가 공표된 달
    model, naive = [], []
    for row, name in enumerate(SIDO):
        values = np.array(data["V001"]["series"][name])
        moved = [(values[t + 3] / values[t] - 1) * 100 for t in range(first, last + 1)]           # 실제 3개월 변화율(%)
        said = [(np.exp(pred[row, t]) - 1) * 100 for t in range(first, last + 1)]                 # 예측 변화율(%)
        errors = np.abs(np.array(said) - np.array(moved))
        check = by_region(result)[name]["backtest"]
        assert check["mae"] == round(errors.mean(), 4) and check["baseline_mae"] == round(np.abs(moved).mean(), 4)
        assert check["skill"] == round(1 - errors.mean() / np.abs(moved).mean(), 3) and check["n"] == 43
        model += list(errors)
        naive += list(np.abs(moved))
    test = result["model"]["test"]
    assert test["mae"] == round(np.mean(model), 4) and test["baseline_mae"] == round(np.mean(naive), 4)
    assert test["skill"] == round(1 - np.mean(model) / np.mean(naive), 3)
    # 기준 월에서 본 1·2·3개월 뒤 = 지금 값 × exp(그 기간의 예측 로그 변화), 범위 = 그 기간 오차의 10%·90% 분위를 붙인 것
    rent = np.log(np.array([data["V001"]["series"][name] for name in SIDO]))
    errors = {}
    for h in fc.HORIZONS:
        ahead = fc.predict_all(panel, h)[chosen]
        errors[h] = np.full((17, MONTHS), np.nan)
        errors[h][:, AT["2019-01"]:MONTHS - h] = (rent[:, AT["2019-01"] + h:] - rent[:, AT["2019-01"]:MONTHS - h]) - ahead[:, AT["2019-01"]:MONTHS - h]
        for row, name in enumerate(SIDO):
            item = by_region(result)[name]
            if item["published"]:
                point = np.exp(rent[row, -1] + ahead[row, -1])
                low, high = np.quantile(errors[h][row, AT["2019-01"]:MONTHS - h], (0.1, 0.9), method="weibull")
                assert item["path"][h - 1] == {"period": ["2026-11", "2026-12", "2027-01"][h - 1], "point": round(point, 1),
                                               "lo": round(point * np.exp(min(low, 0)), 1), "hi": round(point * np.exp(max(high, 0)), 1)}
    assert sum(item["published"] for item in result["regions"]) >= 8
    # 적중률: 지역별 값과 합친 값이 coverage() 의 결과 그대로다
    in_test = np.arange(MONTHS) >= AT["2023-01"]
    hits, counts = fc.coverage(errors[3], in_test, 3)
    assert list(counts) == [43] * 17 and test["coverage80"] == round(hits.sum() / counts.sum(), 3)
    assert [item["backtest"]["coverage80"] for item in result["regions"]] == [round(hit / 43, 3) for hit in hits]


def test_spec_selection_does_not_see_the_test_window():
    """사양은 선택 구간의 예측 시점(2019-01 ~ 2022-12)만으로 고른다. 그 마지막 목표 달(2023-03)보다 뒤의 값은 선택에 닿지 않는다."""
    data = mixed(4)[0]
    before, after = fc.compute(data), fc.compute(changed_after(data, AT["2023-03"]))
    assert before["model"]["candidates"] == after["model"]["candidates"] and before["model"]["validation"] == after["model"]["validation"]
    assert (before["model"]["name"], before["model"]["spec"]) == (after["model"]["name"], after["model"]["spec"])
    assert before["model"]["test"] != after["model"]["test"]
    earlier = fc.compute(changed_after(data, AT["2023-02"]))                    # 2023-03 은 선택 구간의 마지막 목표 달이다
    assert earlier["model"]["candidates"] != before["model"]["candidates"]


def test_context_shows_latest_values_with_their_own_month():
    data = copy.deepcopy(mixed(1)[0])
    for var in ("V005", "V032"):                                               # 수급 지표는 한 달 늦다
        data[var]["periods"] = PERIODS[:-1]
        data[var]["series"] = {name: values[:-1] for name, values in data[var]["series"].items()}
    result = fc.compute(data)
    rent, jeonse, demand = (data[var]["series"]["인천"] for var in ("V001", "V026", "V005"))
    context = {entry["label"]: entry for entry in by_region(result)["인천"]["context"]}
    assert context["월세 3개월 변화"] == {"label": "월세 3개월 변화", "value": fc._signed((rent[-1] / rent[-4] - 1) * 100) + "%", "period": "2026-10"}
    assert context["월세 1년 변화"]["value"] == f"{(rent[-1] / rent[-13] - 1) * 100:+.1f}%" and abs(rent[-1] / rent[-13] - 1) > 0.001
    assert context["전세 3개월 변화"]["value"] == fc._signed((jeonse[-1] / jeonse[-4] - 1) * 100) + "%" and context["전세 3개월 변화"]["period"] == "2026-10"
    assert context["월세 수급"] == {"label": "월세 수급", "value": f"{demand[-1]:.1f}", "period": "2026-09"}
    assert context["전세 수급"]["period"] == "2026-09" and by_region(result)["인천"]["now"] == round(rent[-1], 1)
    # 회귀를 골랐다면 늦은 지표를 한 달 전 값으로 썼다고 알린다. drift 를 골랐다면 그 지표를 쓰지 않았으므로 알릴 것이 없다.
    told = [note for note in result["notes"] if "늦게 공표" in note]
    assert len(told) == (2 if result["model"]["name"] == "pooled-ridge" else 0)
    assert all("1개월" in note for note in told) and fc._signed(-0.04) == "0.0" and fc._signed(2.05) == "+2.0" and fc._signed(-0.36) == "-0.4"


# ── 80% 범위와 경보 ───────────────────────────────────────────────────────

def test_band_uses_the_10th_and_90th_percentiles_and_always_contains_the_point():
    errors = np.arange(1, 100) / 1000.0 - 0.05                # -0.049 ~ 0.049, 99개
    low, high = fc.band(errors)
    assert np.isclose(low, -0.04) and np.isclose(high, 0.04)  # (n + 1) 기준: 100 × 0.1 = 10번째, 90번째 값
    assert fc.band(np.append(errors, [np.nan, np.nan])) == (low, high)
    assert fc.band(errors[:11]) is None                       # 12개가 안 되면 범위를 만들지 않는다
    assert fc.band(np.linspace(0.01, 0.05, 30))[0] == 0.0     # 늘 낮게 예측했더라도 범위는 예측값에서 시작한다
    assert fc.band(np.linspace(-0.05, -0.01, 30))[1] == 0.0


def test_coverage_uses_only_errors_known_before_each_origin():
    size, h = 60, 3
    errors = np.full((3, size), np.nan)
    errors[:, 10:40] = np.linspace(-0.01, 0.01, 30)           # 예측 시점 10~39: 작은 오차 30개
    errors[0, 40:57] = np.arange(1, 18)                       # 갈수록 더 크게 빗나간다: 그때까지의 오차로는 한 번도 담을 수 없다
    errors[1, 40:57] = 0.001                                  # 늘 범위 안
    errors[2, 40:57] = 0.5                                    # 같은 크기로 계속 빗나간다
    test = np.zeros(size, dtype=bool)
    test[40:] = True                                          # 57~59 는 실제 값이 아직 없는 시점
    hits, counts = fc.coverage(errors, test, h)
    assert list(counts) == [17, 17, 17] and hits[0] == 0 and hits[1] == 17
    # 지역 2: 시점 t 에 알려진 0.5 는 t − 3 까지의 것(t − 42 개)이다. 4개가 알려지는 46 부터 위 끝이 0.5 에 닿는다 → 46~56 의 11번.
    # 3개월의 간격을 두지 않고 직전 달 오차까지 썼다면 44 부터 닿아 13번이 된다.
    assert hits[2] == 11
    late = np.full((1, size), np.nan)
    late[0, 45:57] = 0.0                                      # 알려진 오차가 12개가 되기 전에는 세지 않는다
    assert list(fc.coverage(late, test, h)[1]) == [0]


@pytest.mark.parametrize("change,expected", [(1.5, "up"), (1.4, "mid"), (3.2, "up"), (0.0, "mid"), (-0.9, "mid"), (-1.0, "down"), (-2.5, "down"), (None, None)])
def test_alert_thresholds(change, expected):
    assert fc.alert_of(change) == expected


def test_alert_record_counts_what_was_flagged_and_what_happened():
    said = np.log(1 + np.array([[2.0, 2.0, 0.5, -1.5, -1.5, 0.2, 9.0]]) / 100)       # 예측 변화율(%) → 로그 변화
    real = np.log(1 + np.array([[1.6, 0.3, 1.9, -1.2, 0.0, -2.0, 9.0]]) / 100)       # 3개월 뒤 실제 변화율(%)
    cells = np.array([[True, True, True, True, True, True, False]])                  # 마지막 칸은 세지 않는다
    assert fc.alert_record(said, real, cells) == {"up": {"flagged": 2, "happened": 2, "right": 1},
                                                   "down": {"flagged": 2, "happened": 2, "right": 1}}
    note = next(item for item in computed(1)["notes"] if "검증 기간의 성적" in item)
    assert "급등 경계" in note and "급락 경계" in note and "+1.5%" in note and "-1.0%" in note


@pytest.mark.parametrize("skill,expected", [(0.30, "높음"), (0.299, "보통"), (0.10, "보통"), (0.099, "낮음"), (0.001, "낮음"), (0.0, None), (-0.2, None), (None, None)])
def test_confidence_labels(skill, expected):
    assert fc.confidence_of(skill) == expected


def test_alert_follows_the_forecast_change():
    """꾸준히 오르는 지역 · 내리는 지역 · 거의 그대로인 지역. 매달 변화가 일정하므로 3개월 뒤 변화를 미리 안다."""
    rng = np.random.default_rng(7)
    slope = {name: 0.009 if place < 5 else -0.007 if place < 10 else 0.001 for place, name in enumerate(SIDO)}
    rent = {name: 100 * np.exp(slope[name] * np.arange(MONTHS) + np.cumsum(rng.normal(0, 0.0003, MONTHS))) for name in SIDO}
    base = {name: values[AT["2026-06"]] for name, values in rent.items()}
    result = fc.compute(bundle({name: values / base[name] * 100 for name, values in rent.items()}, rng))
    regions = by_region(result)
    assert result["summary"] == {"published": 17, "withheld": [], "up": SIDO[:5], "down": SIDO[5:10]}
    assert result["unit"] == "지수 (2026.06 = 100)"            # 모든 지역이 100 인 달을 기준 시점으로 읽는다
    for place, name in enumerate(SIDO):
        item = regions[name]
        assert item["alert"] == ("up" if place < 5 else "down" if place < 10 else "mid") and item["confidence"] == "높음"
        # 고른 사양이 변화를 줄여 잡을 수는 있어도(φ < 1) 방향과 크기는 실제 흐름에서 벗어나지 않는다.
        actual = (np.exp(3 * slope[name]) - 1) * 100
        assert 0.6 * abs(actual) - 0.1 <= abs(item["change_pct"]) <= abs(actual) + 0.1 and item["change_pct"] * actual > 0
    assert result["rules"]["alert_up"] == 1.5 and result["rules"]["alert_down"] == -1.0


# ── 자료가 없을 때 ────────────────────────────────────────────────────────

def test_missing_data_is_reported_not_invented():
    data = copy.deepcopy(mixed(1)[0])
    rent = data["V001"]["series"]
    rent["제주"] = [None] * MONTHS                                              # 자료가 아예 없다
    rent["전남"][-2:] = [None, None]                                            # 최근 두 달이 아직 없다
    rent["경남"][:AT["2025-01"]] = [None] * AT["2025-01"]                       # 2025년에야 시작한다
    result = fc.compute(data)
    regions = by_region(result)
    empty, late, short = regions["제주"], regions["전남"], regions["경남"]
    assert not empty["published"] and "지수가 없어" in empty["reason"] and empty["now"] is None
    assert empty["history"]["values"] == [None] * 24 and empty["backtest"] == {"mae": None, "baseline_mae": None, "skill": None, "coverage80": None, "n": 0}
    assert not any(entry["label"].startswith("월세 ") and "수급" not in entry["label"] for entry in empty["context"])
    assert not late["published"] and "2026-10" in late["reason"] and late["now"] is None
    assert late["history"]["values"][-2:] == [None, None] and late["history"]["values"][-3] is not None and late["backtest"]["n"] == 41
    assert not short["published"] and "24개보다 적습니다" in short["reason"] and 0 < short["backtest"]["n"] < 24 and short["now"] is not None
    for item in (empty, late, short):
        assert all(item[key] is None for key in ("point", "lo", "hi", "change_pct", "confidence", "alert"))
    assert {"제주", "전남", "경남"} <= set(result["summary"]["withheld"]) and regions["서울"]["published"]
    assert result["model"]["test"]["n"] < 17 * 43
    json.dumps(result, allow_nan=False)


def test_a_region_missing_the_latest_input_is_withheld_when_the_model_reads_it():
    assert computed(1)["model"]["name"] == "pooled-ridge"
    name = next(region for region in STEADY if by_region(computed(1))[region]["published"])
    data = copy.deepcopy(mixed(1)[0])
    data["V005"]["series"][name][-1] = None                                     # 이 지역만 기준 월의 월세 수급이 아직 없다
    result = fc.compute(data)
    item = by_region(result)[name]
    assert result["model"]["name"] == "pooled-ridge" and fc.build_panel(data).lags["V005"] == 0
    assert not item["published"] and "예측에 쓰는 지표의 최근 값이 없어" in item["reason"]
    assert all(item[key] is None for key in ("point", "lo", "hi", "change_pct", "confidence", "alert"))
    assert item["now"] is not None and item["backtest"]["skill"] > 0 and item["backtest"]["n"] == 43      # 검증은 통과했다. 지금 예측할 재료가 없을 뿐이다
    context = {entry["label"]: entry for entry in item["context"]}
    assert context["월세 수급"]["period"] == "2026-09" and context["전세 수급"]["period"] == "2026-10"
    assert name in result["summary"]["withheld"] and result["summary"]["published"] == computed(1)["summary"]["published"] - 1


def test_candidates_are_compared_only_where_all_of_them_can_predict():
    data = copy.deepcopy(mixed(1)[0])
    for place in range(AT["2020-01"], AT["2021-01"]):                           # 대구의 전세 수급이 2020년 한 해 비어 있다 → 회귀는 그 12칸을 예측하지 못한다
        data["V032"]["series"]["대구"][place] = None
    panel = fc.build_panel(data)
    result, row = fc.backtest(panel), SIDO.index("대구")
    ridge = fc.predict_all(panel, 3)[fc.Spec("pooled-ridge", lam=1.0)]
    assert np.isnan(ridge[row, AT["2020-01"]:AT["2021-01"]]).all() and np.isfinite(ridge[row, AT["2021-01"]])
    assert not result.select[row, AT["2020-01"]:AT["2021-01"]].any()            # drift 는 그 칸을 예측할 수 있지만, 비교에서는 똑같이 뺀다
    assert result.select[row, AT["2019-12"]] and result.select[row, AT["2021-01"]] and result.select.sum() == 17 * 48 - 12
    assert len(result.table) == 9 and all(np.isfinite(item["validation_mae"]) for item in result.table)
    y = np.log(panel.index)
    said, real = np.full(y.shape, np.nan), np.full(y.shape, np.nan)
    said[:, 3:] = y[:, 3:] - y[:, :-3]                                          # drift k=3, φ=1: 지난 3개월의 변화가 그대로
    real[:, :-3] = y[:, 3:] - y[:, :-3]
    by_hand = (100 * np.abs(np.exp(said) - np.exp(real)))[result.select].mean()
    listed = next(item for item in result.table if item["spec"] == fc.Spec("drift", k=3, phi=1.0))
    assert np.isclose(listed["validation_mae"], by_hand, rtol=1e-12)


def test_too_little_data_raises_instead_of_guessing():
    with pytest.raises(fc.NoData):
        fc.compute({})
    data = mixed(1)[0]
    with pytest.raises(fc.NoData):
        fc.compute({"V001": metric("V001", {name: [None] * MONTHS for name in SIDO})})
    short = {var: metric(var, {name: values[:30] for name, values in item["series"].items()}, PERIODS[:30]) for var, item in data.items()}
    with pytest.raises(fc.NoData):                             # 2018-06 까지뿐이면 사양을 고를 구간이 없다
        fc.compute(short)


def test_without_an_input_only_the_drift_candidates_are_compared():
    data = copy.deepcopy({var: item for var, item in mixed(1)[0].items() if var != "V032"})
    data["V005"]["periods"] = PERIODS[:-1]                                      # 남은 수급 지표는 한 달 늦다
    data["V005"]["series"] = {name: values[:-1] for name, values in data["V005"]["series"].items()}
    seoul = data["V001"]["series"]["서울"]
    for place in range(AT["2016-07"], AT["2018-07"]):                           # 2018년 6월까지만 크게 출렁인 지수
        seoul[place] *= 1.06 if place % 2 else 0.94
    result = fc.compute(data)
    assert [row["name"] for row in result["model"]["candidates"]] == ["drift"] * 6 and result["model"]["name"] == "drift"
    assert any("회귀 후보" in note for note in result["notes"]) and len(result["model"]["features"]) == 1
    assert not any("늦게 공표" in note for note in result["notes"])              # drift 는 수급 지표를 읽지 않으므로 알릴 지연이 없다
    assert result["model"]["features"][0].startswith("월세 지수 최근") and by_region(result)["서울"]["now"] is not None
    # drift 는 2016년부터 예측이 있지만, 범위와 적중률에는 굴림 검증을 시작한 2019-01 이후의 오차만 쓴다.
    # 2018년 6월까지의 큰 오차가 섞였다면 서울의 범위가 몇 배로 넓어진다. (2019-01 의 예측은 길어야 2018-07 까지만 돌아본다.)
    panel = fc.build_panel(data)
    chosen = next(spec for spec in fc.predict_all(panel, 3) if spec.text == result["model"]["spec"])
    rent, pred = np.log(panel.index), fc.predict_all(panel, 3)[chosen]
    assert np.isfinite(pred[:, 6:]).all() and by_region(result)["서울"]["published"]
    errors = (rent[0, AT["2019-01"] + 3:] - rent[0, AT["2019-01"]:-3]) - pred[0, AT["2019-01"]:-3]
    low, high = np.quantile(errors, (0.1, 0.9), method="weibull")
    point = np.exp(rent[0, -1] + pred[0, -1])
    seoul = by_region(result)["서울"]
    assert (seoul["point"], seoul["lo"], seoul["hi"]) == (round(point, 1), round(point * np.exp(min(low, 0)), 1), round(point * np.exp(max(high, 0)), 1))
    early = (rent[0, 9:AT["2019-01"] + 3] - rent[0, 6:AT["2019-01"]]) - pred[0, 6:AT["2019-01"]]
    wide = np.quantile(np.concatenate([early, errors]), (0.1, 0.9), method="weibull")
    assert wide[1] - wide[0] > 3 * (high - low) and seoul["hi"] - seoul["lo"] < 2 * 100 * (high - low) + 0.2


def test_change_is_a_simple_percentage_of_the_index():
    """가파르게 오르는 지수에서는 로그 변화(9.0)와 변화율(+9.4%)이 눈에 띄게 다르다. 응답의 change_pct 는 변화율이다."""
    rng = np.random.default_rng(11)
    data = bundle({name: 100 * np.exp(0.03 * np.arange(MONTHS) + np.cumsum(rng.normal(0, 0.0005, MONTHS))) for name in SIDO}, rng)
    result = fc.compute(data)
    panel = fc.build_panel(data)
    chosen = next(spec for spec in fc.predict_all(panel, 3) if spec.text == result["model"]["spec"])
    pred = fc.predict_all(panel, 3)[chosen][:, -1]
    for row, item in enumerate(result["regions"]):
        assert item["published"] and item["alert"] == "up" and 6.0 < item["change_pct"] < 10.0
        assert item["change_pct"] == round((np.exp(pred[row]) - 1) * 100, 1) != round(pred[row] * 100, 1)
        assert abs((item["point"] / item["now"] - 1) * 100 - item["change_pct"]) < 0.2


# ── 캐시와 자료 받기 ──────────────────────────────────────────────────────

def test_result_is_computed_once_per_data_refresh(monkeypatch):
    calls, real = [], fc.compute
    monkeypatch.setattr(fc, "compute", lambda metrics: calls.append(1) or real(metrics))
    first = fc.get_forecast()
    assert fc.get_forecast() is first and len(calls) == 1
    newer = copy.deepcopy(mixed(1)[0])
    newer["V005"]["fetched_at"] = "2026-12-03T22:00:00+00:00"                   # 다시 수집했다
    monkeypatch.setattr(fc, "load_panel", lambda: newer)
    second = fc.get_forecast()
    assert second is not first and len(calls) == 2 and second["data_fetched_at"] == "2026-12-03T22:00:00+00:00"
    revised = copy.deepcopy(newer)
    revised["V001"]["series"]["서울"][-1] *= 1.01                                # 같은 달의 값이 고쳐졌다
    monkeypatch.setattr(fc, "load_panel", lambda: revised)
    assert fc.get_forecast() is not second and len(calls) == 3 and fc.get_forecast() is fc.get_forecast() and len(calls) == 3
    later = time.time() + fc.RESULT_TTL + 1                                    # 6시간이 지나면 다시 계산한다
    monkeypatch.setattr(fc, "time", types.SimpleNamespace(time=lambda: later, perf_counter=time.perf_counter))
    fc.get_forecast()
    assert len(calls) == 4


def test_fetch_reads_the_public_api_and_keeps_sido_series(monkeypatch):
    seen = {}

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"metrics": [{"var": "V001", "scope": "sido", "periods": ["2026-10"], "series": {"서울": [103.9]}},
                                {"var": "V002", "scope": "gu", "periods": ["2026-10"], "series": {"강남구": [101.0]}}]}

    def get(url, **kwargs):
        seen.update(url=url, **kwargs)
        return Reply()

    monkeypatch.setenv("INDICATOR_API_BASE", "https://indicators.example/api/")
    monkeypatch.setattr(fc.requests, "get", get)
    assert list(FETCH()) == ["V001"]
    assert seen["url"] == "https://indicators.example/api/indicators/bundle"
    assert seen["params"] == {"vars": "V001,V026,V002,V005,V032", "start": "2016-01"} and "KHMI-AI" in seen["headers"]["User-Agent"]
    calls = []
    monkeypatch.setattr(fc, "fetch_panel", lambda: calls.append(1) or {"V001": {}})
    assert LOAD() == LOAD() and len(calls) == 1                 # 받은 지표는 15분 동안 다시 받지 않는다
    cache.clear("ai:forecast")


@pytest.mark.parametrize("failure", [requests.ConnectionError("getaddrinfo failed for indicators.example"), ValueError("not json"), KeyError("metrics")])
def test_fetch_failure_becomes_upstream_error(monkeypatch, failure):
    def get(url, **kwargs):
        raise failure

    monkeypatch.setattr(fc.requests, "get", get)
    with pytest.raises(fc.UpstreamError) as caught:
        FETCH()
    assert "example" not in str(caught.value)


# ── 주소 ──────────────────────────────────────────────────────────────────

def test_endpoints(local_database, monkeypatch):
    from app.main import app
    with TestClient(app) as client:
        response = client.get("/api/ai/forecast")
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"target", "label", "unit", "horizon", "base_period", "target_period", "model", "rules", "regions", "summary",
                             "data_fetched_at", "generated_at", "notes"}
        assert (body["target"], body["label"], body["horizon"], body["base_period"], body["target_period"]) == ("V001", "월세통합가격지수", 3, "2026-10", "2027-01")
        assert [item["region"] for item in body["regions"]] == SIDO and body["notes"][0] == "모델 결과이며 확정된 전망이 아닙니다."
        assert set(body["model"]) == {"name", "spec", "features", "baseline", "validation", "test", "candidates"}
        assert set(body["model"]["validation"]) == {"from", "to", "mae", "baseline_mae"}
        assert set(body["model"]["test"]) == {"from", "to", "mae", "baseline_mae", "skill", "coverage80", "n"}
        assert set(body["rules"]) == {"publish", "alert_up", "alert_down", "confidence"}
        assert set(body["regions"][0]) == {"region", "published", "reason", "now", "point", "change_pct", "lo", "hi", "confidence", "alert",
                                           "word", "path", "history", "backtest", "context"}
        assert set(body["regions"][0]["backtest"]) == {"mae", "baseline_mae", "skill", "coverage80", "n"}
        assert set(body["summary"]) == {"published", "withheld", "up", "down"} and body["data_fetched_at"] == "2026-12-02T22:08:09+00:00"
        assert body["regions"] == computed(1)["regions"] and body["summary"] == computed(1)["summary"]
        one = client.get("/ai/forecast", params={"region": "서울"})
        assert one.status_code == 200 and [item["region"] for item in one.json()["regions"]] == ["서울"]
        assert one.json()["summary"] == body["summary"] and one.json()["model"] == body["model"]       # 요약은 언제나 17개 시도 기준
        assert one.json()["generated_at"] == body["generated_at"]                                        # 다시 계산하지 않았다
        unknown = client.get("/ai/forecast", params={"region": "수도권"})
        assert unknown.status_code == 404 and "17개 시도" in unknown.json()["detail"]
        spec = client.get("/api/openapi.json").json()
        assert "/ai/forecast" in spec["paths"] and "ForecastOut" in spec["components"]["schemas"]
        assert "from" in spec["components"]["schemas"]["ForecastWindowOut"]["properties"]

        def down():
            raise fc.UpstreamError("지표 API 에서 자료를 받지 못했습니다.")
        fc._results.clear()
        monkeypatch.setattr(fc, "load_panel", down)
        failed = client.get("/ai/forecast")
        assert failed.status_code == 503 and "khmi" not in failed.text.lower() and "http" not in failed.text.lower()
        monkeypatch.setattr(fc, "load_panel", lambda: {})
        assert client.get("/ai/forecast", params={"region": "부산"}).status_code == 503
