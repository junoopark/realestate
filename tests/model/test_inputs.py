"""연구 모형 입력표 이식 확인 — 서비스 패널(고정 번들)로 만든 입력표가 DFMBA 10차 입력표와 같은지 본다.

고정 자료는 tests/model/make_fixtures.py 로 만든다(번들 2026-12-06, DFMBA ee2d0be). docs/연구모형-이식-설계.md
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from model import inputs, panel, transforms

FIXTURES = Path(__file__).parent / "fixtures"
TOL = {"rtol": 1e-6, "atol": 1e-6}

# 연구 자료(2026-10 수집) 뒤에 공표기관이 고쳤거나 연구 원자료 쪽이 틀린 값. 이 결정월부터만 차이를 허용하고, 그 앞은 같아야 한다.
REVISED = {
    "V006": "2026-06",   # 전월세 실거래 지연 신고분
    "V007": "2026-06",   # 매매 실거래 지연 신고분
    "V012": "2026-08",   # 연구 원자료의 광주·전남 최근 두 달이 0
    "V021": "2025-02",   # 주택건설실적 최근 월 개정(12개월 합이라 결정월 1년에 걸쳐 번진다)
    "V022": "2025-02",
    "V023": "2025-02",
    "V038": "2026-08",   # 연구 원자료 세종 2026-07 미분양이 3716(패널 43)
    "V046": "2026-09",   # 한국은행 M2 최근 월 개정
    "V047": "2020-05",   # 한국은행 가계신용 소급 개정(최대 0.9%)
    "V060": "2026-09",   # 대출태도 2026Q3 갱신(−11 → −17)
    "V069": "2025-10",   # 예금취급기관 가계대출 개정
    "V070": "2026-02",   # 수출금액 개정
}
LOOSE = {"V066": 1e-3, "V074": 1e-4}   # 패널에 반올림해 둔 연결 계열: 상대오차만 넓힌다
NEWER_FROM = "2026-04"                 # 이 결정월부터는 패널에 연구 자료보다 새 값이 있을 수 있다(연구 쪽 빈칸)


@pytest.fixture(scope="module")
def tables():
    service = inputs.build_inputs(panel.load_bundle(FIXTURES / "bundle.json.gz"))
    research = pd.read_csv(FIXTURES / "research_inputs.csv.gz", encoding="utf-8-sig")
    return service, research


def test_same_layout(tables):
    service, research = tables
    assert list(service.columns) == list(research.columns)
    assert service["결정월"].min() == "2014-01"
    keys = set(zip(service["region"], service["결정월"]))
    assert set(zip(research["region"], research["결정월"])) <= keys
    assert (service.loc[service["결정월"] < "2016-01", "구간"] == "버퍼").all()
    assert (service.loc[service["결정월"] >= "2016-01", "구간"] == "분석").all()


@pytest.mark.parametrize("column", pd.read_csv(FIXTURES / "research_inputs.csv.gz", nrows=0).columns[3:].tolist())
def test_column_matches_research(tables, column):
    service, research = tables
    merged = research.merge(service, on=["region", "결정월"], suffixes=("_r", "_s"))
    month = merged["결정월"]
    r, s = merged[column + "_r"].astype(float), merged[column + "_s"].astype(float)
    var = column[:4]

    assert not (r.notna() & s.isna()).any(), "연구 입력표에 있는 값이 서비스 쪽에 비었다"
    newer = month[r.isna() & s.notna()]
    assert newer.empty or newer.min() >= NEWER_FROM, f"서비스에만 값이 있는 결정월: {sorted(newer.unique())[:5]}"

    both = r.notna() & s.notna()
    rtol = LOOSE.get(var, TOL["rtol"])
    close = np.isclose(s[both], r[both], rtol=rtol, atol=TOL["atol"])
    differ = month[both][~close]
    allowed_from = REVISED.get(var)
    if allowed_from is None:
        assert differ.empty, f"{len(differ)}칸 다름: 결정월 {differ.min()}~{differ.max()}"
    else:
        assert differ.empty or differ.min() >= allowed_from, f"개정 허용({allowed_from}~) 앞에서 다름: {differ.min()}"


def test_fill_gaps_zero_only_inside_observed_range():
    idx = pd.period_range("2020-01", "2020-06", freq="M")
    w = pd.DataFrame({"서울": [np.nan, 3, np.nan, np.nan, 5, np.nan]}, index=idx)
    out = transforms.fill_gaps_zero(w)["서울"].tolist()
    assert np.isnan(out[0]) and np.isnan(out[-1])
    assert out[1:5] == [3, 0, 0, 5]


def test_stepfill_places_low_freq_at_period_end_and_holds():
    w = pd.DataFrame({"전국": [1.0, 2.0]}, index=pd.PeriodIndex(["2020Q1", "2020Q2"], freq="Q"))
    months = pd.period_range("2020-01", "2020-08", freq="M")
    out = transforms.stepfill_monthly(w, months)["전국"]
    assert out.index[0] == pd.Period("2020-03", "M")
    assert out.loc["2020-03":"2020-05"].tolist() == [1.0, 1.0, 1.0]
    assert out.loc["2020-06":"2020-08"].tolist() == [2.0, 2.0, 2.0]


def test_low_freq_year_on_year_uses_four_quarters_back():
    w = pd.DataFrame({"전국": [100.0, 101, 102, 103, 110]}, index=pd.period_range("2019Q1", "2020Q1", freq="Q"))
    out = transforms.low_freq("전년동기 대비 로그변화(%)", w, "Q")["전국"]
    assert out.iloc[:4].isna().all()
    assert out.iloc[4] == pytest.approx(100 * np.log(110 / 100))


def test_twelve_month_sum_growth_needs_two_full_years():
    idx = pd.period_range("2019-01", "2020-12", freq="M")
    x = pd.DataFrame({"서울": [1.0] * 12 + [2.0] * 12}, index=idx)
    hh = pd.DataFrame({"서울": [1.0] * 24}, index=idx)
    out = transforms.monthly("12개월합 전년비(%)", x, hh, hh)["서울"]
    assert out.iloc[:23].isna().all()
    assert out.iloc[23] == pytest.approx(100.0)


def test_v078_events_file_sums_ltv_and_dsti():
    values = inputs.load_v078()["전국"]
    assert values.index.max() >= pd.Period("2026-09", "M")
    assert set(values.unique()) <= {-2.0, -1.0, 0.0, 1.0, 2.0}
    assert (values != 0).sum() > 0


def test_series_lookup_must_be_unique():
    bundle = {"metrics": [{"var": "V074", "scope": "nation", "column": f"V074_소득({kind})", "freq": "Q",
                           "periods": ["2020Q1"], "series": {"전국": [1.0]}} for kind in ("구계열", "신계열연결")]}
    with pytest.raises(panel.PanelError):
        panel.series(bundle, "V074", "소득", "nation")
    assert panel.series(bundle, "V074", "신계열연결", "nation").iloc[0, 0] == 1.0


def _gj_table(months, gwangju, jeonnam):
    return pd.DataFrame({"서울": 10.0, "광주": gwangju, "전남": jeonnam}, index=[str(m) for m in months])


def test_split_gj_uses_share_of_twelve_months_before_merger():
    months = pd.period_range("2025-01", "2026-08", freq="M")
    before = [m < pd.Period("2026-07", "M") for m in months]
    # 2025-01~06 은 비중 계산에서 빠진다(광주 몫이 컸던 시기) → 2025-07~2026-06 비중 1 : 3 = 0.25
    gwangju = [9.0 if m < pd.Period("2025-07", "M") else 1.0 if b else np.nan for m, b in zip(months, before)]
    jeonnam = [3.0 if b else np.nan for b in before]
    table = _gj_table(months, gwangju, jeonnam)
    table.loc["2026-08", ["광주", "전남"]] = [5.0, 6.0]          # 이미 두 지역 값이 있는 달은 그대로
    merged = pd.Series({"2026-06": 99.0, "2026-07": 8.0, "2026-08": 4.0, "2026-09": 10.0})
    out, info = inputs.split_gj(table, merged)
    assert info["share_gwangju"] == pytest.approx(0.25) and info["months"] == ["2026-07", "2026-09"]
    assert out.loc["2026-07", ["광주", "전남"]].tolist() == pytest.approx([2.0, 6.0])
    assert out.loc["2026-08", ["광주", "전남"]].tolist() == [5.0, 6.0]
    assert out.loc["2026-09", ["광주", "전남"]].tolist() == pytest.approx([2.5, 7.5])
    assert np.isnan(out.loc["2026-09", "서울"]) and out.loc["2026-06", "광주"] == 1.0   # 통합 전 달은 손대지 않음
    assert list(out.index) == sorted(out.index)


def test_split_gj_skips_without_merged_values_or_base_share():
    months = pd.period_range("2025-07", "2026-07", freq="M")
    table = _gj_table(months, [1.0] * 12 + [np.nan], [3.0] * 12 + [np.nan])
    assert inputs.split_gj(table, None) == (table, {})
    zero = _gj_table(months, [0.0] * 12 + [np.nan], [0.0] * 12 + [np.nan])
    out, info = inputs.split_gj(zero, pd.Series({"2026-07": 5.0}))
    assert info == {} and np.isnan(out.loc["2026-07", "광주"])


def test_base_table_splits_merged_construction_counts_and_notes_it():
    spec = inputs.load_features().set_index("var").loc["V021"].to_dict() | {"var": "V021"}
    periods = [str(m) for m in pd.period_range("2025-07", "2026-07", freq="M")]
    metric = {"var": "V021", "scope": "sido", "column": "V021_아파트인허가_호", "freq": "M", "periods": periods,
              "series": {"서울": [100.0] * 13, "광주": [10.0] * 12 + [None], "전남": [30.0] * 12 + [None]}}
    notes = {}
    out = inputs.base_table(spec, {"metrics": [metric], "gj_merged": {"V021": {"2026-07": 80.0}}}, {}, notes)
    assert out.loc[pd.Period("2026-07", "M"), ["광주", "전남"]].tolist() == pytest.approx([20.0, 60.0])
    assert notes == {"V021": {"share_gwangju": pytest.approx(0.25), "months": ["2026-07"]}}
    plain = inputs.base_table(spec, {"metrics": [metric]}, {})
    assert np.isnan(plain.loc[pd.Period("2026-07", "M"), "광주"])


class _Resp:
    def __init__(self, status, data=None):
        self.status_code, self._data = status, data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_load_bundle_from_api_attaches_merged_values(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params))
        if url.endswith("/indicators/bundle?set=all"):
            return _Resp(200, {"generated": "g", "metrics": []})
        if url.endswith("/V021"):
            return _Resp(200, {"periods": ["2026-07", "2026-08"], "series": {"전남광주": [829.0, None]}})
        if url.endswith("/V022"):
            return _Resp(503)
        raise panel.requests.ConnectionError("down")

    monkeypatch.setattr(panel.requests, "get", fake_get)
    bundle = panel.load_bundle("https://example.test/api/indicators/bundle?set=all")
    assert bundle["gj_merged"] == {"V021": {"2026-07": 829.0}}
    assert ("https://example.test/api/indicators/V021", {"regions": "전남광주"}) in calls
    assert panel.gj_merged(bundle, "V021").to_dict() == {"2026-07": 829.0} and panel.gj_merged(bundle, "V022") is None
