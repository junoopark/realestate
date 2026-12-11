"""동인별 기여도 (model/drivers.py): 기준값 + 동인별 기여의 합 = E2 예측, 동인 분류가 사이트 사전과 같은지, 결과 JSON 칸."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")
pytest.importorskip("xgboost")
pytest.importorskip("shap")

from model import drivers, rolling  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def design():
    return rolling.design(pd.read_csv(FIXTURES / "research_inputs.csv.gz", encoding="utf-8-sig"))


@pytest.mark.parametrize("h", [3, 6])
def test_contributions_add_up_to_the_e2_forecast(design, h):
    d, t = design, pd.Period("2025-12", "M")
    te = d.df.index[(d.df["결정월"] == t).values]
    plain, _ = rolling.fit_predict(d, t, h, 4, d.X.loc[te], quick=True)
    out, _ = rolling.fit_predict(d, t, h, 4, d.X.loc[te], quick=True, explain=True)
    np.testing.assert_allclose(out["e2"], plain["e2"])                       # 설명을 붙여도 예측은 같다
    parts = out[[f"c_{c}" for c in drivers.COLUMNS]]
    np.testing.assert_allclose(parts.sum(axis=1), out["e2"], atol=1e-4)     # 정확한 Shapley 값: 합 = 예측
    assert parts["c_base"].nunique() == 1                                    # 기준값은 그 달 모든 시도에 같다
    assert (parts.drop(columns="c_base").abs().sum(axis=1) > 0).all()


def test_every_feature_has_a_driver_matching_the_site_dictionary(design):
    for feature in design.feats["full"]:
        assert drivers.group_of(feature) in drivers.GROUP_IDS
    site = json.loads((ROOT / "web/src/data/drivers.json").read_text(encoding="utf-8"))
    for v in site["variables"]:
        assert drivers.DRIVER_OF[v["id"]] == v["driver"], v["id"]
    assert {g for g, _ in drivers.GROUPS[:6]} == {x["id"] for x in site["drivers"]}


def test_build_shapes_past_and_forecast_blocks():
    cols = {f"c_{c}": 0.1 for c in drivers.COLUMNS}
    bt = pd.DataFrame([{"t": "2024-01", "region": "서울", "y": 1.5, "e2": 0.9, **cols},
                       {"t": "2024-02", "region": "서울", "y": 0.2, "e2": 0.9, **cols}])
    live = pd.DataFrame([{"region": "서울", "e2": 0.9, **cols}])
    regions = [{"region": "서울", "horizons": [{"h": 6, "published": True}]}]
    out = drivers.build({6: bt}, {6: live}, pd.Period("2026-12", "M"), regions)
    block = out["regions"]["서울"]["6"]
    assert block["past"]["target"] == ["2024-06", "2024-07"]                 # 결정월 t → 지수 t−1 에서 6개월 뒤
    assert block["past"]["residual"] == [0.6, -0.7]
    assert block["forecast"]["target"] == "2027-05" and block["forecast"]["pred"] == 0.9
    assert [g["id"] for g in out["groups"]] == drivers.GROUP_IDS
    withheld = drivers.build({6: bt}, {6: live}, pd.Period("2026-12", "M"), [{"region": "서울", "horizons": [{"h": 6, "published": False}]}])
    assert withheld["regions"]["서울"]["6"]["forecast"] is None             # 공개하지 않는 예측은 나누지도 않는다
