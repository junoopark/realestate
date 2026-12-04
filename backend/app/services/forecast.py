"""예측 지표 — 월세통합가격지수의 3개월 뒤 값을 코드로 계산하고, 직전 값 유지보다 오차가 작았던 지역만 공개한다.

흐름: 지표 API(/indicators/bundle, 2016-01~) → 패널(지역 × 월) → 후보 모델 9개
      → 굴림 검증: 예측 시점 t 마다 t 달까지 공표된 자료로만 맞추고 t+1~t+3 을 예측한다
      → 선택 구간(2019-01~2022-12)의 오차로 사양 하나를 고른다 (모든 지역에 같은 사양)
      → 검증 구간(2023-01~)에서 지역별로 직전 값 유지와 비교한다. 여기서 이긴 지역만 예측·80% 범위·경보를 내보낸다.
LLM 은 이 숫자를 만들지 않는다. 계산은 numpy 뿐이고, 자료가 바뀔 때 한 번만 계산해 메모리에 둔다.

용어: 예측 시점(origin) = 예측을 만드는 달. 로그 변화 = ln(뒤 값) − ln(앞 값). 오차(MAE)의 단위는 변화율의 퍼센트포인트.
"""

import hashlib
import json
import logging
import math
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import requests

from app.services import cache
from app.services.regions import SIDO
from app.services.trend import trend_word

logger = logging.getLogger(__name__)

TARGET, LABEL = "V001", "월세통합가격지수"
JEONSE, SALE, RENT_DEMAND, JEONSE_DEMAND = "V026", "V002", "V005", "V032"
INPUTS = (JEONSE, SALE, RENT_DEMAND, JEONSE_DEMAND)
VARS = (TARGET,) + INPUTS
START = "2016-01"

HORIZONS = (1, 2, 3)
HEADLINE = 3                     # 공개 여부·경보·신뢰도는 3개월 뒤 기준
EVAL_FROM = "2019-01"            # 굴림 검증을 시작하는 예측 시점
SELECT_TO = "2022-12"            # 여기까지가 선택 구간(사양을 고르는 데만 쓴다)
TEST_FROM = "2023-01"            # 여기부터가 검증 구간(공개 여부를 정한다)
DRIFT_K, DRIFT_PHI = (3, 6), (0.7, 0.85, 1.0)
RIDGE_LAMBDA = (0.1, 1.0, 10.0)
MIN_ROWS = 100                   # 회귀를 맞출 최소 행 수 (지역 × 예측 시점)
MAX_LAG = 6                      # 설명 변수가 목표보다 이만큼 넘게 늦으면 회귀 후보를 쓰지 않는다
MIN_TEST = 24                    # 공개하려면 검증 구간에서 비교한 시점이 이만큼은 있어야 한다
MIN_SKILL = 0.0                  # 공개하려면 skill 이 이 값보다 커야 한다 (0 = 직전 값 유지보다 오차가 작다)
MIN_BAND = 12                    # 80% 범위를 만들 최소 오차 개수
ALERT_UP, ALERT_DOWN = 1.5, -1.0  # 3개월 예측 변화율(%) 경보 기준
HISTORY = 24

PANEL_TTL = 15 * 60              # 받은 지표: 운영 CDN 이 1시간 캐시하므로 15분이면 충분하다
RESULT_TTL = 6 * 60 * 60         # 계산 결과: 같은 자료에는 다시 계산하지 않는다
_results: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()

FEATURES = ("월세 지수 1개월 변화", "월세 지수 3개월 변화", "월세 지수 6개월 변화", "월세 지수 12개월 변화",
            "아파트 전세가격지수 3개월 변화", "아파트 매매가격지수 3개월 변화",
            "아파트 월세수급동향 수준(100 기준)", "아파트 월세수급동향 3개월 변화", "아파트 전세수급동향 수준(100 기준)")
INPUT_NAMES = {JEONSE: "아파트 전세가격지수", SALE: "아파트 매매가격지수", RENT_DEMAND: "아파트 월세수급동향", JEONSE_DEMAND: "아파트 전세수급동향"}


class UpstreamError(Exception):
    """지표 API 에서 자료를 받지 못함."""


class NoData(Exception):
    """목표 지수가 없거나, 검증할 만큼 길지 않음."""


# ── 자료 읽기 ─────────────────────────────────────────────────────────────

def fetch_panel() -> dict[str, dict]:
    base = os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or "https://www.khmi.kr/api"
    try:
        response = requests.get(base + "/indicators/bundle", params={"vars": ",".join(VARS), "start": START},
                                timeout=(5, 30), headers={"User-Agent": "KHMI-AI/0.1 (forecast)"})
        response.raise_for_status()
        # 같은 변수가 지역 단위별(sido·gu·seoul)로 오므로 17개 시도 계열만 쓴다.
        return {metric["var"]: metric for metric in response.json()["metrics"] if metric.get("scope") == "sido"}
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise UpstreamError("지표 API 에서 자료를 받지 못했습니다.") from exc


def load_panel() -> dict[str, dict]:
    return cache.get_or_set("ai:forecast:panel", PANEL_TTL, fetch_panel)


# ── 패널: 지역 × 월 ───────────────────────────────────────────────────────

@dataclass
class Panel:
    months: list[str]                 # 이어진 달 'YYYY-MM'. 마지막 달이 기준 월(목표 지수가 공표된 가장 최근 달)
    index: np.ndarray                 # (지역, 월) 목표 지수. 없는 칸은 NaN
    inputs: dict[str, np.ndarray]     # 설명 변수 원자료 (같은 모양)
    lags: dict[str, int]              # 설명 변수의 공표 지연(개월) = 기준 월 − 그 변수의 가장 최근 달
    fetched_at: str | None = None

    @property
    def pooled(self) -> bool:
        """회귀 후보를 만들 수 있는지: 설명 변수가 모두 있고 너무 늦지 않아야 한다."""
        return all(var in self.inputs and self.lags[var] <= MAX_LAG for var in INPUTS)


def _number(period: str) -> int:
    """'YYYY-MM' → 달 번호(연 × 12 + 월 − 1). 달이 1~12 가 아니면 ValueError."""
    year, month = str(period).split("-")
    if not 1 <= int(month) <= 12:
        raise ValueError(period)
    return int(year) * 12 + int(month) - 1


def _label(number: int) -> str:
    return f"{number // 12}-{number % 12 + 1:02d}"


def _numbers(metric: dict) -> list[int | None]:
    """periods 의 달 번호. 읽을 수 없는 표기와 범위(2016-01 부터 100년) 밖의 달은 None 으로 두어 그 칸을 버린다."""
    low, result = _number(START), []
    for period in metric.get("periods") or []:
        try:
            number = _number(period)
        except (ValueError, TypeError):
            number = None
        result.append(number if number is not None and low <= number < low + 1200 else None)
    return result


def _grid(metric: dict, first: int, size: int, positive: bool) -> np.ndarray:
    """지표 하나를 (지역, 월) 배열로 옮긴다. 자리는 순서가 아니라 달 이름으로 맞춘다(빠진 달이 있어도 밀리지 않게)."""
    out = np.full((len(SIDO), size), np.nan)
    columns = [None if number is None else number - first for number in _numbers(metric)]
    series = metric.get("series") or {}
    for row, name in enumerate(SIDO):
        for column, value in zip(columns, series.get(name) or []):
            if column is None or not 0 <= column < size or isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if math.isfinite(value) and (value > 0 or not positive):   # 지수는 로그를 쓰므로 0 이하면 없는 값으로 본다
                out[row, column] = value
    return out


def build_panel(metrics: dict[str, dict]) -> Panel:
    target = metrics.get(TARGET) or {}
    known = [number for number in _numbers(target) if number is not None]
    if not known:
        raise NoData("월세통합가격지수 자료가 없습니다.")
    first = min(known)
    index = _grid(target, first, max(known) - first + 1, positive=True)
    filled = np.flatnonzero(np.isfinite(index).any(axis=0))
    if filled.size == 0:
        raise NoData("월세통합가격지수 자료가 없습니다.")
    index = index[:, filled[0]:filled[-1] + 1]          # 값이 하나라도 있는 첫 달 ~ 마지막 달
    first, size = first + int(filled[0]), index.shape[1]
    inputs, lags = {}, {}
    for var in INPUTS:
        grid = _grid(metrics.get(var) or {}, first, size, positive=var in (JEONSE, SALE))
        seen = np.flatnonzero(np.isfinite(grid).any(axis=0))
        if seen.size:
            inputs[var], lags[var] = grid, size - 1 - int(seen[-1])
    fetched = [metric.get("fetched_at") for var, metric in metrics.items() if var in VARS and metric.get("fetched_at")]
    return Panel([_label(first + step) for step in range(size)], index, inputs, lags, max(fetched) if fetched else None)


# ── 설명 변수와 후보 모델 ─────────────────────────────────────────────────

def _diff(values: np.ndarray, back: int) -> np.ndarray:
    """t 열 = values[t] − values[t − back]. 앞 back 개 열은 NaN."""
    out = np.full_like(values, np.nan)
    if values.shape[1] > back:
        out[:, back:] = values[:, back:] - values[:, :-back]
    return out


def _shift(values: np.ndarray, lag: int) -> np.ndarray:
    """t 열 = values[t − lag]. 늦게 공표되는 변수는 t 달에 볼 수 있던 가장 최근 값(lag 달 전)을 쓴다."""
    if lag <= 0:
        return values
    out = np.full_like(values, np.nan)
    out[:, lag:] = values[:, :-lag]
    return out


def _ahead(y: np.ndarray, h: int) -> np.ndarray:
    """예측 시점 t 에서 본 h개월 뒤 실제 로그 변화 y[t + h] − y[t]. 아직 관측되지 않은 칸은 NaN."""
    out = np.full_like(y, np.nan)
    if y.shape[1] > h:
        out[:, :-h] = y[:, h:] - y[:, :-h]
    return out


def build_features(panel: Panel) -> np.ndarray:
    """(지역, 월, 9) 설명 변수. t 열은 t 달까지 공표된 값으로만 만든다(t 보다 뒤의 값은 읽지 않는다)."""
    y = np.log(panel.index)
    held = {var: _shift(panel.inputs[var], panel.lags[var]) for var in INPUTS}
    jeonse, sale, rent_demand, jeonse_demand = np.log(held[JEONSE]), np.log(held[SALE]), held[RENT_DEMAND], held[JEONSE_DEMAND]
    return np.stack([_diff(y, 1), _diff(y, 3), _diff(y, 6), _diff(y, 12), _diff(jeonse, 3), _diff(sale, 3),
                     (rent_demand - 100) / 100, _diff(rent_demand, 3) / 100, (jeonse_demand - 100) / 100], axis=2)


@dataclass(frozen=True)
class Spec:
    name: str            # 'drift' · 'pooled-ridge'
    k: int = 0           # drift: 평균을 내는 최근 개월 수
    phi: float = 0.0     # drift: 매달 줄어드는 비율
    lam: float = 0.0     # pooled-ridge: 벌점 λ

    @property
    def text(self) -> str:
        if self.name == "drift":
            tail = "그대로 이어진다고 봄" if self.phi == 1 else f"매달 {self.phi:g}배로 줄며 이어진다고 봄"
            return f"최근 {self.k}개월 평균 변화가 {tail} (drift k={self.k}, φ={self.phi:g})"
        return f"17개 시도를 한데 모아 맞춘 릿지 회귀, 설명 변수 {len(FEATURES)}개, 예측 기간마다 따로 맞춤 (pooled-ridge λ={self.lam:g})"

    @property
    def features(self) -> list[str]:
        return [f"월세 지수 최근 {self.k}개월 평균 변화"] if self.name == "drift" else list(FEATURES)


def drift_change(y: np.ndarray, k: int, phi: float, h: int) -> np.ndarray:
    """최근 k개월 평균 로그 변화 g 가 매달 phi 배로 줄며 이어진다고 본 h개월 뒤 로그 변화: g × (φ + φ² + … + φʰ)."""
    return _diff(y, k) / k * sum(phi ** step for step in range(1, h + 1))


def ridge_path(X: np.ndarray, y: np.ndarray, lambdas) -> tuple[np.ndarray, np.ndarray, float, list[np.ndarray]]:
    """릿지 회귀. 설명 변수는 이 학습 행들로 표준화하고, 절편(목표의 평균)에는 벌점을 주지 않는다.
    계수 = (ZᵀZ + λI)⁻¹ Zᵀ(y − ȳ). (평균, 표준편차, 절편, λ 별 계수)"""
    mean, scale = X.mean(axis=0), X.std(axis=0)
    scale = np.where(scale > 1e-12, scale, 1.0)        # 움직이지 않는 변수는 계수가 0 이 된다
    Z, intercept = (X - mean) / scale, float(y.mean())
    gram, moment = Z.T @ Z, Z.T @ (y - intercept)
    return mean, scale, intercept, [np.linalg.solve(gram + lam * np.eye(X.shape[1]), moment) for lam in lambdas]


def pooled_change(features: np.ndarray, y: np.ndarray, h: int, lambdas, start: int) -> dict[float, np.ndarray]:
    """릿지 회귀의 h개월 뒤 로그 변화 예측 (지역, 월). 예측 시점 t 의 모델은 목표가 이미 관측된 행(s + h ≤ t)만으로 맞춘다."""
    target = _ahead(y, h)
    known = np.isfinite(features).all(axis=2)
    usable = known & np.isfinite(target)
    out = {lam: np.full(y.shape, np.nan) for lam in lambdas}
    for t in range(start, y.shape[1]):
        last = t - h                                   # 학습에 쓰는 마지막 예측 시점. 그 목표는 last + h = t 달의 값
        if last < 0 or not known[:, t].any():
            continue
        rows = usable[:, :last + 1]
        if rows.sum() < MIN_ROWS:
            continue
        mean, scale, intercept, betas = ridge_path(features[:, :last + 1][rows], target[:, :last + 1][rows], lambdas)
        now = (features[known[:, t], t] - mean) / scale
        for lam, beta in zip(lambdas, betas):
            out[lam][known[:, t], t] = intercept + now @ beta
    return out


def predict_all(panel: Panel, h: int) -> dict[Spec, np.ndarray]:
    """후보마다 (지역, 월) 예측: 예측 시점 t 에서 본 h개월 뒤 로그 변화. 마지막 열이 기준 월에서 본 실제 예측이다."""
    y = np.log(panel.index)
    out = {Spec("drift", k=k, phi=phi): drift_change(y, k, phi, h) for k in DRIFT_K for phi in DRIFT_PHI}
    if panel.pooled:
        start = max(0, _number(EVAL_FROM) - _number(panel.months[0]))
        fitted = pooled_change(build_features(panel), y, h, RIDGE_LAMBDA, start)
        out.update({Spec("pooled-ridge", lam=lam): fitted[lam] for lam in RIDGE_LAMBDA})
    return out


# ── 굴림 검증 ─────────────────────────────────────────────────────────────

def _points(pred, actual) -> np.ndarray:
    """예측 오차를 변화율의 퍼센트포인트로: (예측 변화율 − 실제 변화율) × 100."""
    return 100 * (np.exp(pred) - np.exp(actual))


def evaluate(pred: np.ndarray, actual: np.ndarray, cells: np.ndarray) -> dict:
    """cells 칸에서 모델과 직전 값 유지(변화 0)의 평균 절대 오차. skill = 1 − 모델 ÷ 직전 값 유지."""
    count = int(cells.sum())
    if not count:
        return {"mae": None, "baseline_mae": None, "skill": None, "n": 0}
    model = float(np.abs(_points(pred, actual))[cells].mean())
    naive = float(np.abs(_points(0.0, actual))[cells].mean())
    return {"mae": model, "baseline_mae": naive, "skill": 1 - model / naive if naive > 1e-12 else None, "n": count}


@dataclass
class Backtest:
    chosen: Spec
    table: list[dict]                 # 후보별 선택 구간 오차. 검증 구간의 오차는 여기서 계산하지 않는다(선택에 닿지 않게)
    pred: dict[int, np.ndarray]       # h → 고른 사양의 예측 로그 변화 (지역, 예측 시점)
    actual: dict[int, np.ndarray]     # h → 실제 로그 변화. 아직 관측되지 않은 칸은 NaN
    select: np.ndarray                # 선택 구간에서 후보 모두를 비교할 수 있는 칸 (지역, 예측 시점)
    test: np.ndarray                  # 검증 구간의 예측 시점 (월)
    start: int                        # 굴림 검증을 시작하는 예측 시점의 자리


def backtest(panel: Panel) -> Backtest:
    """후보를 모두 굴려 보고, 선택 구간의 3개월 뒤 오차(지역을 합친 MAE)가 가장 작은 사양 하나를 고른다."""
    y = np.log(panel.index)
    numbers = _number(panel.months[0]) + np.arange(len(panel.months))
    select_months = (numbers >= _number(EVAL_FROM)) & (numbers <= _number(SELECT_TO))
    test = numbers >= _number(TEST_FROM)
    actual = {h: _ahead(y, h) for h in HORIZONS}
    candidates = {h: predict_all(panel, h) for h in HORIZONS}
    head = candidates[HEADLINE]
    # 후보마다 예측할 수 있는 칸이 다르면 비교가 공정하지 않으므로 모두가 예측한 칸에서만 잰다.
    common = np.isfinite(actual[HEADLINE]) & np.all([np.isfinite(pred) for pred in head.values()], axis=0)
    select = common & select_months
    if not select.any():
        raise NoData("사양을 고를 만큼 자료가 길지 않습니다.")
    table = [{"spec": spec, "name": spec.name, "text": spec.text, "validation_mae": evaluate(pred, actual[HEADLINE], select)["mae"]}
             for spec, pred in head.items()]
    chosen = min(table, key=lambda row: row["validation_mae"])["spec"]      # 같으면 앞에 둔(단순한) 후보
    return Backtest(chosen, table, {h: candidates[h][chosen] for h in HORIZONS}, actual, select, test,
                    max(0, _number(EVAL_FROM) - int(numbers[0])))


def band(errors: np.ndarray) -> tuple[float, float] | None:
    """로그 오차(실제 − 예측)의 10%·90% 분위. 예측값이 범위 밖에 놓이지 않게 0 을 포함하도록 넓힌다.
    분위는 (n + 1) 기준(weibull)으로 잡는다. numpy 기본값(선형 보간)은 오차 n 개로 만든 범위가 새 값을 0.8 × (n − 1) ÷ (n + 1) 만큼만
    덮어서, 모의 자료 200개에서 적중률이 77.7% 로 나왔다(2026-12-03 측정). 바꾼 뒤 80.2%."""
    errors = errors[np.isfinite(errors)]
    if errors.size < MIN_BAND:
        return None
    low, high = np.quantile(errors, (0.1, 0.9), method="weibull")
    return min(float(low), 0.0), max(float(high), 0.0)


def coverage(errors: np.ndarray, test: np.ndarray, h: int) -> tuple[np.ndarray, np.ndarray]:
    """80% 범위가 실제로 맞았는지. 검증 구간의 예측 시점 t 마다 그때 이미 알려진 오차(s + h ≤ t)만으로 범위를 만들고,
    t 의 실제 오차가 그 안에 들었는지 센다. (지역별 맞은 수, 지역별 센 수)"""
    hits, counts = np.zeros(len(errors), dtype=int), np.zeros(len(errors), dtype=int)
    for t in np.flatnonzero(test):
        for row in range(len(errors)):
            error = errors[row, t]
            limits = band(errors[row, :max(0, t - h + 1)]) if np.isfinite(error) else None
            if limits:
                counts[row] += 1
                hits[row] += limits[0] <= error <= limits[1]
    return hits, counts


# ── 결과 만들기 ───────────────────────────────────────────────────────────

def _round(value, digits: int):
    """없는 값은 None. −0.0 은 0.0 으로."""
    return None if value is None or not math.isfinite(value) else round(float(value), digits) + 0.0


def _signed(value: float, digits: int = 1) -> str:
    """'+2.1' · '-0.4' · '0.0'. 0 으로 반올림되면 부호를 붙이지 않는다."""
    rounded = round(value, digits)
    return f"{0:.{digits}f}" if rounded == 0 else f"{rounded:+.{digits}f}"


def _topic(word: str) -> str:
    """받침이 있으면 '은', 없으면 '는' (예: 수급동향은 · 지수는)."""
    return word + ("은" if (ord(word[-1]) - 0xAC00) % 28 else "는")


def confidence_of(skill: float | None) -> str | None:
    if skill is None or skill <= MIN_SKILL:
        return None
    return "높음" if skill >= 0.30 else "보통" if skill >= 0.10 else "낮음"


def alert_of(change_pct: float | None) -> str | None:
    if change_pct is None:
        return None
    return "up" if change_pct >= ALERT_UP else "down" if change_pct <= ALERT_DOWN else "mid"


def alert_record(pred: np.ndarray, actual: np.ndarray, cells: np.ndarray) -> dict:
    """경보의 지난 성적. cells 칸마다 예측이 가리킨 단계와, 3개월 뒤 실제 변화율로 본 단계를 같은 기준으로 매겨 센다.
    flagged = 경보를 낸 수 · happened = 실제로 그랬던 수 · right = 둘이 겹친 수."""
    said = [alert_of(_round(value, 1)) for value in (np.exp(pred[cells]) - 1) * 100]
    real = [alert_of(_round(value, 1)) for value in (np.exp(actual[cells]) - 1) * 100]
    return {kind: {"flagged": said.count(kind), "happened": real.count(kind),
                   "right": sum(one == kind == other for one, other in zip(said, real))} for kind in ("up", "down")}


def _context(panel: Panel, row: int) -> list[dict]:
    """그 지역의 최근 지표 값(참고용). 지표마다 그 지역에서 값이 있는 가장 최근 달을 쓰고 그 달을 함께 적는다."""
    items = []

    def latest(values):
        seen = np.flatnonzero(np.isfinite(values))
        return int(seen[-1]) if seen.size else None

    def moved(label, values, back):
        at = latest(values)
        if at is not None and at >= back and np.isfinite(values[at - back]):
            items.append({"label": label, "value": _signed((values[at] / values[at - back] - 1) * 100) + "%", "period": panel.months[at]})

    def level(label, values):
        at = latest(values)
        if at is not None:
            items.append({"label": label, "value": f"{values[at]:.1f}", "period": panel.months[at]})

    moved("월세 3개월 변화", panel.index[row], 3)
    moved("월세 1년 변화", panel.index[row], 12)
    for var, label in ((JEONSE, "전세 3개월 변화"), (SALE, "매매 3개월 변화")):
        if var in panel.inputs:
            moved(label, panel.inputs[var][row], 3)
    for var, label in ((RENT_DEMAND, "월세 수급"), (JEONSE_DEMAND, "전세 수급")):
        if var in panel.inputs:
            level(label, panel.inputs[var][row])
    return items


def _unit(panel: Panel) -> str:
    """지수의 기준 시점: 모든 지역이 100 인 달을 자료에서 찾는다."""
    for column in range(len(panel.months) - 1, -1, -1):
        values = panel.index[:, column][np.isfinite(panel.index[:, column])]
        if values.size and np.allclose(values, 100.0, rtol=0, atol=1e-6):
            year, month = panel.months[column].split("-")
            return f"지수 ({year}.{month} = 100)"
    return "지수 (원자료 기준)"


def _span(months: list[str], cells: np.ndarray) -> tuple[str | None, str | None]:
    scored = np.flatnonzero(cells.any(axis=0))
    return (months[scored[0]], months[scored[-1]]) if scored.size else (None, None)


def compute(metrics: dict[str, dict]) -> dict:
    """응답 전체를 만든다: 굴림 검증 → 사양 선택 → 지역별 공개 여부 → 기준 월에서 본 1~3개월 뒤 예측."""
    panel = build_panel(metrics)
    result = backtest(panel)
    months, size = panel.months, len(panel.months)
    base = months[-1]
    ahead = [_label(_number(base) + h) for h in HORIZONS]
    counted = np.arange(size) >= result.start                      # 굴림 검증을 시작한 예측 시점부터의 오차만 쓴다
    errors = {h: np.where(counted, result.actual[h] - result.pred[h], np.nan) for h in HORIZONS}   # 로그 오차 = 실제 − 예측
    scored = np.isfinite(errors[HEADLINE]) & result.test          # 검증 구간에서 실제와 비교할 수 있는 칸
    hits, counts = coverage(errors[HEADLINE], result.test, HEADLINE)
    test_from, test_to = _span(months, scored)
    period = f"{test_from}~{test_to}" if test_from else f"{TEST_FROM} 이후"

    regions = []
    for row, name in enumerate(SIDO):
        now = panel.index[row, -1]
        stats = evaluate(result.pred[HEADLINE][row], result.actual[HEADLINE][row], scored[row])
        skill = _round(stats["skill"], 3)
        changes = {h: result.pred[h][row, -1] for h in HORIZONS}
        limits = {h: band(errors[h][row]) for h in HORIZONS}
        if not np.isfinite(now):
            reason = f"기준 월({base})의 지수가 없어 예측하지 않았습니다."
        elif stats["n"] < MIN_TEST:
            reason = f"검증 기간에 비교한 시점이 {stats['n']}개로, 기준인 {MIN_TEST}개보다 적습니다."
        elif skill is None:
            reason = "검증 기간에 지수가 움직이지 않아 직전 값 유지와 비교할 수 없습니다."
        elif skill <= MIN_SKILL:
            reason = f"검증 기간({period})에 직전 값 유지보다 오차가 작지 않았습니다."
        elif not all(np.isfinite(changes[h]) and limits[h] for h in HORIZONS):
            reason = "예측에 쓰는 지표의 최근 값이 없어 예측하지 않았습니다."
        else:
            reason = None
        path = []
        for h, month in zip(HORIZONS, ahead):
            point = now * np.exp(changes[h]) if reason is None else None
            path.append({"period": month, "point": _round(point, 1),
                         "lo": _round(point * np.exp(limits[h][0]), 1) if reason is None else None,
                         "hi": _round(point * np.exp(limits[h][1]), 1) if reason is None else None})
        # 표시하는 값(소수 한 자리 변화율, 소수 세 자리 skill)으로 경보와 신뢰도를 정한다. 화면의 숫자와 표시가 어긋나지 않는다.
        change = _round((np.exp(changes[HEADLINE]) - 1) * 100, 1) if reason is None else None
        regions.append({
            "region": name, "published": reason is None, "reason": reason, "now": _round(now, 1),
            "point": path[-1]["point"], "change_pct": change, "lo": path[-1]["lo"], "hi": path[-1]["hi"],
            "confidence": confidence_of(skill) if reason is None else None, "alert": alert_of(change),
            "word": trend_word(change, HEADLINE) if change is not None else None, "path": path,
            "history": {"periods": months[-HISTORY:], "values": [_round(value, 1) for value in panel.index[row, -HISTORY:]]},
            "backtest": {"mae": _round(stats["mae"], 4), "baseline_mae": _round(stats["baseline_mae"], 4), "skill": skill,
                         "coverage80": _round(hits[row] / counts[row], 3) if counts[row] else None, "n": stats["n"]},
            "context": _context(panel, row),
        })

    pooled = evaluate(result.pred[HEADLINE], result.actual[HEADLINE], scored)
    selected = evaluate(result.pred[HEADLINE], result.actual[HEADLINE], result.select)
    select_from, select_to = _span(months, result.select)
    covered = _round(hits.sum() / counts.sum(), 3) if counts.sum() else None
    shown = [item for item in regions if item["published"]]
    open_rows = np.array([item["published"] for item in regions])
    record = alert_record(result.pred[HEADLINE], result.actual[HEADLINE], scored & open_rows[:, None])
    notes = ["모델 결과이며 확정된 전망이 아닙니다.",
             f"검증 기간({period}에 만든 예측)에 3개월 뒤 오차가 직전 값 유지보다 작았던 지역만 예측을 공개합니다. "
             "나머지 지역은 지금까지의 흐름만 보여 줍니다.",
             "직전 값 유지는 낮은 기준입니다. 공개는 그 기준보다 오차가 작았다는 뜻이며, 예측이 정확하다는 뜻이 아닙니다.",
             "80% 범위는 그 지역의 지난 예측 오차 가운데 아래 10%와 위 10%를 뺀 구간을 예측값에 붙인 것입니다."
             + (f" 검증 기간에 실제 값이 이 범위 안에 든 비율은 지역을 합쳐 {covered * 100:.0f}%였고, 지역마다 다릅니다." if covered is not None else ""),
             f"경보는 예측값이 기준을 넘는지만 본 것입니다. 검증 기간의 성적: 급등 경계 {record['up']['flagged']}번 중 {record['up']['right']}번이 "
             f"실제 급등(3개월 뒤 {ALERT_UP:+.1f}% 이상)이었고, 실제 급등 {record['up']['happened']}번 중 {record['up']['right']}번을 미리 가리켰습니다. "
             f"급락 경계는 {record['down']['flagged']}번 중 {record['down']['right']}번이 실제 급락({ALERT_DOWN:+.1f}% 이하)이었고, "
             f"실제 급락 {record['down']['happened']}번 중 {record['down']['right']}번을 미리 가리켰습니다.",
             "오차(MAE)의 단위는 3개월 변화율의 퍼센트포인트입니다.",
             "지수는 조사한 다음 달에 공표됩니다. 기준 월은 공표된 가장 최근 달이고, 예측 기간은 그 달부터 셉니다.",
             "함께 보여 주는 지표(context)는 그 지역의 최근 값이며, 예측의 원인 설명이 아닙니다."]
    notes += [f"{_topic(INPUT_NAMES[var])} 기준 월보다 {lag}개월 늦게 공표되어, 예측 시점마다 {lag}개월 전 값을 썼습니다."
              for var, lag in panel.lags.items() if lag and result.chosen.name == "pooled-ridge"]
    if not panel.pooled:
        notes.append("설명 변수 일부를 받지 못해 회귀 후보(pooled-ridge)는 평가하지 않았습니다.")
    return {
        "target": TARGET, "label": LABEL, "unit": _unit(panel), "horizon": HEADLINE, "base_period": base, "target_period": ahead[-1],
        "model": {
            "name": result.chosen.name, "spec": result.chosen.text, "features": result.chosen.features, "baseline": "직전 값 유지",
            "validation": {"from": select_from, "to": select_to, "mae": _round(selected["mae"], 4),
                           "baseline_mae": _round(selected["baseline_mae"], 4)},
            "test": {"from": test_from, "to": test_to, "mae": _round(pooled["mae"], 4), "baseline_mae": _round(pooled["baseline_mae"], 4),
                     "skill": _round(pooled["skill"], 3), "coverage80": covered, "n": pooled["n"]},
            "candidates": [{"name": row["name"], "spec": row["text"], "validation_mae": _round(row["validation_mae"], 4)} for row in result.table],
        },
        "rules": {
            "publish": f"검증 기간({TEST_FROM} 이후의 예측 시점)에 3개월 뒤 오차(MAE)가 직전 값 유지보다 작고(skill > {MIN_SKILL:g}), "
                       f"비교한 시점이 {MIN_TEST}개 이상인 지역만 공개",
            "alert_up": ALERT_UP, "alert_down": ALERT_DOWN,
            "confidence": "skill 0.30 이상 높음 · 0.10 이상 보통 · 0 초과 낮음 (skill = 1 − 모델 MAE ÷ 직전 값 유지 MAE). "
                          "낮음은 흐름이 없는 자료에서도 우연히 나올 수 있는 크기입니다.",
        },
        "regions": regions,
        "summary": {"published": len(shown), "withheld": [item["region"] for item in regions if not item["published"]],
                    "up": [item["region"] for item in shown if item["alert"] == "up"],
                    "down": [item["region"] for item in shown if item["alert"] == "down"]},
        "data_fetched_at": panel.fetched_at, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notes": notes,
    }


# ── 캐시 ──────────────────────────────────────────────────────────────────

def _key(metrics: dict[str, dict]) -> str:
    """자료가 같은지 가리는 열쇠: 기준 월 + 가장 늦은 수집 시각 + 값의 지문."""
    used = {var: metrics[var] for var in VARS if var in metrics}
    latest = ((used.get(TARGET) or {}).get("periods") or [""])[-1]
    fetched = max((metric.get("fetched_at") or "" for metric in used.values()), default="")
    body = json.dumps([[var, metric.get("periods"), metric.get("series")] for var, metric in used.items()], ensure_ascii=False)
    return f"{latest}|{fetched}|{hashlib.sha1(body.encode()).hexdigest()[:12]}"


def get_forecast() -> dict:
    """예측 결과. 자료가 같으면 6시간 동안 다시 계산하지 않는다."""
    metrics = load_panel()
    key = _key(metrics)
    hit = _results.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    with _lock:                                      # 동시에 온 첫 요청들이 같은 계산을 여러 번 하지 않게
        hit = _results.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        started = time.perf_counter()
        result = compute(metrics)
        logger.info("forecast computed in %.2fs (%s, %s published)", time.perf_counter() - started, key, result["summary"]["published"])
        _results.clear()                             # 자료가 바뀌면 옛 결과는 쓸 일이 없다
        _results[key] = (time.time() + RESULT_TTL, result)
    return result
