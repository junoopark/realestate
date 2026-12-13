"""챗봇의 지표 질문 — 매일 수집하는 지표를 이름으로 찾아, 그 값과 변화를 코드가 계산해 근거 하나로 만든다.

2026-12-12: 챗봇은 '시도 이름 + 월세·전세·매매 낱말'이 있을 때만 지표 8개의 최근 3개월 값을 붙여서, 기준금리·주담대 금리·순이동·
거래량·'전국'·1년 변화를 물으면 '자료에서 찾지 못함'이었다(docs/ai-log.md 12절).
이제 질문 속 낱말을 지표 이름 사전(TERMS)과 맞춰 변수를 고르고(질문 라우팅, 금W5 교재13 10.2), 지역(17개 시도·전국)과
기간('6개월', '1년', '작년')과 시점('2026년 3월', '작년 4분기', '2025년' — 2026-12-13 추가)을 읽는다. 값은 지표 API 묶음(/indicators/bundle)에서 받아 코드가 계산하고, 모델은 이 숫자를 옮기기만 한다.
ask.check_answer 가 답 속 숫자를 이 근거와 대조한다.
"""

import logging
import os
import re
from datetime import datetime, timezone

import requests

from app.services import cache
from app.services.indicator_registry import get_spec
from app.services.regions import SIDO

logger = logging.getLogger(__name__)

NATION = "전국"
MAX_SPECS = 3
TTL = 30 * 60
ADDITIVE = {"호", "명", "세대", "건", "천명"}   # 17개 시도를 더하면 전국이 되는 단위 (지수·비율·금리는 더하지 않는다)
RATE_UNITS = {"%", "연%"}
NO_SUM = {"V012"}   # 순이동은 시도끼리 주고받는 값이라 17개 시도를 더하면 0에 가깝다 → 합계 대신 순위를 보인다

# (질문 속 낱말, 지표[, 앞에서 고른 지표가 없을 때만]). 위에서부터 맞춰 보며, 구체적인 것을 먼저 둔다.
# 세 번째 칸이 True 인 넓은 낱말('거래량', '인구', '소득')은 더 구체적인 지표를 이미 골랐으면 건너뛴다.
TERMS = [
    (r"기준\s*금리", ["V043"]),
    (r"CD\s*금리|CD\s*\(?91", ["V044"]),
    (r"국고채", ["V045"]),
    (r"비은행.{0,6}(주담대|주택\s*담보)", ["V059"]),
    (r"주담대|주택\s*담보\s*대출|주택담보", ["V056"]),
    (r"전세\s*(자금\s*)?대출\s*금리|전세자금", ["V057"]),
    (r"정책\s*(대출|모기지|금융)|디딤돌|보금자리론|버팀목", ["V071"]),
    (r"주택\s*관련\s*대출|주택\s*대출\s*잔액", ["V050"]),
    (r"가계\s*대출", ["V069.1", "V069.2"]),
    (r"가계\s*신용", ["V047"]),
    (r"대출\s*태도|대출\s*행태", ["V060"]),
    (r"통화량|\bM2\b", ["V046"]),
    (r"소비자\s*물가|물가\s*지수|물가", ["V048"]),
    (r"코스피|KOSPI|주가", ["V064"]),
    (r"경기\s*선행", ["V067"]),
    (r"임금", ["V066"]),
    (r"주택\s*가격\s*전망\s*CSI|가격\s*전망\s*지수", ["V061", "V062", "V063"]),
    (r"소비\s*심리|심리\s*지수", ["V037"]),
    (r"순\s*이동|인구\s*이동|전입|전출", ["V012"]),
    (r"세대\s*수|세대수", ["V010"]),
    (r"2030|청년\s*인구|20\s*[~–-]\s*39\s*세", ["V011.3", "V011.4"]),
    (r"인구", ["V009"], True),
    (r"고용률", ["V013.1"]),
    (r"취업자", ["V013.2"]),
    (r"GRDP|지역\s*내?\s*총생산", ["V015.1"]),
    (r"가처분\s*소득|1인당\s*소득", ["V017.1"]),
    (r"가계\s*소득|월평균\s*소득|소득", ["V074"], True),
    (r"인허가", ["V021"]),
    (r"착공", ["V022"]),
    (r"준공|입주\s*물량", ["V023"]),
    (r"미분양", ["V038"]),
    (r"주택\s*보급률|보급률", ["V072"]),
    (r"공공\s*임대.{0,4}공급", ["V076.4"]),
    (r"임대\s*주택.{0,4}공급", ["V076.3"]),
    (r"월세\s*(거래|실거래|신고)", ["V006.2"]),
    (r"전세\s*(거래|실거래|신고)", ["V006.3"]),
    (r"전월세\s*(거래|실거래|신고)|임대차\s*(거래|신고)", ["V006.1"]),
    (r"매매\s*(거래|실거래|신고)", ["V007"]),
    (r"거래\s*(량|건수)|실거래\s*(건수|신고)", ["V007", "V006.1"], True),
    (r"전세가율", ["V003"]),
    (r"전환율", ["V004"]),
    (r"월세\s*수급", ["V005"]),
    (r"전세\s*수급", ["V032"]),
    (r"매매\s*수급", ["V031"]),
]
# 가격지수는 다른 지표가 없을 때만, 거래 유형 낱말로 고른다.
PRICE = re.compile(r"가격|지수|시세|집값|임대료|올랐|내렸|올라|떨어|상승|하락|변화|추이|얼마")
PRICE_TERMS = [(r"월세|임대료", "V001"), (r"전세", "V026"), (r"매매|집값|아파트\s*값|아파트\s*가격", "V002")]
NATION_PRICE = {"V001": "V001.N", "V026": "V026.N", "V002": "V002.N"}
# 지역을 줄 세워 달라는 질문: '시도별 인구 순위', '미분양 많은 곳', '어디가 가장 높아'
RANK = re.compile(r"순위|순서|랭킹|줄\s*세|지역별|시도별|광역|많은\s*(곳|지역|순|데)|적은\s*(곳|지역|순|데)|높은\s*(곳|지역|순|데)|"
                  r"낮은\s*(곳|지역|순|데)|가장|제일|어디|어느\s*(지역|곳|시도)|상위|하위")
PERIOD = re.compile(r"(?<!\d)(\d{1,2})\s*개월|(?<!\d)(\d)\s*년(?!\s*\d{1,2}\s*월)|작년|전년")


# 시점: '2026년 3월', '26년 3월', '2026.3', '2026-03', '작년 3월', '올해 3월', '3월', '2025년 4분기', '2025년 상반기', '2025년'
_YEAR = r"(?:(?P<y4>20\d{2})\s*년?|(?P<y2>\d{2})\s*년|(?P<rel>작년|지난\s*해|지난해|전년|올해|금년|올\s*해))"
WHEN = re.compile(   # '2026.3' 꼴을 먼저 본다(아니면 '2026' 연도로 읽힌다)
    r"(?<![\d·.])(?:(?P<ym>20\d{2})[.\-/](?P<mm>\d{1,2})(?!\d)"
    rf"|{_YEAR}\s*(?:(?P<m>\d{{1,2}})\s*월|(?P<q>[1-4])\s*분기|(?P<h>상|하)\s*반기)?"
    r"|(?P<bm>\d{1,2})\s*월(?!\s*\d{1,2}\s*일))")


def _ord(year: int, month: int) -> int:
    return year * 12 + month - 1


def span_of(period: str) -> tuple[int, int] | None:
    """기간 문자열이 덮는 달의 범위(서수). '2026-03' → 3월 하나, '2026Q1' → 1~3월, '2026H2' → 7~12월, '2026' → 1~12월."""
    if re.fullmatch(r"\d{4}-\d{2}", period):
        o = _ord(int(period[:4]), int(period[5:]))
        return o, o
    if re.fullmatch(r"\d{4}Q[1-4]", period):
        start = _ord(int(period[:4]), (int(period[5]) - 1) * 3 + 1)
        return start, start + 2
    if re.fullmatch(r"\d{4}H[12]", period):
        start = _ord(int(period[:4]), 1 if period[5] == "1" else 7)
        return start, start + 5
    if re.fullmatch(r"\d{4}", period):
        return _ord(int(period), 1), _ord(int(period), 12)
    return None


def asked_periods(question: str, today: datetime | None = None) -> list[str]:
    """질문이 가리키는 시점들(최대 2개). 연도 없는 'N월'은 '?-MM' 으로 두고, 자료의 마지막 시점에 맞춰 나중에 정한다."""
    year_now = (today or datetime.now(timezone.utc)).year
    found: list[str] = []
    for match in WHEN.finditer(question):
        g = match.groupdict()
        if g["ym"]:
            month = int(g["mm"])
            period = f"{g['ym']}-{month:02d}" if 1 <= month <= 12 else None
        elif g["bm"]:
            month = int(g["bm"])
            period = f"?-{month:02d}" if 1 <= month <= 12 else None
        else:
            if g["y4"]:
                year = int(g["y4"])
            elif g["y2"]:
                year = 2000 + int(g["y2"])
            elif g["rel"]:
                year = year_now - 1 if re.match(r"작년|지난|전년", g["rel"]) else year_now
            else:
                continue
            if not 2000 <= year <= year_now + 1:
                continue
            if g["m"]:
                month = int(g["m"])
                period = f"{year}-{month:02d}" if 1 <= month <= 12 else None
            elif g["q"]:
                period = f"{year}Q{g['q']}"
            elif g["h"]:
                period = f"{year}H{1 if g['h'] == '상' else 2}"
            elif g["y4"] or g["y2"]:
                period = str(year)        # 연도만: '2025년 미분양'
            else:
                continue                  # '작년'·'올해' 만 있으면 기간(months_of)으로 본다
        if period and period not in found:
            found.append(period)
    return found[:2]


def _resolve(asked: str, periods: list[str], values: list) -> tuple[int | None, str]:
    """요청한 시점에 해당하는 자료 위치. 자료가 더 굵으면(분기 자료에 3월) 그 달을 담은 기간, 더 잘면(월 자료에 2025년) 그 안의 마지막 값.
    못 찾으면 (None, 까닭)."""
    spans = [span_of(period) for period in periods]
    have = [i for i in range(len(periods)) if values[i] is not None and spans[i]]
    if not have:
        return None, "값이 없습니다"
    if asked.startswith("?-"):            # 연도 없는 달: 마지막 자료 시점 이전의 가장 가까운 그 달
        month = int(asked[2:])
        last_end = spans[have[-1]][1]
        year = last_end // 12 if last_end % 12 + 1 >= month else last_end // 12 - 1
        asked = f"{year}-{month:02d}"
    want = span_of(asked)
    if not want:
        return None, "시점을 읽지 못했습니다"
    hits = [i for i in have if spans[i][0] <= want[1] and spans[i][1] >= want[0]]
    if hits:
        return hits[-1], ""
    if want[1] < spans[have[0]][0]:
        return None, f"{period_text(asked)} 값은 수집 범위({period_text(periods[have[0]])}부터) 밖입니다"
    if want[0] > spans[have[-1]][1]:
        return None, f"{period_text(asked)} 값은 아직 발표되지 않았습니다(최신 {period_text(periods[have[-1]])})"
    return None, f"{period_text(asked)} 값은 수집 자료에 없습니다"


def start_year(periods: list[str], today: datetime | None = None) -> int:
    """지표 묶음을 받을 첫 해. 기본은 6년 전, 그보다 옛 시점을 물으면 그 전해부터(자료는 2016년부터)."""
    default = (today or datetime.now(timezone.utc)).year - 6
    years = [int(period[:4]) for period in periods if period[:4].isdigit()]
    return max(2016, min([default] + [year - 1 for year in years]))


def specs_for(question: str) -> list[str]:
    """질문이 묻는 지표의 수집 ID (최대 3개)."""
    chosen: list[str] = []
    for pattern, ids, *only_alone in TERMS:
        if only_alone and chosen:
            continue
        if re.search(pattern, question, re.IGNORECASE):
            chosen += [spec_id for spec_id in ids if spec_id not in chosen]
        if len(chosen) >= MAX_SPECS:
            break
    if not chosen and PRICE.search(question):
        chosen = [spec_id for pattern, spec_id in PRICE_TERMS if re.search(pattern, question)]
    return chosen[:MAX_SPECS]


def months_of(question: str) -> int | None:
    """'6개월' → 6, '2년' → 24, '작년'·'1년' → 12. 없으면 None."""
    match = PERIOD.search(question)
    if not match:
        return None
    if match.group(1):
        return max(1, min(int(match.group(1)), 60))
    if match.group(2):
        return max(1, min(int(match.group(2)), 5)) * 12
    return 12


def _base() -> str:
    return os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or "https://www.khmi.kr/api"


def _fetch(spec_ids: list[str], first_year: int | None = None) -> list[dict]:
    start = f"{first_year or datetime.now(timezone.utc).year - 6}-01"   # 연간 지표도 몇 해 견줄 수 있게
    response = requests.get(_base() + "/indicators/bundle", params={"vars": ",".join(spec_ids), "start": start}, timeout=(5, 30),
                            headers={"User-Agent": "KHMI-AI/0.1 (chatbot indicator)"})
    response.raise_for_status()
    return response.json()["metrics"]


def _pick(metrics: list[dict], spec) -> dict | None:
    """묶음에서 이 수집 ID의 계열 하나. 화면 패널 계열은 변수 ID(V069)만 같으므로 지역 단위와 열 이름(match)으로 가른다."""
    scopes = list(dict.fromkeys([spec.scope] + [output.scope for output in spec.outputs]))
    for scope in scopes:
        found = [m for m in metrics if m.get("var") == spec.var_id and m.get("scope") == scope]
        match = next((output.match for output in spec.outputs if output.scope == scope and output.match), None)
        if match:
            key = match.strip("_")
            found = [m for m in found if match in (m.get("column") or "") or key in (m.get("label") or "")]
        elif len(found) > 1:
            found = [m for m in found if m.get("label") == spec.label] or found
        if found:
            return found[0]
    return None


def _readable(metric: dict, spec) -> dict:
    """이름은 수집 목록(indicator_registry)의 것으로, 십억원은 조원으로 바꿔 읽기 쉽게 한다."""
    out = {**metric, "label": spec.label}
    if metric.get("unit") == "십억원":
        out["unit"] = "조원"
        out["series"] = {name: [None if v is None else v / 1000 for v in values] for name, values in (metric.get("series") or {}).items()}
    return out


def load(spec_ids: list[str], first_year: int | None = None) -> dict[str, dict]:
    """수집 ID → 지표 묶음 한 항목 (30분 캐시)."""
    def fetch():
        metrics = _fetch(spec_ids, first_year) if first_year else _fetch(spec_ids)
        out = {}
        for spec_id in spec_ids:
            spec = get_spec(spec_id)
            metric = _pick(metrics, spec) if spec else None
            if metric:
                out[spec_id] = _readable(metric, spec)
        return out
    return cache.get_or_set("ai:ask:indicators:" + ",".join(sorted(spec_ids)) + (f":{first_year}" if first_year else ""), TTL, fetch)


def period_text(period: str) -> str:
    """'2026-10' → '2026년 10월', '2026Q3' → '2026년 3분기', '2026H2' → '2026년 하반기', '2024' → '2024년'."""
    if re.fullmatch(r"\d{4}-\d{2}", period):
        return f"{period[:4]}년 {int(period[5:])}월"
    if re.fullmatch(r"\d{4}Q\d", period):
        return f"{period[:4]}년 {period[5]}분기"
    if re.fullmatch(r"\d{4}H\d", period):
        return f"{period[:4]}년 {'상' if period[5] == '1' else '하'}반기"
    return f"{period[:4]}년" if re.fullmatch(r"\d{4}", period) else period


def _digits(unit: str, values: list[float]) -> int:
    if unit in RATE_UNITS:
        return 2
    if unit == "조원":
        return 1
    return 0 if unit in ADDITIVE or all(abs(v) >= 1000 for v in values) else 1


def _fmt(value: float, digits: int) -> str:
    return f"{value:,.{digits}f}"


def _unit(unit: str) -> str:
    """값 뒤에 붙일 단위. '2020=100' 같은 기준 표기는 값 뒤에 붙이지 않고 이름 옆에 적는다."""
    return "%" if unit in RATE_UNITS else "" if "=" in unit else unit


def _series(metric: dict, region: str, spec_id: str = "") -> tuple[list[float | None], str]:
    """그 지역의 값 배열과 실제로 쓴 지역 이름. 전국 계열이 없으면 더해도 되는 단위만 17개 시도를 더한다."""
    series = metric.get("series") or {}
    if region in series:
        return series[region], region
    if region == NATION and spec_id not in NO_SUM and _unit(metric.get("unit", "")) in ADDITIVE and all(name in series for name in SIDO):
        length = len(metric["periods"])
        summed = [sum(series[name][i] for name in SIDO) if all(series[name][i] is not None for name in SIDO) else None for i in range(length)]
        return summed, "17개 시도 합계"
    return [], region


def _latest(values) -> int | None:
    return next((i for i in range(len(values) - 1, -1, -1) if values[i] is not None), None)


def _steps(freq: str, months: int) -> int:
    return {"M": months, "Q": max(1, months // 3), "H": max(1, months // 6), "A": max(1, months // 12)}.get(freq, months)


def _ranking(metric: dict, label: str, unit: str, asked: str | None = None) -> list[str]:
    """전국 계열도 없고 더할 수도 없는 시도 지표(전세가율 등): 가장 높은·낮은 시도를 보여 준다. asked 가 있으면 그 시점."""
    series, periods = metric.get("series") or {}, metric["periods"]
    index = max((i for name in SIDO for i in [_latest(series.get(name) or [])] if i is not None), default=None)
    if asked and index is not None:
        filled = [1 if any((series.get(name) or [None] * len(periods))[i] is not None for name in SIDO) else None for i in range(len(periods))]
        index, why = _resolve(asked, periods, filled)
        if index is None:
            return [f"{label}: {why}."]
    if index is None:
        return []
    ranked = sorted(((name, series[name][index]) for name in SIDO if name in series and series[name][index] is not None), key=lambda pair: -pair[1])
    if not ranked:
        return []
    digits, u = _digits(unit, [value for _, value in ranked]), _unit(unit)
    show = lambda pairs: ", ".join(f"{name} {_fmt(value, digits)}{u}" for name, value in pairs)
    return [f"{label}: {period_text(periods[index])} 기준 17개 시도 가운데 (전국 값은 수집하지 않음)",
            f"  가장 높은 곳: {show(ranked[:3])}", f"  가장 낮은 곳: {show(ranked[-3:][::-1])}"]


def _change(before: float, after: float, digits: int, u: str) -> str:
    """'차이 +0.25%p' 또는 '차이 -1,104건, 변화율 -12.7%'. 변화율은 양수 값끼리만 뜻이 있다(순이동처럼 음수가 섞이면 차이만)."""
    diff = after - before
    sign = "+" if round(diff, digits) > 0 else ""
    pct = diff / before * 100 if before else 0
    shown = f"{pct:.1f}" if abs(pct) >= 0.05 or pct == 0 else f"{pct:.2f}"   # -0.04% 를 '-0.0%' 로 쓰지 않게
    rate = f", 변화율 {'+' if diff > 0 else ''}{shown}%" if u != "%" and before > 0 and after >= 0 else ""
    return f"차이 {sign}{_fmt(diff, digits)}{'%p' if u == '%' else u}{rate}"


def _rank_line(metric: dict, used: str, index: int, digits: int, u: str) -> str | None:
    ranked = sorted(((name, (metric["series"].get(name) or [None] * (index + 1))[index]) for name in SIDO), key=lambda pair: -(pair[1] or float("-inf")))
    ranked = [pair for pair in ranked if pair[1] is not None]
    if used not in dict(ranked):
        return None
    position = [name for name, _ in ranked].index(used) + 1
    return f"  같은 시점 17개 시도 가운데 {position}위 (가장 높은 곳 {ranked[0][0]} {_fmt(ranked[0][1], digits)}{u})"


def _at_periods(spec, metric: dict, values: list, used: str, asked: list[str], head: str, digits: int, u: str, ranks: bool) -> list[str]:
    """'2026년 3월 서울 미분양'처럼 시점을 물었을 때: 그 시점 값, 1년 전 대비, 최신값과의 차이. 두 시점이면 둘 사이의 변화."""
    periods = metric["periods"]
    latest = _latest(values)
    found: list[int] = []
    lines: list[str] = []
    for period in asked:
        index, why = _resolve(period, periods, values)
        if index is None:
            lines.append(f"{head}: {why}.")
        elif index not in found:
            found.append(index)
    found.sort()
    for index in found:
        lines.append(f"{head}: {period_text(periods[index])} 기준 {_fmt(values[index], digits)}{u}")
        a_year = _steps(metric.get("freq") or spec.freq, 12)
        if index - a_year >= 0 and values[index - a_year] is not None:
            lines.append(f"  {period_text(periods[index - a_year])}(그 1년 전) {_fmt(values[index - a_year], digits)}{u} → "
                         f"{_change(values[index - a_year], values[index], digits, u)}")
        if ranks:
            rank = _rank_line(metric, used, index, digits, u)
            if rank:
                lines.append(rank)
    if len(found) == 2:
        first, second = found
        lines.append(f"  {period_text(periods[first])} → {period_text(periods[second])}: {_change(values[first], values[second], digits, u)}")
    elif len(found) == 1 and latest is not None and found[0] != latest:
        lines.append(f"  최신 {period_text(periods[latest])} {_fmt(values[latest], digits)}{u} → "
                     f"{period_text(periods[found[0]])}보다 {_change(values[found[0]], values[latest], digits, u)}")
    elif not found and latest is not None:
        lines.append(f"  최신값은 {period_text(periods[latest])} 기준 {_fmt(values[latest], digits)}{u}입니다.")
    return lines


def _full_ranking(metric: dict, label: str, unit: str, asked: str | None, by_change: bool) -> list[str]:
    """17개 시도를 줄 세운다. 지수는 수준이 아니라 1년 전 대비 변화율로 세운다(기준시점이 같아 수준 비교는 뜻이 없다)."""
    series, periods = metric.get("series") or {}, metric["periods"]
    filled = [1 if any((series.get(name) or [None] * len(periods))[i] is not None for name in SIDO) else None for i in range(len(periods))]
    if asked:
        index, why = _resolve(asked, periods, filled)
        if index is None:
            return [f"{label}: {why}."]
    else:
        index = _latest(filled)
    if index is None:
        return []
    if by_change:
        back = index - _steps(metric.get("freq") or "M", 12)
        if back < 0:
            return []
        pairs = [(name, (series[name][index] / series[name][back] - 1) * 100) for name in SIDO
                 if name in series and series[name][index] is not None and series[name][back] not in (None, 0)]
        title = f"{label}의 1년 전({period_text(periods[back])}) 대비 변화율"
        show = lambda value: f"{'+' if value > 0 else ''}{value:.1f}%"
    else:
        pairs = [(name, series[name][index]) for name in SIDO if name in series and series[name][index] is not None]
        digits, u = _digits(unit, [value for _, value in pairs]), _unit(unit)
        title = label
        show = lambda value: f"{_fmt(value, digits)}{u}"
    ranked = sorted(pairs, key=lambda pair: -pair[1])
    if not ranked:
        return []
    order = ", ".join(f"{rank}위 {name} {show(value)}" for rank, (name, value) in enumerate(ranked, 1))
    return [f"{title}: {period_text(periods[index])} 기준 {len(ranked)}개 시도 순위(높은 순)", f"  {order}"]


def facts_for(spec_id: str, metric: dict, region: str, months: int | None, asked: list[str] | None = None,
              rank_all: bool = False) -> list[str]:
    """지표 하나의 사실 문장들. 숫자는 모두 여기서 계산한다. asked: 질문이 가리킨 시점들(asked_periods)."""
    spec = get_spec(spec_id)
    values, used = _series(metric, region, spec_id)
    index = _latest(values)
    label, unit, freq = metric.get("label") or spec.label, metric.get("unit") or spec.unit, metric.get("freq") or spec.freq
    is_index = not unit or "=" in unit   # 지수는 기준시점이 같아 수준 비교(순위)가 뜻이 없다
    # '시도별 인구 순위'처럼 지역을 줄 세워 달라면: 17개 시도 전체 순위(더할 수 있으면 합계도 함께)
    full = _full_ranking(metric, label, unit, asked[0] if asked else None, is_index) if rank_all and spec.scope == "sido" and region == NATION else []
    if index is None:
        if full:
            return full
        if spec.scope == "sido" and region == NATION:
            return _ranking(metric, label, unit, asked[0] if asked else None)
        return []
    now, periods = values[index], metric["periods"]
    shown = [v for v in values if v is not None]
    digits, u = _digits(unit, shown), _unit(unit)
    where = "" if spec.scope == "nation" else f"{used} "
    basis = f"({unit}) " if "=" in unit else ""
    ranks = spec.scope == "sido" and used not in (NATION, "17개 시도 합계") and not is_index
    if asked:
        head = f"{where}{label} {basis}".rstrip()
        return full + _at_periods(spec, metric, values, used, asked, head, digits, u, ranks)
    lines = [f"{where}{label} {basis}: {period_text(periods[index])} 기준 {_fmt(now, digits)}{u}".replace(" :", ":")]
    wanted = [months] if months else []
    defaults = {"M": [3, 12], "Q": [3, 12], "H": [12], "A": [12]}.get(freq, [12])
    for back in dict.fromkeys(wanted + defaults):
        step = _steps(freq, back)
        before_index = index - step
        if before_index < 0 or values[before_index] is None:
            continue
        before = values[before_index]
        ago = f"{back // 12}년 전" if back % 12 == 0 else f"{back}개월 전"
        lines.append(f"  {period_text(periods[before_index])}({ago}) {_fmt(before, digits)}{u} → {_change(before, now, digits, u)}")
    if ranks:
        rank = _rank_line(metric, used, index, digits, u)
        if rank:
            lines.append(rank)
    return full + lines


def lookup(question: str, region: str | None) -> list[dict]:
    """질문에 맞는 지표 근거들. 지표 낱말이 없거나 자료를 못 받으면 빈 목록."""
    spec_ids = specs_for(question)
    if not spec_ids:
        return []
    asked = NATION if re.search(r"전국|우리나라|국내", question) else region
    rank_all = asked is None and bool(RANK.search(question))
    if asked in (None, NATION) and not rank_all:     # 시도 순위를 물으면 시도 가격지수를 그대로 쓴다
        spec_ids = [NATION_PRICE.get(spec_id, spec_id) for spec_id in spec_ids]
    asked_at = asked_periods(question)
    first_year = start_year(asked_at)
    try:
        metrics = load(spec_ids, first_year) if first_year != datetime.now(timezone.utc).year - 6 else load(spec_ids)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        logger.warning("지표 근거를 받지 못했습니다: %s", spec_ids)
        return []
    # 시점을 물었으면('작년 3월') 기간('작년' → 12개월)으로 읽지 않는다
    months, sources = (None if asked_at else months_of(question)), []
    for spec_id in spec_ids:
        metric, spec = metrics.get(spec_id), get_spec(spec_id)
        if not metric or not spec:
            continue
        target = NATION if spec.scope == "nation" else (asked or NATION)
        lines = facts_for(spec_id, metric, target, months, asked_at, rank_all=rank_all)
        if lines and spec.scope == "nation" and asked not in (None, NATION):
            lines.append(f"  이 지표는 전국 값만 수집합니다({asked} 값은 따로 없음).")
        if not lines and spec.scope == "sido" and asked is None:
            continue
        if not lines:
            lines = [f"{target}의 {spec.label} 값은 수집 자료에 없습니다."]
        sources.append({"kind": "indicator", "title": f"{spec.label} ({metric.get('source_name') or spec.source})", "agency": metric.get("source_name"),
                        "published_at": None, "source_url": metric.get("source_url") or None, "source_name": metric.get("source_name") or spec.source,
                        "text": "\n".join(lines), "score": None, "link": "/dashboard"})
    return sources
