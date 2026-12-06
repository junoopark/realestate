"""변환 규칙 — DFMBA analysis/variable_card.py(candidates)와 model_sheet.py(_stepfill_monthly)에서 10차 결정에 쓰인 것만 옮겼다.

입력은 '변환 전 원자료 표'(행 = 기간 PeriodIndex, 열 = 지역)다. 월 자료는 달마다, 저빈도(분기·반기·연)는 원래 주기에서 변환한 뒤
기간 끝 달에 놓고 다음 공표까지 유지(계단)한다. 공표시차는 입력표를 만들 때(inputs.py) 민다.
"""

import numpy as np
import pandas as pd

LOW_FREQ_SHIFT = {"Q": 4, "H": 2}     # 전년동기 대비: 분기 4기 전, 반기 2기 전


def fill_gaps_zero(w: pd.DataFrame) -> pd.DataFrame:
    """열마다 첫~마지막 관측 사이 빈 칸을 0 으로. KOSIS 주택건설실적은 값 0 인 행을 생략한다(V021~V023). 범위 밖은 그대로 둔다."""
    out = w.copy()
    for column in out.columns:
        x = out[column]
        if x.notna().any():
            first, last = x.first_valid_index(), x.last_valid_index()
            out.loc[first:last, column] = x.loc[first:last].fillna(0.0)
    return out


def _log(x: pd.DataFrame) -> pd.DataFrame:
    return np.log(x.where(x > 0))


def monthly(key: str, x: pd.DataFrame, hh: pd.DataFrame, pop: pd.DataFrame) -> pd.DataFrame:
    """월 자료 변환. hh = 주민등록 세대수(V010), pop = 주민등록 인구(V009) — 천세대당·천명당 분모(같은 달)."""
    if key == "수준":
        return x
    if key == "수준−100":
        return x - 100
    if key in ("Δ3", "Δ12"):
        k = int(key[1:])
        return x - x.shift(k)
    if key in ("100·로그Δ3", "100·로그Δ12"):
        k = int(key.split("Δ")[1])
        lx = _log(x)
        return 100 * (lx - lx.shift(k))
    if key == "최근12개월 변경 합":
        return x.rolling(12, min_periods=1).sum()
    if key == "수준_천명당":
        common = [c for c in x.columns if c in pop.columns]
        return 1000 * x[common] / pop.reindex(x.index)[common]
    common = [c for c in x.columns if c in hh.columns]
    h = hh.reindex(x.index)[common]
    if key in ("12개월합_천세대당", "log1p(12개월합_천세대당)"):
        per = 1000 * x[common].rolling(12, min_periods=12).sum() / h
        return np.log1p(per) if key.startswith("log1p") else per
    if key == "12개월합 전년비(%)":
        s12 = x[common].rolling(12, min_periods=12).sum()
        prev = s12.shift(12)
        return 100 * (s12 / prev.where(prev > 0) - 1)
    if key == "Δ3_천세대당":
        per = 1000 * x[common] / h
        return per - per.shift(3)
    raise ValueError(f"월 자료 변환 '{key}' 를 모릅니다")


def low_freq(key: str, w: pd.DataFrame, freq: str) -> pd.DataFrame:
    """저빈도 자료 변환(원래 주기에서)."""
    if key == "수준(저빈도 그대로)":
        return w
    if key == "전기 대비 로그변화(%)":
        lw = _log(w)
        return 100 * (lw - lw.shift(1))
    if key == "전년동기 대비 로그변화(%)":
        lw = _log(w)
        return 100 * (lw - lw.shift(LOW_FREQ_SHIFT[freq]))
    raise ValueError(f"저빈도 변환 '{key}' 를 모릅니다")


def end_month(period: pd.Period) -> pd.Period:
    """분기·반기·연 기간 → 그 기간의 끝 달."""
    return period.asfreq("M", how="end")


def stepfill_monthly(w: pd.DataFrame, months: pd.PeriodIndex) -> pd.DataFrame:
    """저빈도 표를 기간 끝 달에 두고 다음 공표까지 유지(계단). 마지막 공표 뒤로도 months 끝까지 유지한다(연구와 같음)."""
    moved = w.set_axis(pd.PeriodIndex([end_month(p) for p in w.index], freq="M")).sort_index()
    return moved.reindex(pd.period_range(moved.index.min(), months[-1], freq="M")).ffill()
