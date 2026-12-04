"""지역 브리핑 — 숫자는 코드가 계산하고 문장만 LLM 이 쓴다. 문장은 검사를 통과해야 나간다.

흐름: 지표 API(/indicators/bundle) → region_facts(계산) → LLM 문장(결과 스키마) → check(숫자·부호·비교·금지 표현)
      → 틀리면 지적 사항을 붙여 1회만 다시 요청 → 그래도 틀리거나 호출이 실패하면 rule_sentences(규칙 문장)로 대신한다.
지표는 DB 가 아니라 공개 API 로 읽는다(INDICATOR_API_BASE). 로컬 개발에서 DB 없이 운영 자료를 쓰기 위해서다.
"""

import hashlib
import logging
import os
import re
import time
from datetime import datetime, timezone

import requests
from pydantic import BaseModel

from app.services import ai_store, cache, llm
from app.services.regions import SIDO

logger = logging.getLogger(__name__)

WINDOWS = (3, 6, 12)
# 가격지수: 변화율(%)로 본다. (key, 변수 ID, 표의 이름, 문장에 쓰는 이름)
INDEXES = (
    ("rent", "V001", "월세", "월세통합가격지수"),
    ("jeonse", "V026", "전세", "아파트 전세가격지수"),
    ("sale", "V002", "매매", "아파트 매매가격지수"),
)
# 수준 지표: 1년 전 값과 나란히 본다. (key, 변수 ID, 표의 이름, 문장에 쓰는 이름, 소수 자리, 단위, 차이 단위)
LEVELS = (
    ("rent_supply", "V005", "월세 수급", "아파트 월세수급동향 지수", 1, "", ""),
    ("jeonse_supply", "V032", "전세 수급", "아파트 전세수급동향 지수", 1, "", ""),
    ("jeonse_ratio", "V003", "전세가율", "아파트 전세가율", 1, "%", "%p"),
    ("conversion", "V004", "전월세전환율", "아파트 전월세전환율", 2, "%", "%p"),
)
UNSOLD = ("unsold", "V038", "미분양", "미분양 주택")
VARS = [spec[1] for spec in INDEXES + LEVELS] + [UNSOLD[1]]

BUNDLE_TTL = 15 * 60          # 지표 묶음: 운영 CDN 이 1시간 캐시하므로 15분이면 충분하다
BRIEF_TTL = 6 * 60 * 60       # 검증을 통과한 AI 문장: 같은 자료에는 다시 부르지 않는다
FALLBACK_TTL = 5 * 60         # 규칙 문장으로 대신한 결과: 5분 뒤 다시 시도한다(장애 중 매 요청마다 부르지 않게)
# 프롬프트나 검사 규칙을 바꾸면 올린다: DB 에 보관한 문장을 새로 쓰게 된다.
# v2 (2026-12-03): 기준 시점이 다른 사실을 한 시점으로 묶은 문장을 걸러 내는 검사와 그 규칙을 프롬프트에 더했다.
# v3 (2026-12-03): v2 의 문장은 숫자마다 "2026년 10월 기준"을 되풀이해 읽기 무거웠다. 같은 시점의 사실은 묶고 시점을 한 번만 적게 했다.
PROMPT_VERSION = "v3"
_briefs: dict[str, tuple[float, dict]] = {}


class UpstreamError(Exception):
    """지표 API 에서 자료를 받지 못함."""


class NoData(Exception):
    """그 지역의 기준 지표(월세통합가격지수)가 없음."""


# ── 자료 읽기 ─────────────────────────────────────────────────────────────

def _start_period(today: datetime | None = None) -> str:
    """30개월 전 'YYYY-MM'. 1년 전 비교 + 지역별 공표 지연(미분양 등)을 덮는다."""
    today = today or datetime.now(timezone.utc)
    months = today.year * 12 + today.month - 1 - 30
    return f"{months // 12}-{months % 12 + 1:02d}"


def fetch_metrics() -> dict[str, dict]:
    base = os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or "https://www.khmi.kr/api"
    try:
        response = requests.get(base + "/indicators/bundle", params={"vars": ",".join(VARS), "start": _start_period()},
                                timeout=(5, 30), headers={"User-Agent": "KHMI-AI/0.1 (region briefing)"})
        response.raise_for_status()
        metrics = response.json()["metrics"]
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError("지표 API 에서 자료를 받지 못했습니다.") from exc
    # 같은 변수가 지역 단위별(sido·gu·seoul)로 오므로 17개 시도 계열만 쓴다.
    return {metric["var"]: metric for metric in metrics if metric.get("scope") == "sido"}


def load_metrics() -> dict[str, dict]:
    return cache.get_or_set("ai:region:bundle", BUNDLE_TTL, fetch_metrics)


# ── 계산 ──────────────────────────────────────────────────────────────────

def _latest(values) -> int | None:
    for index in range(len(values) - 1, -1, -1):
        if values[index] is not None:
            return index
    return None


def _at(metric, region, index):
    values = metric["series"].get(region) or []
    return values[index] if 0 <= index < len(values) else None


def _signed(value: float, digits: int = 1) -> str:
    """'+2.1' · '-0.4' · '0.0'. 0 으로 반올림되면 부호를 붙이지 않는다."""
    rounded = round(value, digits)
    return f"{0:.{digits}f}" if rounded == 0 else f"{rounded:+.{digits}f}"


def _sign(text: str) -> int:
    return 1 if text.startswith("+") else -1 if text.startswith("-") else 0


def _ym(period: str) -> str:
    year, month = period.split("-")
    return f"{year}년 {int(month)}월"


def _rank(mine: float, values: list[float]) -> int:
    return 1 + sum(1 for value in values if value > mine)


def _topic(word: str) -> str:
    """받침이 있으면 '은', 없으면 '는' (예: 전세가율은 · 지수는)."""
    return word + ("은" if (ord(word[-1]) - 0xAC00) % 28 else "는")


def _change_stats(metric, region, back):
    """그 지역 최신 시점에서 back 개월 전 대비 변화율, 같은 시점 기준 시도 순위·평균."""
    index = _latest(metric["series"].get(region) or [])
    if index is None:
        return None
    changes = {}
    for name in SIDO:
        now, before = _at(metric, name, index), _at(metric, name, index - back)
        if now is not None and before:
            changes[name] = (now / before - 1) * 100
    result = {"period": metric["periods"][index], "now": _at(metric, region, index), "change": changes.get(region)}
    if region in changes:
        values = list(changes.values())
        result.update(rank=_rank(changes[region], values), of=len(values), average=sum(values) / len(values))
    return result


def _level_stats(metric, region):
    """그 지역 최신값, 1년 전 값, 같은 시점 기준 수준 순위(높은 순)."""
    index = _latest(metric["series"].get(region) or [])
    if index is None:
        return None
    levels = [value for value in (_at(metric, name, index) for name in SIDO) if value is not None]
    now = _at(metric, region, index)
    return {"period": metric["periods"][index], "now": now, "before": _at(metric, region, index - 12),
            "rank": _rank(now, levels), "of": len(levels)}


def trend_word(change: float) -> str:
    """프로토타입(region.html)의 규칙 그대로: 변화율로 정하는 한 낱말 평가."""
    return "큰 폭 상승" if change >= 2 else "상승" if change >= 0.5 else "보합" if change > -0.5 else "하락"


def region_facts(region: str, months: int, metrics: dict[str, dict] | None = None) -> dict:
    """표·머리 숫자·문장의 근거가 되는 사실 목록을 만든다. 화면과 LLM 이 같은 값을 쓴다."""
    if region not in SIDO:
        raise ValueError("17개 시도 이름이 아닙니다.")
    if months not in WINDOWS:
        raise ValueError("기간은 3·6·12개월 중 하나입니다.")
    metrics = load_metrics() if metrics is None else metrics
    rows, facts, used = [], [], []

    def fact(fact_id, text, signed=(), compare=None):
        facts.append({"id": fact_id, "text": text, "signed": [list(pair) for pair in signed], "compare": compare})

    rent_metric = metrics.get("V001")
    rent = _change_stats(rent_metric, region, months) if rent_metric else None
    if not rent or rent["change"] is None:
        raise NoData(f"{region}의 월세통합가격지수 자료가 없습니다.")
    change, average = _signed(rent["change"]), _signed(rent["average"])
    headline = {"word": trend_word(rent["change"]), "now": f"{rent['now']:.1f}", "change": change + "%", "direction": _sign(change),
                "monthly": _signed(rent["change"] / months, 2) + "%", "rank": rent["rank"], "of": rent["of"], "average": average + "%"}
    fact("F1", f"{region}의 월세통합가격지수는 {_ym(rent['period'])} 기준 {rent['now']:.1f}입니다.")
    fact("F2", f"월세통합가격지수의 최근 {months}개월 변화율은 {change}%이고, {rent['of']}개 시도 가운데 {rent['rank']}위입니다. "
               f"{rent['of']}개 시도 평균은 {average}%입니다.",
         signed=[(change.lstrip("+-"), _sign(change)), (average.lstrip("+-"), _sign(average))])

    for number, (key, var, name, label) in enumerate(INDEXES):
        metric = metrics.get(var)
        if not metric:
            continue
        year = _change_stats(metric, region, 12)
        if not year:
            continue
        used.append(metric)
        yoy = _signed(year["change"]) if year["change"] is not None else None
        rows.append({"key": key, "var": var, "name": name, "label": label, "period": year["period"], "now": f"{year['now']:.1f}",
                     "change": yoy + "%" if yoy else "—", "rank": year.get("rank"), "of": year.get("of")})
        if key == "rent":
            if yoy:
                fact("F3", f"월세통합가격지수의 1년 전 대비 변화율은 {yoy}%이고, {year['of']}개 시도 가운데 {year['rank']}위입니다.",
                     signed=[(yoy.lstrip("+-"), _sign(yoy))])
            continue
        window = _change_stats(metric, region, months)
        if window and window["change"] is not None:
            moved = _signed(window["change"])
            fact(f"F{3 + number}", f"{label}의 최근 {months}개월 변화율은 {moved}%입니다 ({_ym(window['period'])} 기준).",
                 signed=[(moved.lstrip("+-"), _sign(moved))])

    for number, (key, var, name, label, digits, unit, diff_unit) in enumerate(LEVELS):
        metric = metrics.get(var)
        stats = _level_stats(metric, region) if metric else None
        if not stats:
            continue
        used.append(metric)
        now = f"{stats['now']:.{digits}f}"
        before = f"{stats['before']:.{digits}f}" if stats["before"] is not None else None
        rows.append({"key": key, "var": var, "name": name, "label": label, "period": stats["period"], "now": now + unit,
                     "change": _signed(float(now) - float(before), digits) + diff_unit if before else "—",
                     "rank": stats["rank"], "of": stats["of"]})
        if before:
            fact(f"F{6 + number}", f"{_topic(label)} {_ym(stats['period'])} 기준 {now}{unit}이고, 1년 전 값은 {before}{unit}입니다.",
                 compare=[now, before, (float(now) > float(before)) - (float(now) < float(before))])

    key, var, name, label = UNSOLD
    metric = metrics.get(var)
    stats = _level_stats(metric, region) if metric else None
    if stats:
        used.append(metric)
        now, before = round(stats["now"]), round(stats["before"]) if stats["before"] is not None else None
        rows.append({"key": key, "var": var, "name": name, "label": label, "period": stats["period"], "now": f"{now:,}호",
                     "change": _signed((now / before - 1) * 100) + "%" if before else "—", "rank": stats["rank"], "of": stats["of"]})
        if before is not None:
            fact("F10", f"{_topic(label)} {_ym(stats['period'])} 기준 {now:,}호이고, 1년 전 값은 {before:,}호입니다.",
                 compare=[f"{now:,}", f"{before:,}", (now > before) - (now < before)])

    fetched = [metric.get("fetched_at") for metric in used if metric.get("fetched_at")]
    digest = hashlib.sha1(f"{region}|{months}|".encode() + "\n".join(item["text"] for item in facts).encode()).hexdigest()[:12]
    return {
        "region": region, "window_months": months, "period": rent["period"], "headline": headline, "rows": rows, "facts": facts,
        "sources": [{"var": metric["var"], "label": metric.get("label", ""), "source": metric.get("source", ""),
                     "source_name": metric.get("source_name", ""), "url": metric.get("source_url", ""),
                     "period": metric["periods"][-1] if metric.get("periods") else None} for metric in used],
        "data_fetched_at": max(fetched) if fetched else None, "digest": digest,
        "notes": ["월세·전세·매매의 변화는 1년 전 대비 변화율, 순위는 그 변화율이 높은 순입니다.",
                  "수급·전세가율·전월세전환율·미분양의 변화는 1년 전 값과의 차이, 순위는 현재 값이 높은 순입니다.",
                  "지표마다 최신 공표 월이 달라 기준 월을 함께 적었습니다."],
    }


# ── 문장 검사 ─────────────────────────────────────────────────────────────

class BriefSentence(BaseModel):
    text: str
    facts: list[str]


class BriefDraft(BaseModel):
    sentences: list[BriefSentence]


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 이 브리핑은 지나간 숫자의 서술이다. 원인·전망·권유는 쓰지 않는다(README 해설 원칙).
# '매수'는 지표 이름 '매매수급동향' 안에도 들어 있어, 앞이 '매'이거나 뒤가 '급'이면 권유로 보지 않는다
# (2026-12-03: 서울 보고서 요약이 이 이름 때문에 두 번 모두 탈락한 것을 보고 고쳤다).
BANNED = re.compile(r"전망|예상|예측|것으로 보|될 것|할 것|오를|내릴|사야|팔아야|(?<!매)매수(?!급)|매도|추천|권유|권장|투자|때문|덕분|영향으로|탓")
MOVE = re.compile(r"(상승|올랐|올라|오른|오르|증가|늘었|늘어|확대|플러스)|(하락|내렸|내려|내린|내리|감소|줄었|줄어|축소|마이너스|떨어)")
COMPARE = re.compile(r"(상승|올랐|올라|오른|오르|증가|늘었|늘어|확대|높|웃돌|상회|많)|(하락|내렸|내려|내린|내리|감소|줄었|줄어|축소|낮|밑돌|하회|적)")


def _numbers(text: str) -> set[str]:
    """글 속의 숫자들. '1,088' 과 '1088', '09' 와 '9' 를 같은 숫자로 본다 (챗봇의 ask.numbers 와 같은 규칙).

    앞의 0 을 떼지 않으면 사실의 '2026-09-21' 과 문장의 '2026년 9월 21일' 이 다른 숫자로 보인다. 2026-12-03 에 주거안정플랜 브리핑이
    맞는 문장인데도 두 번 떨어져 규칙 문장으로 대신 나간 원인이었다. 소수는 그대로 견준다('0.6' 과 '0.60' 은 다르게 본다).
    """
    found = set()
    for token in NUMBER.findall(text):
        token = token.replace(",", "")
        found.add(token if "." in token else str(int(token)))
    return found


YEAR = re.compile(r"(\d{4})년")
MONTH = re.compile(r"(?<!\d)(\d{1,2})월")
YEAR_MONTH = re.compile(r"(\d{4})년\s*(\d{1,2})월")


def _periods(text: str) -> set[tuple[int, int]]:
    """글에 적힌 기준 시점 (연, 월). '최근 3개월', '1년 전', '2017년 이후' 는 시점이 아니다."""
    return {(int(year), int(month)) for year, month in YEAR_MONTH.findall(text)}


def _missing_periods(text: str, cited: list[dict]) -> list[tuple[str, str]]:
    """문장이 기준 시점을 적었는데, 근거로 쓴 사실 가운데 그 시점이 아닌 것이 있으면 (사실 번호, 그 사실의 시점)을 돌려준다.

    "2026년 9월 기준 미분양은 43호이고 … 순이동자 수는 -3,297명입니다"처럼 한 시점으로 여러 숫자를 묶으면, 10월 기준인 순이동자 수가
    9월 값으로 읽힌다. 숫자는 사실과 같아 숫자 검사로는 잡히지 않는다 (2026-12-03 에 보관된 문장 77건 가운데 8건에서 찾았다).
    문장이 '2026년 10월 …, 9월 …'처럼 연도를 한 번만 적는 경우도 있어 연도와 달을 따로 모아 본다.
    """
    years = {int(year) for year in YEAR.findall(text)}
    months = {int(month) for month in MONTH.findall(text)}
    if not years or not months:
        return []
    missing = []
    for item in cited:
        own = _periods(item["text"])
        if own and not any(year in years and month in months for year, month in own):
            missing.append((item["id"], "·".join(f"{year}년 {month}월" for year, month in sorted(own))))
    return missing


def _occurrences(number: str, text: str):
    """다른 숫자의 일부가 아닌 위치만 (예: '2.1' 을 '12.1' 안에서 찾지 않는다)."""
    return re.finditer(r"(?<![\d.,])" + re.escape(number) + r"(?![\d,]|\.\d)", text)


def _direction(pattern, text: str) -> int:
    match = pattern.search(text)
    return 0 if not match else 1 if match.group(1) else -1


def _after(text: str, end: int) -> str:
    """숫자 바로 뒤, 같은 구절 안(쉼표·괄호·다음 숫자 전까지 16자)."""
    return re.split(r"[,;·()]|\d", text[end:end + 16])[0]


def check(sentences: list[BriefSentence], facts: list[dict], banned_words=None, periods: bool = True) -> list[str]:
    """문장을 내보내도 되는지 본다. 문제가 없으면 빈 목록. 문제 문구는 재요청 프롬프트에 그대로 쓴다.

    banned_words: 쓰면 안 되는 표현의 정규식. 비우면 통계 문장용 BANNED(원인·전망·권유)를 쓴다.
    정책 문장은 원문에 '투자수요' 같은 낱말이 있어 더 좁은 규칙(권유·가격 방향의 단정)을 넘긴다.
    periods: 기준 시점 검사를 할지. 통계 사실은 사실마다 기준 시점이 하나라 검사한다. 정책 사실의 날짜는 발표일·효력일·종료일처럼
    역할이 여러 가지라 이 검사가 맞지 않는다(2026-12-03 에 6·30 대책 문장이 틀리지 않았는데도 떨어져, 정책 문장에서는 껐다).
    """
    banned_words = banned_words or BANNED
    by_id = {item["id"]: item for item in facts}
    problems = []
    if not 2 <= len(sentences) <= 4:
        problems.append(f"문장은 2~4개여야 하는데 {len(sentences)}개입니다.")
    for order, sentence in enumerate(sentences, 1):
        text = sentence.text.strip()
        cited = [by_id[fact_id] for fact_id in sentence.facts if fact_id in by_id]
        unknown = [fact_id for fact_id in sentence.facts if fact_id not in by_id]
        if not text or len(text) > 200:
            problems.append(f"문장 {order}: 비었거나 200자를 넘습니다.")
        if unknown or not cited:
            problems.append(f"문장 {order}: 근거 사실 번호가 없거나 목록에 없는 번호입니다({', '.join(unknown) or '없음'}).")
            continue
        banned = banned_words.search(text)
        if banned:
            problems.append(f"문장 {order}: 원인·전망·권유 표현('{banned.group()}')은 쓸 수 없습니다.")
        allowed = set().union(*(_numbers(item["text"]) for item in cited))
        extra = sorted(_numbers(text) - allowed)
        if extra:
            problems.append(f"문장 {order}: 근거로 적은 사실에 없는 숫자({', '.join(extra)})가 있습니다. 숫자를 바꾸거나 다른 사실의 숫자를 쓰지 마세요.")
        for fact_id, when in (_missing_periods(text, cited) if periods else ()):
            problems.append(f"문장 {order}: 사실 {fact_id}의 기준 시점({when})이 문장에 없습니다. "
                            "기준 시점이 다른 사실을 함께 쓸 때는 숫자마다 그 시점을 적으세요.")
        signs: dict[str, set[int]] = {}
        for item in cited:
            for number, sign in item["signed"]:
                signs.setdefault(number, set()).add(sign)
        for number, expected in signs.items():
            for match in _occurrences(number, text):
                before = text[max(0, match.start() - 1):match.start()]
                shown = 1 if before == "+" else -1 if before in ("-", "−") else 0
                moved = _direction(MOVE, _after(text, match.end()))
                if shown and shown not in expected:
                    problems.append(f"문장 {order}: {number}의 부호가 사실과 다릅니다.")
                elif moved and moved not in expected:
                    problems.append(f"문장 {order}: {number} 뒤의 상승·하락 표현이 사실의 부호와 맞지 않습니다.")
                elif not shown and not moved and expected == {-1}:
                    problems.append(f"문장 {order}: 음수인 {number}에 '-' 부호나 하락 표현이 없습니다.")
        for item in cited:
            if not item["compare"]:
                continue
            now, before_value, expected = item["compare"]
            first, second = next(_occurrences(now, text), None), next(_occurrences(before_value, text), None)
            if not first or not second or now == before_value:
                continue
            left, right = sorted((first, second), key=lambda match: match.start())
            said = _direction(COMPARE, text[left.end():right.start()]) or _direction(COMPARE, _after(text, right.end()))
            if said and said != expected:
                problems.append(f"문장 {order}: {now}와 1년 전 {before_value}의 높고 낮음이 사실과 반대입니다.")
    return problems


# ── 문장 만들기 ───────────────────────────────────────────────────────────

SYSTEM = (
    "너는 한국 주택시장 통계를 문장으로 옮기는 편집자다. 다음 규칙을 지킨다.\n"
    "1. [사실]에 있는 숫자만 쓴다. 숫자를 바꾸거나 반올림하거나 새로 계산하지 않는다.\n"
    "2. 변화율은 사실에 적힌 부호(+, -)를 그대로 붙여 쓴다. 예: +2.1%, -0.4%.\n"
    "3. 원인, 전망, 매수·매도 권유를 쓰지 않는다. 지나간 숫자와 그 높낮이만 서술한다.\n"
    "4. 문장마다 근거로 쓴 사실 번호를 facts 에 적는다. 그 문장의 숫자는 모두 그 사실들에 있어야 한다.\n"
    "5. '~습니다' 체의 평이한 문장 3개를 쓴다. 한 문장은 120자 이내다.\n"
    "6. 기준 시점(예: 2026년 9월 기준)이 같은 사실끼리 한 문장에 묶고 그 시점은 문장에서 한 번만 적는다. 기준 시점이 다른 사실을 같은 문장에 넣을 때는 그 숫자 바로 앞에 그 사실의 시점을 따로 적는다. sentences 의 항목 하나에는 문장 하나만 쓴다.\n"
    "반드시 JSON으로만 답한다."
)


def _prompt(facts: dict) -> list[dict]:
    lines = "\n".join(f"[{item['id']}] {item['text']}" for item in facts["facts"])
    user = (
        f"[지역] {facts['region']}\n[기간] 최근 {facts['window_months']}개월\n\n[사실]\n{lines}\n\n[쓸 내용]\n"
        "문장 1: 월세통합가격지수의 수준과 최근 변화율, 시도 순위와 평균 (F1, F2)\n"
        "문장 2: 전세가격지수와 매매가격지수의 같은 기간 변화율\n"
        "문장 3: 나머지 사실 가운데 1년 전과 차이가 큰 것 한두 가지. 1년 전보다 높아졌는지 낮아졌는지(늘었는지 줄었는지)를 분명히 쓴다"
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def rule_sentences(facts: dict) -> list[dict]:
    """LLM 없이 사실만 이어 붙인 문장. 언제나 check 를 통과하도록 사실의 표기를 그대로 쓴다."""
    by_id = {item["id"]: item for item in facts["facts"]}
    head, months = facts["headline"], facts["window_months"]
    result = [
        {"text": f"{facts['region']}의 월세통합가격지수는 {_ym(facts['period'])} 기준 {head['now']}이고, 최근 {months}개월 동안 {head['change']} 움직였습니다.",
         "facts": ["F1", "F2"]},
        {"text": f"이 변화율은 {head['of']}개 시도 가운데 {head['rank']}위이고, {head['of']}개 시도 평균은 {head['average']}입니다.", "facts": ["F2"]},
    ]
    others = [by_id[fact_id]["text"] for fact_id in ("F4", "F5") if fact_id in by_id]
    if others:
        result.append({"text": " ".join(others), "facts": [fact_id for fact_id in ("F4", "F5") if fact_id in by_id]})
    if "F6" in by_id:
        result.append({"text": by_id["F6"]["text"], "facts": ["F6"]})
    return result


def write_verified(facts: list[dict], messages: list[dict], rule: list[dict], *, label: str, max_tokens: int = 700, banned_words=None,
                   periods: bool = True) -> dict:
    """사실 목록으로 쓰게 한 문장을 검사해 돌려준다. 지역 브리핑·지역 검토 보고서·시장 특이점 요약이 함께 쓴다.

    검사(check)를 통과하지 못하면 지적 사항을 붙여 한 번만 다시 요청하고, 그래도 안 되거나 모델을 부를 수 없으면 규칙 문장(rule)으로 대신한다.
    돌려주는 값: sentences · source('llm'|'rule') · verified · attempts · model · note · problems · usage.
    """
    def fallback(note, attempts, problems):
        return {"sentences": rule, "source": "rule", "verified": True, "attempts": attempts, "model": None, "note": note, "problems": problems, "usage": None}

    if not llm.configured():
        return fallback("LLM 이 설정되지 않아 규칙으로 만든 문장을 보여 드립니다.", 0, [])
    problems, attempts, unreachable = [], 0, False
    seconds = prompt_tokens = completion_tokens = 0
    for attempts in (1, 2):
        try:
            draft, usage = llm.ask_json(messages, BriefDraft, max_tokens=max_tokens)
        except llm.LLMError as exc:
            problems = [str(exc)]
            if exc.retry and attempts == 1:
                continue
            # 요청 한도(분당 호출 수)·시간 초과·연결 실패. 2026-11-29 에 51개 조합을 연달아 불렀을 때 실제로 겪었다.
            unreachable = not exc.retry
            break
        seconds += usage["seconds"]
        prompt_tokens += usage["prompt_tokens"] or 0
        completion_tokens += usage["completion_tokens"] or 0
        problems = check(draft.sentences, facts, banned_words, periods)
        if not problems:
            return {"sentences": [sentence.model_dump() for sentence in draft.sentences], "source": "llm", "verified": True,
                    "attempts": attempts, "model": usage["model"], "note": None, "problems": [],
                    "usage": {"seconds": round(seconds, 2), "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}}
        logger.warning("%s rejected (attempt %s): %s", label, attempts, problems)
        messages = messages + [
            {"role": "assistant", "content": usage["raw"]},
            {"role": "user", "content": "아래 문제가 있어 그대로 쓸 수 없다. 문제를 모두 고쳐 전체를 다시 써라.\n" + "\n".join(f"- {p}" for p in problems)},
        ]
    if unreachable:
        return fallback("지금은 AI 모델을 부를 수 없어(요청 한도 또는 연결 문제) 규칙으로 만든 문장을 보여 드립니다. 몇 분 뒤 다시 시도합니다.",
                        attempts, problems)
    return fallback("AI 문장이 검증을 통과하지 못해 규칙으로 만든 문장을 보여 드립니다.", attempts, problems)


def stored_or_written(kind: str, scope: str, digest: str, write, version: str = PROMPT_VERSION) -> dict:
    """검증을 통과한 문장을 DB 에서 찾고, 없으면 write() 로 새로 써서 보관한다 (규칙 문장은 보관하지 않는다).

    열쇠에 모델 이름과 프롬프트 판(version)을 넣어, 모델이나 프롬프트를 바꾸면 새로 쓴다.
    """
    key = f"{kind}:{scope}:{digest}:{llm.model_name() or 'none'}:{version}"
    stored = ai_store.get(key) if llm.configured() else None
    if stored:
        return stored
    result = write()
    if result["source"] == "llm":
        ai_store.put(key, f"{kind}:{scope}", result)
    return result


def _write(facts: dict) -> dict:
    base = {"region": facts["region"], "window_months": facts["window_months"], "period": facts["period"],
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    written = write_verified(facts["facts"], _prompt(facts), rule_sentences(facts), label=f"region brief ({facts['region']}, {facts['window_months']}개월)")
    return {**base, **written}


def region_brief(region: str, months: int) -> dict:
    facts = region_facts(region, months)
    key = f"{region}:{months}:{facts['digest']}"
    hit = _briefs.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    result = stored_or_written("brief", f"{region}:{months}", facts["digest"], lambda: _write(facts))
    _briefs[key] = (time.time() + (BRIEF_TTL if result["source"] == "llm" else FALLBACK_TTL), result)
    return result
