"""시장 훑어보기 — 17개 시도 × 주요 지표를 같은 규칙으로 계산해 세 화면이 함께 쓴다.

- 지역 비교 표(/ai/regions/table): 지표별 현재 값과 17개 시도 중 순위
- 시장 특이점(/ai/signals): 그 지역의 지난 값들과 견주어 평소 범위를 벗어난 지표
- 지역 검토 보고서(/ai/region/report)의 '지역 상황' 표

모든 숫자는 지표 API(/indicators/bundle) 값으로 코드가 계산한다. LLM 은 이 모듈을 부르지 않고, 이 모듈도 LLM 을 부르지 않는다.
'특이점'은 좋고 나쁨의 판단이 아니다: 그 지역·그 지표의 2016년 이후 값들 가운데 지금 값이 얼마나 드문지를 잰 것이다.
"""

import hashlib
import math
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import requests

from app.services import cache
from app.services.regions import SIDO

PANEL_TTL = 15 * 60        # 지표 묶음: 운영 CDN 이 1시간 캐시하므로 15분이면 충분하다
RESULT_TTL = 15 * 60
MIN_HISTORY = 36           # 지난 값이 3년치보다 적으면 드문 정도를 재지 않는다
THRESHOLD = 2.0            # |z| 가 이 이상이고 지난 값의 위·아래 5% 안이면 특이점으로 본다
STRONG = 3.0
TAIL = 5                   # 백분위 기준(%)
MIN_RANKED = 12            # 같은 달 값이 있는 시도가 이보다 적으면 순위를 매기지 않는다
MAX_SIGNALS = 40
BASELINE_MONTHS = 24       # 같은 규칙을 지난 몇 달에 적용해 '평소에는 몇 건이 표시되는지'를 센다
SPARK_MONTHS = 60


_lock = threading.Lock()


class UpstreamError(Exception):
    """지표 API 에서 자료를 받지 못함."""


@dataclass(frozen=True)
class Spec:
    """지표 하나를 보는 방법.

    base   현재 값을 만드는 방법: level(그대로) · ma3(3개월 평균) · sum12(12개월 합) · share3(3개월 합의 비중, match2 가 분모)
    change 1년 전과 견주는 방법: pct(변화율 %) · diff(차이)
    signal 드문 정도를 잴 값: 'change'(1년 변화) 또는 'base'(현재 수준)
    """
    key: str
    var: str
    label: str          # 표의 머리글
    short: str          # 열지도의 좁은 머리글
    phrase: str         # 문장에 쓰는 이름
    driver: str
    base: str
    change: str
    signal: str
    unit: str = ""      # 현재 값의 단위
    digits: int = 1
    change_digits: int = 1
    match: str = ""     # 같은 변수의 여러 계열 가운데 고를 이름의 끝부분
    match2: str = ""
    note: str = ""


DRIVER_NAMES = {"demand": "임차수요", "supply": "공급·재고", "finance": "매매·전세", "rental": "임대 수급", "trigger": "시장심리", "macro": "금리·거시"}

SPECS = (
    Spec("rent_yoy", "V001", "월세지수 1년 변화", "월세", "월세통합가격지수의 1년 전 대비 변화율", "rental", "level", "pct", "change"),
    Spec("jeonse_yoy", "V026", "전세지수 1년 변화", "전세", "아파트 전세가격지수의 1년 전 대비 변화율", "finance", "level", "pct", "change"),
    Spec("sale_yoy", "V002", "매매지수 1년 변화", "매매", "아파트 매매가격지수의 1년 전 대비 변화율", "finance", "level", "pct", "change"),
    Spec("jeonse_ratio", "V003", "전세가율", "전세가율", "아파트 전세가율", "finance", "level", "diff", "base", unit="%",
         note="전세 보증금이 매매가격에서 차지하는 평균 비율"),
    Spec("conversion", "V004", "전월세전환율", "전환율", "아파트 전월세전환율", "finance", "level", "diff", "base", unit="%", digits=2, change_digits=2,
         note="전세를 월세로 바꿀 때 적용하는 연 환산 비율"),
    Spec("rent_supply", "V005", "월세 수급", "월세수급", "아파트 월세수급동향 지수", "rental", "level", "diff", "base",
         note="100 을 넘으면 찾는 사람이 내놓는 사람보다 많다는 뜻(한국부동산원)"),
    Spec("jeonse_supply", "V032", "전세 수급", "전세수급", "아파트 전세수급동향 지수", "rental", "level", "diff", "base"),
    Spec("sale_supply", "V031", "매매 수급", "매매수급", "아파트 매매수급동향 지수", "finance", "level", "diff", "base"),
    Spec("sale_tx", "V007", "매매 거래량 1년 변화", "매매거래", "아파트 매매 실거래 건수(3개월 평균)의 1년 전 대비 변화율", "finance", "ma3", "pct", "change", unit="건", digits=0,
         note="신고기한 때문에 아직 바뀌는 최근 3개월은 빼고 계산"),
    Spec("rent_tx", "V006", "전월세 거래량 1년 변화", "전월세거래", "아파트 전월세 실거래 건수(3개월 평균)의 1년 전 대비 변화율", "rental", "ma3", "pct", "change", unit="건", digits=0,
         match=" 전체", note="신고기한 때문에 아직 바뀌는 최근 3개월은 빼고 계산"),
    Spec("wolse_share", "V006", "월세 거래 비중", "월세비중", "아파트 전월세 실거래 가운데 월세 비중(3개월)", "rental", "share3", "diff", "base", unit="%",
         match="월세(보증부포함)", match2=" 전체", note="보증부 월세 포함"),
    Spec("unsold", "V038", "미분양", "미분양", "미분양 주택", "supply", "level", "pct", "base", unit="호", digits=0),
    Spec("permits", "V021", "인허가 1년 변화", "인허가", "아파트 인허가 호수(12개월 합)의 1년 전 대비 변화율", "supply", "sum12", "pct", "change", unit="호", digits=0),
    Spec("completions", "V023", "준공 1년 변화", "준공", "아파트 준공 호수(12개월 합)의 1년 전 대비 변화율", "supply", "sum12", "pct", "change", unit="호", digits=0),
    Spec("net_migration", "V012", "순이동 (12개월)", "순이동", "순이동자 수(12개월 합)", "demand", "sum12", "diff", "base", unit="명", digits=0, change_digits=0,
         note="전입에서 전출을 뺀 수. 0 보다 크면 들어온 사람이 더 많다"),
    Spec("households_yoy", "V010", "세대수 1년 변화", "세대수", "주민등록 세대수의 1년 전 대비 변화율", "demand", "level", "pct", "change", unit="세대", digits=0, change_digits=2),
    Spec("sentiment", "V037", "소비심리", "심리", "주택시장 소비심리지수", "trigger", "level", "diff", "base",
         note="100 을 넘으면 가격 상승·거래 증가를 예상한 응답이 더 많다는 뜻(국토연구원)"),
)
# 전국 공통 지표 (시도별 값이 없다): 금리와 물가
NATION_SPECS = (
    Spec("base_rate", "V043", "한국은행 기준금리", "기준금리", "한국은행 기준금리", "macro", "level", "diff", "base", unit="%", digits=2, change_digits=2),
    Spec("mortgage_rate", "V056", "주택담보대출 금리", "주담대", "예금은행 주택담보대출 금리(신규취급액)", "macro", "level", "diff", "base", unit="%", digits=2, change_digits=2),
    Spec("jeonse_rate", "V057", "전세자금대출 금리", "전세대출", "예금은행 전세자금대출 금리(신규취급액)", "macro", "level", "diff", "base", unit="%", digits=2, change_digits=2),
    Spec("housing_loan_yoy", "V069", "주택관련 가계대출 1년 변화", "주택대출", "예금취급기관 주택관련 가계대출의 1년 전 대비 변화율", "macro", "level", "pct", "change",
         unit="십억원", digits=0, match="(주택관련)"),
    Spec("cpi_yoy", "V048", "소비자물가 1년 변화", "물가", "소비자물가지수의 1년 전 대비 변화율", "macro", "level", "pct", "change"),
)
BY_KEY = {spec.key: spec for spec in SPECS + NATION_SPECS}
VARS = sorted({spec.var for spec in SPECS + NATION_SPECS})

VIEWS = (
    {"id": "rent", "label": "월세 수익 관점", "description": "월세를 받으려는 사람이 먼저 보는 지표: 월세로 바꿀 때의 비율, 월세의 흐름과 수급, 임차 수요",
     "columns": ["conversion", "rent_yoy", "rent_supply", "wolse_share", "rent_tx", "jeonse_ratio", "sale_yoy", "unsold", "net_migration", "households_yoy"],
     "reading": ["전월세전환율은 전세 보증금을 월세로 바꿀 때 적용하는 연 환산 비율입니다. 같은 보증금 차이라면 이 비율이 높은 지역에서 월세가 큽니다.",
                 "월세 수급이 100 을 넘으면 월세를 찾는 사람이 내놓는 사람보다 많다는 뜻입니다.",
                 "순이동과 세대수는 집을 빌릴 사람이 늘고 있는지를 보는 지표입니다.",
                 "수익률을 계산하려면 매입가격, 세금, 공실, 대출 이자를 따로 넣어야 합니다. 이 표는 지역을 견주는 재료이며 투자 권유가 아닙니다."]},
    {"id": "live", "label": "거주 결정 관점", "description": "살 집을 정할 때 보는 지표: 매매·전세·월세가 각각 어떻게 움직였는지, 전세와 월세의 상대 비용",
     "columns": ["sale_yoy", "jeonse_yoy", "rent_yoy", "jeonse_ratio", "conversion", "sale_supply", "jeonse_supply", "rent_supply", "unsold", "sentiment"],
     "reading": ["매매·전세·월세의 1년 변화를 나란히 보면 어느 쪽의 부담이 더 빠르게 늘었는지 알 수 있습니다.",
                 "전세가율이 높으면 매매가격과 전세 보증금의 차이가 작다는 뜻입니다. 보증금을 돌려받을 수 있는지 확인할 때 함께 봅니다.",
                 "전세와 월세의 한 달 비용은 지역 브리핑의 비용 비교에서 직접 계산할 수 있습니다."]},
    {"id": "supply", "label": "공급·수요 관점", "description": "사업을 검토할 때 보는 지표: 새로 들어올 물량, 팔리지 않은 물량, 사람의 이동",
     "columns": ["permits", "completions", "unsold", "sale_tx", "net_migration", "households_yoy", "sale_yoy", "jeonse_ratio", "sentiment"],
     "reading": ["인허가는 앞으로 지어질 물량, 준공은 이미 들어온 물량입니다. 12개월 합으로 견주어 달마다의 출렁임을 줄였습니다.",
                 "미분양은 분양했지만 팔리지 않은 주택 수입니다. 지역마다 주택 수가 달라 호수만으로 견주기 어렵습니다.",
                 "지표마다 공표 시점이 달라 기준 월을 함께 봐야 합니다."]},
)


# ── 자료 읽기 ─────────────────────────────────────────────────────────────

def fetch_panel() -> dict:
    base = os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or "https://www.khmi.kr/api"
    try:
        # set=all 로 받는다: vars= 로 고르면 Open API 로 매일 받는 계열만 오고, 기본 패널에만 있는 계열
        # (전월세 실거래의 월세·전세 구분, 주택관련 가계대출)이 빠진다 (2026-12-03 확인). 응답은 CDN 이 캐시한다.
        response = requests.get(base + "/indicators/bundle", params={"set": "all"},
                                timeout=(5, 60), headers={"User-Agent": "KHMI-AI/0.1 (market scan)"})
        response.raise_for_status()
        metrics = response.json()["metrics"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError("지표 API 에서 자료를 받지 못했습니다.") from exc
    wanted = set(VARS)
    return {"metrics": [metric for metric in metrics if metric.get("var") in wanted and metric.get("scope") in ("sido", "nation")]}


def load_panel() -> dict:
    return cache.get_or_set("ai:scan:panel", PANEL_TTL, fetch_panel)


def _find(panel: dict, var: str, scope: str, match: str = "") -> dict | None:
    for metric in panel["metrics"]:
        if metric["var"] == var and metric["scope"] == scope and metric["label"].endswith(match):
            return metric
    return None


def _array(values) -> np.ndarray:
    return np.array([np.nan if value is None else float(value) for value in values], dtype=float)


def _confirmed(metric: dict) -> int:
    """잠정값이 시작되기 전까지의 길이. 실거래 건수는 신고기한 때문에 최근 3개월이 아직 바뀐다."""
    start = metric.get("provisional_from")
    return metric["periods"].index(start) if start in metric["periods"] else len(metric["periods"])


def _rolling(x: np.ndarray, window: int, mean: bool) -> np.ndarray:
    out = np.full(len(x), np.nan)
    for t in range(window - 1, len(x)):
        part = x[t - window + 1:t + 1]
        if not np.isnan(part).any():
            out[t] = part.mean() if mean else part.sum()
    return out


def _lag(x: np.ndarray, months: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    out[months:] = x[:-months]
    return out


def _region_series(panel: dict, spec: Spec, region: str, scope: str = "sido"):
    """(기간, 현재 값 계열, 1년 변화 계열, 원 계열). 계열이 없으면 None."""
    metric = _find(panel, spec.var, scope, spec.match)
    if not metric or region not in metric["series"]:
        return None
    end = _confirmed(metric)
    periods = metric["periods"][:end]
    raw = _array(metric["series"][region][:end])
    if spec.base == "ma3":
        base = _rolling(raw, 3, mean=True)
    elif spec.base == "sum12":
        base = _rolling(raw, 12, mean=False)
    elif spec.base == "share3":
        whole = _find(panel, spec.var, scope, spec.match2)
        if not whole or region not in whole["series"]:
            return None
        total = _rolling(_array(whole["series"][region][:end]), 3, mean=False)
        with np.errstate(divide="ignore", invalid="ignore"):
            base = np.where(total > 0, _rolling(raw, 3, mean=False) / total * 100, np.nan)
    else:
        base = raw
    before = _lag(base, 12)
    with np.errstate(divide="ignore", invalid="ignore"):
        change = np.where(before > 0, (base / before - 1) * 100, np.nan) if spec.change == "pct" else base - before
    return {"periods": periods, "base": base, "change": change, "signal": change if spec.signal == "change" else base,
            "metric": metric}


def _last(x: np.ndarray) -> int | None:
    valid = np.flatnonzero(~np.isnan(x))
    return int(valid[-1]) if len(valid) else None


# ── 표기 ──────────────────────────────────────────────────────────────────

def _number(value: float, digits: int) -> str:
    return f"{value:,.{digits}f}"


def _signed(value: float, digits: int = 1) -> str:
    """'+2.1' · '-0.4' · '0.0'. 0 으로 반올림되면 부호를 붙이지 않는다."""
    rounded = round(value, digits)
    return f"{0:.{digits}f}" if rounded == 0 else f"{rounded:+,.{digits}f}"


def show_base(spec: Spec, value: float) -> str:
    return f"{_number(value, spec.digits)}{spec.unit if spec.unit != '십억원' else '십억 원'}"


def show_change(spec: Spec, value: float) -> str:
    if spec.change == "pct":
        return _signed(value, spec.change_digits) + "%"
    return _signed(value, spec.change_digits) + ("%p" if spec.unit == "%" else spec.unit)


def show_signal(spec: Spec, value: float) -> str:
    return show_change(spec, value) if spec.signal == "change" else show_base(spec, value)


def _ym(period: str) -> str:
    year, month = period.split("-")
    return f"{year}년 {int(month)}월"


def _ro(shown: str) -> str:
    """'120.3' → '120.3으로', '7.20%' → '7.20%로'. 숫자나 단위의 끝소리에 맞춘다."""
    last = shown[-1]
    if last.isdigit():
        return shown + ("으로" if last in "036" else "로")      # 영·삼·육은 받침이 있다 (일·칠·팔의 ㄹ 받침은 '로')
    if last in "%p":
        return shown + "로"                                     # 퍼센트 · 퍼센트포인트
    code = (ord(last) - 0xAC00) % 28 if "가" <= last <= "힣" else 0
    return shown + ("로" if code in (0, 8) else "으로")


def _topic(word: str) -> str:
    """받침이 있으면 '은', 없으면 '는'. 괄호로 끝나면 괄호 앞 글자를 본다."""
    core = word.rstrip(")")
    core = core[:core.rfind("(")] if word.endswith(")") and "(" in core else core
    last = core.strip()[-1]
    return word + ("은" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는")


# ── 드문 정도 ─────────────────────────────────────────────────────────────

def center_spread(history: np.ndarray) -> tuple[float, float] | None:
    """지난 값들의 가운데(중앙값)와 흩어진 정도(중앙값 절대편차, MAD). 지난 값이 3년치보다 적으면 None.

    평균·표준편차 대신 중앙값·MAD 를 쓰는 이유: 2020~2021년 같은 급등기의 값 몇 개가 '평소 범위'를 넓혀 버리지 않게 하기 위해서다.
    """
    history = history[~np.isnan(history)]
    if len(history) < MIN_HISTORY:
        return None
    center = float(np.median(history))
    spread = float(np.median(np.abs(history - center))) * 1.4826
    if spread <= 1e-9:
        spread = float(history.std())
    return center, spread


def robust_z(history: np.ndarray, now: float, floor: float = 0.0) -> float | None:
    """지금 값이 가운데에서 흩어진 정도의 몇 배만큼 떨어져 있는지. floor 는 흩어진 정도의 하한이다."""
    measured = center_spread(history)
    if not measured:
        return None
    center, spread = measured
    spread = max(spread, floor)
    return None if spread <= 1e-9 else (now - center) / spread


def is_signal(cell: dict) -> bool:
    """평소 범위 밖인가: 흩어진 정도의 THRESHOLD 배 이상 떨어져 있고, 지난 값의 위(아래) TAIL% 안에 든다.

    두 조건을 함께 보는 이유: 값이 거의 움직이지 않던 계열(예: 미분양이 늘 0 에 가깝던 지역)은 흩어진 정도가 아주 작아
    조금만 움직여도 배수가 커진다. 백분위 조건이 그런 경우를 걸러 낸다 (2026-12-03 실제 자료에서 세종 미분양 43호가 걸려 나와 넣었다).
    """
    if cell["z"] is None or cell["percentile"] is None or abs(cell["z"]) < THRESHOLD:
        return False
    return cell["percentile"] >= 100 - TAIL if cell["z"] > 0 else cell["percentile"] <= TAIL


def _record(signal: np.ndarray, index: int, periods: list[str], high: bool, percentile: int) -> str | None:
    """지금 값이 얼마나 드문지를 말로: '2017년 이후 가장 높은 수준' · '3년 2개월 만에 가장 높은 수준' · '2017년 이후 지난 값의 97%보다 높은 수준'."""
    now = signal[index]
    earlier = [t for t in range(index) if not math.isnan(signal[t])]
    if len(earlier) < MIN_HISTORY:
        return None
    word = "높은" if high else "낮은"
    since = periods[earlier[0]][:4]
    beaten = [t for t in earlier if (signal[t] >= now if high else signal[t] <= now)]
    if not beaten:
        return f"{since}년 이후 가장 {word} 수준"
    months = index - beaten[-1]
    if months >= 12:
        years, rest = divmod(months, 12)
        return f"{years}년{f' {rest}개월' if rest else ''} 만에 가장 {word} 수준"
    return f"{since}년 이후 지난 값의 {percentile if high else 100 - percentile}%보다 {word} 수준"


def _measure(panel: dict, spec: Spec, region: str, scope: str = "sido") -> dict | None:
    """한 지역·한 지표의 현재 값, 1년 변화, 드문 정도."""
    data = _region_series(panel, spec, region, scope)
    if not data:
        return None
    index = _last(data["signal"])
    if index is None:
        return None
    value = float(data["signal"][index])
    history = data["signal"][:index]
    history = history[~np.isnan(history)]
    start = max(0, index + 1 - SPARK_MONTHS)
    change = None if math.isnan(data["change"][index]) else float(data["change"][index])
    if change is not None and spec.change == "diff":
        # 차이는 화면에 적는 값끼리 뺀다: 52.9% 와 48.6% 를 보여 주면 차이는 +4.3%p 여야 읽는 사람이 직접 맞춰 볼 수 있다.
        # (지역 브리핑의 표와 같은 규칙. 반올림 전 값으로 빼면 +4.4%p 처럼 어긋나는 경우가 생긴다.)
        change = round(float(data["base"][index]), spec.digits) - round(float(data["base"][index - 12]), spec.digits)
    return {
        "spec": spec, "region": region, "period": data["periods"][index], "index": index, "value": value, "display": show_signal(spec, value),
        "base": None if math.isnan(data["base"][index]) else float(data["base"][index]),
        "change": change,
        "stats": center_spread(data["signal"][:index]), "z": None, "record": None,
        "percentile": round(float((history <= value).mean()) * 100) if len(history) else None,
        "history": {"periods": data["periods"][start:index + 1],
                    "values": [None if math.isnan(v) else round(float(v), 3) for v in data["signal"][start:index + 1]]},
        "signal": data["signal"], "periods": data["periods"], "metric": data["metric"],
    }


def _score(cell: dict, floor: float = 0.0) -> None:
    """드문 정도(z)와 그 설명을 채운다. floor: 흩어진 정도의 하한."""
    if not cell["stats"]:
        return
    center, spread = cell["stats"]
    spread = max(spread, floor)
    if spread <= 1e-9:
        return
    cell["z"] = (cell["value"] - center) / spread
    if is_signal(cell):
        cell["record"] = _record(cell["signal"], cell["index"], cell["periods"], cell["z"] > 0, cell["percentile"])


def flag_history(panel: dict) -> dict | None:
    """같은 규칙을 지난 BASELINE_MONTHS 달에 적용했다면 달마다 몇 칸이 표시됐을지.

    k 달 전의 값을 '지금'으로 놓고, 그 달보다 앞선 값들만으로 가운데와 흩어진 정도를 구해 같은 조건을 적용한다(뒤의 값은 쓰지 않는다).
    표시된 칸의 수를 읽는 기준이 된다: 지표가 많으면 그중 몇 칸은 늘 평소 범위 밖에 있기 때문이다.
    """
    counts = [0] * BASELINE_MONTHS
    seen = 0
    for spec in SPECS:
        series = {}
        for region in SIDO:
            data = _region_series(panel, spec, region)
            last = _last(data["signal"]) if data else None
            if last is not None:
                series[region] = (data["signal"], last)
        for back in range(1, BASELINE_MONTHS + 1):
            cells = []
            for signal, last in series.values():
                index = last - back
                if index < MIN_HISTORY or math.isnan(signal[index]):
                    continue
                stats = center_spread(signal[:index])
                if stats:
                    history = signal[:index]
                    history = history[~np.isnan(history)]
                    cells.append((stats, float(signal[index]), round(float((history <= signal[index]).mean()) * 100)))
            if not cells:
                continue
            floor = 0.5 * float(np.median([stats[1] for stats, _, _ in cells]))
            for (center, spread), value, percentile in cells:
                spread = max(spread, floor)
                if spread > 1e-9:
                    seen += 1
                    counts[back - 1] += is_signal({"z": (value - center) / spread, "percentile": percentile})
    if not seen:
        return None
    return {"months": BASELINE_MONTHS, "mean": round(sum(counts) / len(counts), 1), "low": min(counts), "high": max(counts)}


def _rank(mine: float, values: list[float]) -> int:
    return 1 + sum(1 for value in values if value > mine)


def scan(panel: dict | None = None) -> dict:
    """17개 시도 × SPECS 와 전국 지표를 모두 계산한다. 화면별 응답은 이 결과에서 만든다."""
    panel = load_panel() if panel is None else panel
    cells: dict[str, dict[str, dict]] = {region: {} for region in SIDO}
    for spec in SPECS:
        measured = {region: _measure(panel, spec, region) for region in SIDO}
        # 흩어진 정도의 하한: 시도들의 가운데 값의 절반. 유난히 잔잔했던 지역의 작은 움직임이 지나치게 크게 잡히지 않게 한다.
        spreads = [cell["stats"][1] for cell in measured.values() if cell and cell["stats"]]
        floor = 0.5 * float(np.median(spreads)) if spreads else 0.0
        for region, cell in measured.items():
            if not cell:
                continue
            _score(cell, floor)
            # 순위는 그 지역의 기준 월에 값이 있는 시도끼리 매긴다 (지역마다 공표가 늦는 달이 있다). 그런 시도가 적으면 매기지 않는다.
            same = [other["value"] for other in measured.values() if other and other["period"] == cell["period"]]
            cell["rank"], cell["of"] = (_rank(cell["value"], same), len(same)) if len(same) >= MIN_RANKED else (None, None)
            cells[region][spec.key] = cell
    nation = {}
    for spec in NATION_SPECS:
        metric = _find(panel, spec.var, "nation", spec.match)
        cell = _measure(panel, spec, next(iter(metric["series"])), "nation") if metric else None
        if cell:
            _score(cell)
            cell["rank"] = cell["of"] = None
            cell["region"] = "전국"
            nation[spec.key] = cell
    used = {id(cell["metric"]): cell["metric"] for row in list(cells.values()) + [nation] for cell in row.values()}
    fetched = [metric.get("fetched_at") for metric in used.values() if metric.get("fetched_at")]
    periods = [cell["period"] for row in cells.values() for key, cell in row.items() if key == "rent_yoy"]
    stamp = "|".join(f"{region}:{key}:{cell['period']}:{cell['value']:.4f}" for region, row in cells.items() for key, cell in row.items())
    return {"cells": cells, "nation": nation, "period": max(periods) if periods else None, "baseline": flag_history(panel),
            "sources": [{"var": metric["var"], "label": metric.get("label", ""), "source": metric.get("source", ""), "source_name": metric.get("source_name", ""),
                         "url": metric.get("source_url", ""), "period": metric["periods"][-1] if metric.get("periods") else None}
                        for metric in sorted(used.values(), key=lambda item: (item["var"], item.get("label", "")))],
            "data_fetched_at": max(fetched) if fetched else None,
            "digest": hashlib.sha1(stamp.encode()).hexdigest()[:12]}


def load_scan() -> dict:
    # 처음 계산은 지표 묶음을 받느라 몇 초가 걸린다. 그 사이에 온 요청들이 저마다 다시 받지 않고 첫 계산을 기다리게 한다.
    with _lock:
        return cache.get_or_set("ai:scan:result", RESULT_TTL, scan)


# ── 지역 비교 표 ──────────────────────────────────────────────────────────

def _kind(spec: Spec) -> str:
    if spec.signal == "change":
        return "pct" if spec.change == "pct" else "diff"
    return "share" if spec.unit == "%" else "count" if spec.unit else "level"


def _column(spec: Spec, result: dict) -> dict:
    periods = [row[spec.key]["period"] for row in result["cells"].values() if spec.key in row]
    return {"key": spec.key, "label": spec.label, "short": spec.short, "unit": "%" if spec.signal == "change" and spec.change == "pct" else spec.unit,
            "digits": spec.change_digits if spec.signal == "change" else spec.digits, "var": spec.var, "kind": _kind(spec),
            "period": max(periods) if periods else None, "note": spec.note or None}


def regions_table(result: dict | None = None) -> dict:
    result = load_scan() if result is None else result
    rows = []
    for region in SIDO:
        row = result["cells"][region]
        rows.append({"region": region,
                     "values": {spec.key: round(row[spec.key]["value"], 4) if spec.key in row else None for spec in SPECS},
                     "display": {spec.key: row[spec.key]["display"] if spec.key in row else "–" for spec in SPECS},
                     "ranks": {spec.key: row[spec.key]["rank"] if spec.key in row else None for spec in SPECS},
                     "periods": {spec.key: row[spec.key]["period"] if spec.key in row else None for spec in SPECS}})
    return {"period": result["period"], "columns": [_column(spec, result) for spec in SPECS], "rows": rows, "views": list(VIEWS),
            "sources": result["sources"], "data_fetched_at": result["data_fetched_at"],
            "notes": ["순위는 값이 큰 순서입니다. 값이 크다고 좋다는 뜻은 아닙니다.",
                      "지표마다 최신 공표 월이 다릅니다. 지역의 공표가 늦은 지표는 그 지역의 최신 월 값을 쓰고, 같은 달 값이 있는 시도끼리 순위를 매깁니다.",
                      "실거래 건수는 신고기한(계약 후 30일) 때문에 아직 바뀌는 최근 3개월을 빼고 계산합니다."]}


# ── 시장 특이점 ───────────────────────────────────────────────────────────

def _sentence(cell: dict) -> str:
    spec, region = cell["spec"], cell["region"]
    head = f"{region} {_topic(spec.phrase)}" if region != "전국" else _topic(spec.phrase)
    text = f"{head} {_ym(cell['period'])} 기준 {cell['display']}"
    text = f"{head} {_ym(cell['period'])} 기준 {_ro(cell['display'])}, {cell['record']}입니다." if cell["record"] else text + "입니다."
    if cell.get("rank"):
        text += f" {cell['of']}개 시도 가운데 {cell['rank']}위입니다."
    return text


def _signal(cell: dict) -> dict:
    spec = cell["spec"]
    return {"id": f"{cell['region']}:{spec.key}", "region": cell["region"], "key": spec.key, "label": spec.label, "driver": spec.driver, "var": spec.var,
            "period": cell["period"], "value": round(cell["value"], 4), "display": cell["display"], "z": round(cell["z"], 2),
            "direction": 1 if cell["z"] > 0 else -1, "level": "strong" if abs(cell["z"]) >= STRONG else "notable", "record": cell["record"],
            "percentile": cell["percentile"], "rank": cell.get("rank"), "of": cell.get("of"), "sentence": _sentence(cell), "history": cell["history"]}


def signals(result: dict | None = None) -> dict:
    result = load_scan() if result is None else result
    flagged = [cell for row in result["cells"].values() for cell in row.values() if is_signal(cell)]
    flagged.sort(key=lambda cell: -abs(cell["z"]))
    national = [cell for cell in result["nation"].values() if is_signal(cell)]
    by_region = {region: sum(1 for cell in flagged if cell["region"] == region) for region in SIDO}
    by_driver = {driver: sum(1 for cell in flagged if cell["spec"].driver == driver) for driver in DRIVER_NAMES}
    matrix = {region: {spec.key: ({"z": None if (cell := row.get(spec.key))["z"] is None else round(cell["z"], 2), "value": round(cell["value"], 4),
                                   "display": cell["display"], "period": cell["period"]}
                                  if spec.key in row else {"z": None, "value": None, "display": "–", "period": None})
                       for spec in SPECS}
              for region, row in result["cells"].items()}
    return {
        "period": result["period"], "threshold": THRESHOLD,
        "indicators": [{"key": spec.key, "label": spec.label, "short": spec.short, "driver": spec.driver, "driver_name": DRIVER_NAMES[spec.driver], "var": spec.var,
                        "unit": spec.unit, "digits": spec.digits, "kind": _kind(spec), "note": spec.note} for spec in SPECS],
        "regions": list(SIDO), "matrix": matrix,
        "signals": [_signal(cell) for cell in flagged[:MAX_SIGNALS]],
        "national": [_signal(cell) for cell in sorted(national, key=lambda cell: -abs(cell["z"]))],
        "counts": {"total": len(flagged), "strong": sum(1 for cell in flagged if abs(cell["z"]) >= STRONG), "by_region": by_region, "by_driver": by_driver},
        "baseline": result.get("baseline"),
        "method": [
            "지역과 지표마다 2016년 이후의 값들을 모아 가운데 값(중앙값)과 흩어진 정도(중앙값 절대편차)를 구하고, 지금 값이 가운데에서 흩어진 정도의 몇 배만큼 떨어져 있는지를 잽니다.",
            f"그 배수가 {THRESHOLD:g} 이상이고 지금 값이 지난 값의 위 또는 아래 {TAIL}% 안에 들면 ‘평소 범위 밖’으로, 배수가 {STRONG:g} 이상이면 ‘크게 벗어남’으로 표시합니다. "
            "지난 값이 3년치보다 적으면 재지 않습니다.",
            "가격지수·거래량·인허가·준공·세대수는 1년 전 대비 변화율로, 전세가율·전환율·수급·미분양·순이동·심리는 현재 수준으로 봅니다.",
            "평소와 다르다는 뜻이며, 좋다·나쁘다 또는 오른다·내린다는 판단이 아닙니다. 원인도 말하지 않습니다.",
            "지표와 지역이 많아 그중 몇 칸은 늘 평소 범위 밖에 있습니다. 그래서 같은 규칙을 지난 24개월에 적용했을 때 달마다 몇 건이 표시됐는지를 함께 적습니다.",
        ],
        "sources": result["sources"], "data_fetched_at": result["data_fetched_at"], "digest": result["digest"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def signal_facts(result: dict | None = None, limit: int = 8) -> list[dict]:
    """AI 요약에 보낼 사실 목록: 가장 크게 벗어난 것부터, 한 지역이 독차지하지 않게 지역당 2개까지."""
    result = load_scan() if result is None else result
    flagged = sorted((cell for row in result["cells"].values() for cell in row.values() if is_signal(cell)), key=lambda cell: -abs(cell["z"]))
    picked, per_region = [], {}
    for cell in flagged:
        if per_region.get(cell["region"], 0) >= 2:
            continue
        per_region[cell["region"]] = per_region.get(cell["region"], 0) + 1
        picked.append(cell)
        if len(picked) >= limit:
            break
    facts = []
    for number, cell in enumerate(picked, 1):
        spec = cell["spec"]
        signed = []
        if spec.signal == "change":
            shown = show_change(spec, cell["value"]).rstrip("%p").rstrip("%")
            signed = [[shown.lstrip("+-"), 1 if shown.startswith("+") else -1 if shown.startswith("-") else 0]]
        facts.append({"id": f"S{number}", "text": _sentence(cell), "signed": signed, "compare": None})
    return facts
