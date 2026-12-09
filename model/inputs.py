"""입력표 만들기 — 서비스 지표 패널(+ 보완 자료)로 DFMBA 10차 모형 입력표(모형입력표_10차_values.csv)와 같은 표를 만든다.

행 = 17개 시도 × 결정월, 열 = region · 결정월 · 구간 · 타깃 8열(R_last · past1·3·6 · G3 · r3 · G6 · r6) · 설명변수 47열(features.csv 순서).
규칙은 DFMBA analysis/model_values.py 와 한 줄씩 대응한다.
  타깃  R_last(t) = V001(t−1), past_k = 100·[R_last(t)/R_last(t−k) − 1], G_h = 100·[R_last(t+h)/R_last(t) − 1],
        r_h = G_h − 같은 결정월의 17개 시도 평균(모두 있을 때만)
  설명  변환 → (저빈도면 계단) → 결정월 범위로 맞춤 → 공표시차만큼 뒤로 민다. 전국 한 계열이면 17개 시도에 복제.
원자료 = 패널 계열. 단, features.csv 의 supplement_until 까지는 data/supplement.csv(DFMBA 원자료에서 뽑은 값)를 쓴다.

사용: python -m model.inputs [번들 URL·파일] [--out 입력표.csv]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from model import panel, transforms

ROOT = Path(__file__).resolve().parent
FEATURES = ROOT / "features.csv"
SUPPLEMENT = ROOT / "data" / "supplement.csv"
V078_EVENTS = ROOT / "data" / "v078_ltv_dsti.csv"
REGIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
CSI_METRO = {"부산", "대구", "인천", "광주", "대전", "울산"}    # 소비자동향조사 '6대광역시' 권역. 나머지 10개 시도는 '기타도시'
BUFFER_START = pd.Period("2014-01", "M")
ANALYSIS_START = pd.Period("2016-01", "M")
TARGET = {"var": "V001", "series": "월세통합가격지수(구지수연결)", "scope": "sido", "freq": "M", "supplement_until": "2015-12",
          "derive": "", "rescale": False}
TARGET_COLUMNS = ["R_last", "past1", "past3", "past6", "G3", "r3", "G6", "r6"]
FREQ = {"M": "M", "Q": "Q", "A": "Y"}
GJ_MERGED_FROM, GJ_SHARE_FROM = "2026-07", "2025-07"     # 광주·전남 통합 공표 시작 달, 나눌 비중을 재는 첫 달(통합 전 12개월)


def load_features() -> pd.DataFrame:
    table = pd.read_csv(FEATURES, dtype=str, encoding="utf-8").fillna("")
    table["lag"] = table["lag"].astype(int)
    table["rescale"] = table["rescale"] == "1"
    table["zero_fill"] = table["zero_fill"] == "1"
    return table


def load_supplement() -> dict[str, pd.DataFrame]:
    """{변수: 표(행 = 기간 문자열, 열 = 전국·17개 시도)}"""
    table = pd.read_csv(SUPPLEMENT, comment="#", dtype={"period": str}, encoding="utf-8")
    return {var: group.drop(columns="var").set_index("period").dropna(axis=1, how="all") for var, group in table.groupby("var")}


def load_v078() -> pd.DataFrame:
    """LTV·DSTI 규제 변경 달 → 월별 Demand_index(LTV + DSTI). 적지 않은 달은 0, checked_through 뒤는 빈칸."""
    with open(V078_EVENTS, encoding="utf-8") as fh:
        first = fh.readline()
    through = pd.Period(first.split(":", 1)[1].strip(), "M")
    events = pd.read_csv(V078_EVENTS, comment="#", dtype={"month": str}, encoding="utf-8")
    index = pd.period_range("1990-01", through, freq="M")
    values = pd.Series(0.0, index=index)
    for _, row in events.iterrows():
        values[pd.Period(row["month"], "M")] += row["ltv"] + row["dsti"]
    return values.to_frame("전국")


def _index(labels, freq: str) -> pd.PeriodIndex:
    return pd.PeriodIndex([pd.Period(label, FREQ[freq]) for label in labels], freq=FREQ[freq])


def _panel_table(spec, bundle: dict) -> pd.DataFrame | None:
    derive, var, scope = spec["derive"], spec["var"], spec["scope"]
    if derive in ("supplement_only", "v078_events"):
        return None
    if derive == "v006_share":            # 월세 비중(%) = 월세(보증부 포함) 건수 ÷ 전월세 전체 건수 × 100
        return 100 * panel.series(bundle, var, "월세(보증부포함)_건", scope) / panel.series(bundle, var, "전월세_전체_건", scope)
    if derive == "csi_region":            # 주택가격전망 CSI 권역 값을 시도에: 서울 = V061, 6대광역시 = V062, 나머지 = V063
        by_area = {v: panel.series(bundle, v, "주택가격전망CSI", "nation").iloc[:, 0] for v in ("V061", "V062", "V063")}   # 열 이름 = '서울 권역' 등
        return pd.DataFrame({r: by_area["V061" if r == "서울" else "V062" if r in CSI_METRO else "V063"] for r in REGIONS})
    return panel.series(bundle, var, spec["series"], "nation" if scope == "nation" else scope)


def split_gj(table: pd.DataFrame, merged: pd.Series | None) -> tuple[pd.DataFrame, dict]:
    """광주·전남 통합(2026-07) 뒤 통합값만 나오는 달을 통합 전 12개월(2025-07~2026-06) 두 지역 합계 중 광주 비중으로 나눈다.
    두 지역이 이미 있는 달은 건드리지 않는다. table 행 = 기간 문자열('2026-07'), 둘째 값 = {비중, 나눈 달}."""
    if merged is None or merged.dropna().empty or not {"광주", "전남"} <= set(table.columns):
        return table, {}
    before = table.loc[[p for p in table.index if GJ_SHARE_FROM <= p < GJ_MERGED_FROM], ["광주", "전남"]].sum(min_count=1)
    if before.isna().any() or before.sum() <= 0:
        return table, {}
    share = float(before["광주"] / before.sum())
    out = table.copy()
    months = []
    for period, value in merged.dropna().items():
        if period < GJ_MERGED_FROM:
            continue
        if period not in out.index:
            out.loc[period] = np.nan
        if pd.isna(out.at[period, "광주"]) and pd.isna(out.at[period, "전남"]):
            out.at[period, "광주"], out.at[period, "전남"] = value * share, value * (1 - share)
            months.append(period)
    return out.sort_index(), {"share_gwangju": share, "months": months}


def base_table(spec, bundle: dict, supplement: dict[str, pd.DataFrame], notes: dict | None = None) -> pd.DataFrame:
    """변환 전 원자료 표(행 = PeriodIndex, 열 = 지역): supplement_until 까지는 보완 자료, 그 뒤는 패널.
    notes 를 주면 광주·전남 비중 분할 내역을 변수별로 적는다."""
    if spec["derive"] == "v078_events":
        return load_v078()
    freq = spec["freq"]
    limit = pd.Period(spec["supplement_until"], "M")
    parts = []
    supp = supplement.get(spec["var"])
    table = _panel_table(spec, bundle)
    if table is not None and spec["var"] in panel.GJ_MERGED_VARS:
        table, info = split_gj(table, panel.gj_merged(bundle, spec["var"]))
        if info.get("months") and notes is not None:
            notes[spec["var"]] = info
    if table is not None and supp is not None and spec.get("rescale"):
        # 패널 계열이 보완 자료와 다른 기준으로 연결된 경우(V074): 겹치는 기간의 비율 중앙값으로 보완 자료 기준에 맞춘다
        both = [p for p in table.index if p in supp.index]
        cols = [c for c in table.columns if c in supp.columns]
        ratio = (supp.loc[both, cols].astype(float) / table.loc[both, cols]).stack().median()
        table = table * ratio
    if supp is not None:
        idx = _index(supp.index, freq)
        parts.append(supp.set_axis(idx).loc[[transforms.end_month(p) <= limit for p in idx]])
    if table is not None:
        idx = _index(table.index, freq)
        parts.append(table.set_axis(idx).loc[[transforms.end_month(p) > limit for p in idx]])
    if not parts:
        raise panel.PanelError(f"{spec['var']}: 패널에도 보완 자료에도 값이 없습니다")
    out = pd.concat(parts).sort_index()
    out = out[~out.index.duplicated(keep="last")].astype(float)
    if freq == "M":
        out = out.reindex(pd.period_range(out.index.min(), out.index.max(), freq="M"))
    return out


def target_values(R: pd.DataFrame, months: pd.PeriodIndex) -> dict[str, pd.DataFrame]:
    """R: 달력월 × 지역 지수 → 결정월 × 지역 타깃 8열 (model_values.target_values 와 같음)"""
    full = pd.period_range(min(R.index.min(), months[0]), max(R.index.max(), months[-1]) + 1, freq="M")
    C = R.reindex(index=full, columns=REGIONS).shift(1).reindex(months)      # 결정월 t 에 아는 마지막 지수 R(t−1)
    out = {"R_last": C}
    for k in (1, 3, 6):
        out[f"past{k}"] = 100 * (C / C.shift(k) - 1)
    for h in (3, 6):
        G = 100 * (C.shift(-h) / C - 1)
        out[f"G{h}"] = G
        out[f"r{h}"] = G.sub(G.mean(axis=1).where(G.notna().all(axis=1)), axis=0)
    return out


def feature_values(spec, base: pd.DataFrame, hh: pd.DataFrame, pop: pd.DataFrame, months: pd.PeriodIndex) -> pd.DataFrame:
    """설명변수 한 열: 변환 → (저빈도면 계단) → 결정월 범위 → 공표시차. 결과 = 결정월 × 17개 시도."""
    if spec["freq"] == "M":
        x = transforms.fill_gaps_zero(base) if spec["zero_fill"] else base
        values = transforms.monthly(spec["transform"], x, hh, pop)
    else:
        values = transforms.stepfill_monthly(transforms.low_freq(spec["transform"], base, spec["freq"]), months)
    values = values.reindex(months).shift(spec["lag"])
    if list(base.columns) == ["전국"]:
        return pd.DataFrame({r: values["전국"] for r in REGIONS})
    return values.reindex(columns=REGIONS)


def nation_index(bundle: dict) -> pd.Series | None:
    """전국 월세통합가격지수(행 = PeriodIndex). 번들에 전국 계열이 없으면 None — 그러면 전국 예측을 내지 않는다."""
    try:
        table = panel.series(bundle, TARGET["var"], TARGET["series"], "nation")
    except panel.PanelError:
        return None
    values = table.iloc[:, 0].dropna()
    values.index = pd.PeriodIndex(values.index, freq="M")
    return values.sort_index()


def build_inputs(bundle: dict, start: pd.Period = BUFFER_START, notes: dict | None = None) -> pd.DataFrame:
    """서비스 패널로 만든 입력표. 열 구성과 순서는 연구 입력표와 같다. notes 를 주면 광주·전남 비중 분할 내역을 적는다."""
    features = load_features()
    supplement = load_supplement()
    R = base_table(TARGET, bundle, supplement)
    last = R.dropna(how="all").index.max() + 1
    months = pd.period_range(start, last, freq="M")
    by_var = {row["var"]: row for _, row in features.iterrows()}
    hh = base_table(by_var["V010"], bundle, supplement)
    pop = base_table(by_var["V009"], bundle, supplement)

    columns = target_values(R, months)
    for _, spec in features.iterrows():
        columns[spec["column"]] = feature_values(spec, base_table(spec, bundle, supplement, notes), hh, pop, months)

    table = pd.DataFrame({
        "region": np.repeat(REGIONS, len(months)),
        "결정월": np.tile([str(m) for m in months], len(REGIONS)),
        "구간": np.tile(["분석" if m >= ANALYSIS_START else "버퍼" for m in months], len(REGIONS)),
    })
    for name, frame in columns.items():
        table[name] = frame.reindex(index=months, columns=REGIONS).T.to_numpy().ravel()
    return table


def main():
    ap = argparse.ArgumentParser(description="서비스 지표 패널로 연구 모형 입력표 만들기")
    ap.add_argument("source", nargs="?", default=None, help="번들 URL 또는 .json(.gz) 파일. 비우면 운영 API")
    ap.add_argument("--out", default="모형입력표_서비스.csv")
    args = ap.parse_args()
    table = build_inputs(panel.load_bundle(args.source))
    table.to_csv(args.out, index=False, encoding="utf-8-sig")
    print(f"{args.out}: {table.shape[0]}행 × {table.shape[1]}열, 결정월 {table['결정월'].min()}~{table['결정월'].max()}")


if __name__ == "__main__":
    main()
