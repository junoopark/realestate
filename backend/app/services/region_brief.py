"""지역 브리핑 — 숫자는 코드가 계산하고 문장만 LLM 이 쓴다. 문장은 검사를 통과해야 나간다.

통계 사실(F1~F10)에 정책 사실(P1~P3: 규제지역 상태, 이 지역에 해당하는 최근 대책)을 더해, 동향 문장 끝에 정책 문장 한두 개가 붙는다.
정책 사실은 팀이 공식 발표를 읽고 정리한 정책 원장과 규제지역 이력에서만 가져오고, 대책이 가격에 미친 영향은 쓰지 않는다.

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

from app.services import ai_store, cache, llm, policy_context
from app.services.regions import SIDO
from app.services.trend import trend_word

logger = logging.getLogger(__name__)

WINDOWS = (1, 3, 6, 12, 24)   # 동향을 볼 기간(개월). 홈과 지역별 동향 화면이 같은 값을 쓴다
# 가격지수: 변화율(%)로 본다. (key, 변수 ID, 표의 이름, 문장에 쓰는 이름)
INDEXES = (
    ("rent", "V001", "월세", "월세통합가격지수"),
    ("jeonse", "V026", "전세", "아파트 전세가격지수"),
    ("sale", "V002", "매매", "아파트 매매가격지수"),
)
INDEX_LABELS = {key: label for key, _, _, label in INDEXES}
# 수준 지표: 1년 전 값과 나란히 본다. (key, 변수 ID, 표의 이름, 문장에 쓰는 이름, 소수 자리, 단위, 차이 단위)
LEVELS = (
    ("rent_supply", "V005", "월세 수급", "아파트 월세수급동향 지수", 1, "", ""),
    ("jeonse_supply", "V032", "전세 수급", "아파트 전세수급동향 지수", 1, "", ""),
    ("jeonse_ratio", "V003", "전세가율", "아파트 전세가율", 1, "%", "%p"),
    ("conversion", "V004", "전월세전환율", "아파트 전월세전환율", 2, "%", "%p"),
)
UNSOLD = ("unsold", "V038", "미분양", "미분양 주택")
VARS = [spec[1] for spec in INDEXES + LEVELS] + [UNSOLD[1]]
NATION = "전국"
REGIONS = (NATION, *SIDO)      # 동향 숫자·문장이 받는 지역. 전국은 가격지수 세 개만 있다(수급·전세가율 등은 시도 계열만 수집)
# 전국 가격지수는 수집 단위가 따로다(indicator_registry 의 V001.N 등). 묶음 응답에서는 변수 ID 가 같고 scope 가 nation 이다
NATION_SPECS = [f"{spec[1]}.N" for spec in INDEXES]

BUNDLE_TTL = 15 * 60          # 지표 묶음: 운영 CDN 이 1시간 캐시하므로 15분이면 충분하다
BRIEF_TTL = 6 * 60 * 60       # 검증을 통과한 AI 문장: 같은 자료에는 다시 부르지 않는다
FALLBACK_TTL = 5 * 60         # 규칙 문장으로 대신한 결과: 5분 뒤 다시 시도한다(장애 중 매 요청마다 부르지 않게)
# 프롬프트나 검사 규칙을 바꾸면 올린다: DB 에 보관한 문장을 새로 쓰게 된다.
# v2 (2026-12-03): 기준 시점이 다른 사실을 한 시점으로 묶은 문장을 걸러 내는 검사와 그 규칙을 프롬프트에 더했다.
# v3 (2026-12-03): v2 의 문장은 숫자마다 "2026년 10월 기준"을 되풀이해 읽기 무거웠다. 같은 시점의 사실은 묶고 시점을 한 번만 적게 했다.
PROMPT_VERSION = "v3"         # 지역 검토 보고서 요약·정책 브리핑이 함께 쓰는 판 (stored_or_written 의 기본값)
# 지역 브리핑의 판. 정책 사실을 더하면서 따로 두었다 — 함께 올리면 프롬프트가 그대로인 보고서 요약·정책 브리핑까지 새로 쓰게 된다.
# v4 (2026-12-06): 정책 사실(P1~P3)을 더해 통계 문장 뒤에 정책 문장 두 개(규제지역·대출 규제 / 가장 최근 대책)를 쓰게 했다.
# v5 (2026-12-06): v4 로 85건을 만들어 보니 6건이 첫 시도에 떨어졌고, 그 가운데 4건은 대책 이름 '6·30'을 '6.30'·'6,30'으로
#                  바꿔 써서 숫자 검사에 걸린 것이었다. 규칙 7에 '대책 이름은 글자 그대로'를 더했다.
# v6 (2026-12-06): 정책 문장 두 개는 동향 문단을 두 배로 늘렸다(요청은 한두 줄). 정책을 한 문장으로 잇게 하고 문장 수 상한을
#                  다시 4개로 했다. 그런데 한 문장이 150자로 나왔다.
# v7 (2026-12-06): 정책 문장의 꼴을 정해 주고(110자), 130자를 넘으면 검사에서 돌려보낸다. 그 지역이 직접 대상이 아닌 조치는
#                  사실에서 뺐다 (docs/ai-log.md 10절).
BRIEF_VERSION = "v7"
POLICY_TTL = 10 * 60          # 정책 원장·규제지역 이력은 서버가 시작할 때만 바뀐다. 요청마다 DB 를 읽지 않게 잠시 기억한다
MAX_SENTENCES = 4             # 통계 문장 3개 + 정책 문장 1개
POLICY_CHARS = 130            # 정책 문장의 길이 상한. 프롬프트에는 110자로 적고 검사는 조금 여유를 둔다
_briefs: dict[str, tuple[float, dict]] = {}


class UpstreamError(Exception):
    """지표 API 에서 자료를 받지 못함."""


class NoData(Exception):
    """그 지역에서 선택한 가격지수 자료가 없음."""


# ── 자료 읽기 ─────────────────────────────────────────────────────────────

def _start_period(today: datetime | None = None) -> str:
    """42개월 전 'YYYY-MM'. 가장 긴 기간(24개월) 비교 + 지역별 공표 지연(미분양 등)을 덮는다."""
    today = today or datetime.now(timezone.utc)
    months = today.year * 12 + today.month - 1 - 42
    return f"{months // 12}-{months % 12 + 1:02d}"


def _bundle(base: str, vars: list[str], timeout) -> list[dict]:
    response = requests.get(base + "/indicators/bundle", params={"vars": ",".join(vars), "start": _start_period()},
                            timeout=timeout, headers={"User-Agent": "KHMI-AI/0.1 (region briefing)"})
    response.raise_for_status()
    return response.json()["metrics"]


def fetch_metrics() -> dict[str, dict]:
    base = os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or "https://www.khmi.kr/api"
    try:
        metrics = _bundle(base, VARS, (5, 30))
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError("지표 API 에서 자료를 받지 못했습니다.") from exc
    # 같은 변수가 지역 단위별(sido·gu·seoul)로 오므로 17개 시도 계열만 쓴다.
    out = {metric["var"]: metric for metric in metrics if metric.get("scope") == "sido"}
    # 전국 가격지수는 따로 묻는다. 아직 수집하지 않았으면 지표 API 가 그 자리에서 외부 기관을 불러 느리거나 실패할 수 있다
    # (2026-12-09: 한 요청에 섞어 물었다가 17개 시도 동향까지 503 이 됐다). 실패하면 전국만 '자료 없음'이 된다.
    indexes = {spec[1] for spec in INDEXES}
    try:
        nation = _bundle(base, NATION_SPECS, (5, 10))
    except (requests.RequestException, ValueError, KeyError, TypeError):
        logger.warning("전국 가격지수를 받지 못했습니다 (17개 시도 동향은 그대로 제공)")
        nation = []
    out.update({f"{metric['var']}@nation": metric for metric in nation if metric.get("scope") == "nation" and metric["var"] in indexes})
    return out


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


def _ymd(date: str) -> str:
    year, month, day = date.split("-")
    return f"{year}년 {int(month)}월 {int(day)}일"


def _fit(parts: list[str], limit: int = 190) -> str:
    """앞에서부터 길이 한도 안에 들어가는 것만 이어 붙인다 (문장 검사는 200자를 넘는 문장을 받지 않는다)."""
    text = ""
    for part in parts:
        if part and len(text) + len(part) + 1 <= limit:
            text = f"{text} {part}".strip()
    return text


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


def _nation_change(nation, sido, back):
    """전국 지수의 최신 시점에서 back 개월 전 대비 변화율과, 같은 달 기준 17개 시도의 평균·플러스/마이너스 시도 수(순위는 없다)."""
    index = _latest(nation["series"].get(NATION) or []) if nation else None
    if index is None:
        return None
    period = nation["periods"][index]
    now, before = _at(nation, NATION, index), _at(nation, NATION, index - back)
    result = {"period": period, "now": now, "change": (now / before - 1) * 100 if now is not None and before else None, "rank": None}
    if sido and period in sido["periods"]:
        at = sido["periods"].index(period)
        changes = []
        for name in SIDO:
            value, old = _at(sido, name, at), _at(sido, name, at - back)
            if value is not None and old:
                changes.append((value / old - 1) * 100)
        if changes:
            result.update(of=len(changes), average=sum(changes) / len(changes),
                          up=sum(1 for value in changes if round(value, 1) > 0), down=sum(1 for value in changes if round(value, 1) < 0))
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


def load_policy(region: str) -> dict:
    """그 지역의 정책 맥락: 규제지역 상태와 최근 대책. 팀이 공식 발표를 읽고 정리한 정책 원장과 규제지역 이력에서 읽는다.
    전국은 규제지역 상태 없이 가장 최근 대책만 본다."""
    def read():
        ledger = policy_context.content("policy-ledger")
        context = (policy_context.national_policy(ledger) if region == NATION
                   else policy_context.region_policy(region, policy_context.content("zones"), ledger))
        return {**context, "as_of": (ledger or {}).get("as_of", "")}
    return cache.get_or_set(f"ai:policy:{region}", POLICY_TTL, read)


def policy_facts(region: str, context: dict) -> tuple[list[dict], list[dict]]:
    """정책 사실(P1~P3)과, 화면이 링크로 보여 줄 대책 목록을 만든다.

    P1 규제지역 상태 · P2 이 지역에 해당하는 대책 가운데 가장 최근 것 · P3 대출·규제 조치 가운데 가장 최근 것(P2 와 다를 때).
    대책의 이름·발표일·단계·요약·이 지역이 대상인지만 옮긴다. 원장의 문구에 통계 문장에서 막는 표현(원인·전망·권유)이 있으면
    그 부분은 싣지 않는다 — 사실을 그대로 옮긴 문장이 검사에서 떨어지지 않게 하고, 정책 문장에만 느슨한 규칙을 두지 않기 위해서다.
    """
    def clean(text):
        return text if text and not BANNED.search(text) else ""

    facts, shown = [], []
    zone = context.get("zone")
    if zone:
        facts.append({"id": "P1", "text": f"{_topic(region)} {_ymd(zone['as_of'])} 기준 {zone['text']}", "parts": []})
    for fact_id, key in (("P2", "latest"), ("P3", "rule")):
        item = context.get(key)
        if not item or not clean(item["name"]):
            continue
        scope = "이 지역에 해당하는 " if item["direct"] else ""
        group = "대책" if key == "latest" else "대출·규제 조치"
        stage = f"(단계: {item['status']})" if clean(item["status"]) else ""
        head = f"{scope}{group} 가운데 가장 최근 것은 {_ymd(item['date'])} 발표된 {item['name']}입니다{stage}."
        parts = [head, clean(item["summary"]), clean(item["applies"])]
        facts.append({"id": fact_id, "text": _fit(parts), "parts": parts})
        shown.append({"id": item["id"], "short": item["short"], "name": item["name"], "date": item["date"], "status": item["status"],
                      "direct": item["direct"], "applies": item["applies"], "fact": fact_id})
    return [{**fact, "signed": [], "compare": None, "policy": True} for fact in facts], shown


def region_facts(region: str, months: int, metrics: dict[str, dict] | None = None, policy: dict | None = None, *, focus: str = "rent") -> dict:
    """표·머리 숫자·문장의 근거가 되는 사실 목록을 만든다. 화면과 LLM 이 같은 값을 쓴다."""
    if region not in REGIONS:
        raise ValueError("17개 시도 이름이나 '전국'이 아닙니다.")
    if months not in WINDOWS:
        raise ValueError("기간은 " + "·".join(str(window) for window in WINDOWS) + "개월 중 하나입니다.")
    metrics = load_metrics() if metrics is None else metrics
    rows, facts, used = [], [], []
    nation = region == NATION

    def index_metric(var):
        return metrics.get(f"{var}@nation" if nation else var)

    def change_stats(var, back):
        if nation:
            return _nation_change(metrics.get(f"{var}@nation"), metrics.get(var), back)
        metric = metrics.get(var)
        return _change_stats(metric, region, back) if metric else None

    def fact(fact_id, text, signed=(), compare=None):
        facts.append({"id": fact_id, "text": text, "signed": [list(pair) for pair in signed], "compare": compare})

    # F1~F3은 선택 지수, F4·F5는 나머지 두 지수. 기본 월세의 사실 번호와 캐시는 그대로 쓴다.
    indexes = sorted(INDEXES, key=lambda item: item[0] != focus)
    selected, var, _, label = indexes[0]
    if selected != focus:
        raise ValueError("동향 지표는 월세·전세·매매 중 하나입니다.")
    stats = change_stats(var, months)
    if not stats or stats["change"] is None:
        raise NoData(f"{region}의 {label} 자료가 없습니다.")
    period = stats["period"]
    change = _signed(stats["change"])
    average = _signed(stats["average"]) if stats.get("average") is not None else None
    headline = {"word": trend_word(stats["change"], months), "now": f"{stats['now']:.1f}", "change": change + "%", "direction": _sign(change),
                "monthly": _signed(stats["change"] / months, 2) + "%", "rank": stats["rank"], "of": stats.get("of", 0),
                "average": average + "%" if average else "—", "up": stats.get("up"), "down": stats.get("down")}
    fact("F1", f"{region}의 {label}는 {_ym(period)} 기준 {stats['now']:.1f}입니다.")
    if nation:
        # 전국은 순위가 없다. 같은 기간 17개 시도 평균만 나란히 둔다
        fact("F2", f"{label}의 최근 {months}개월 변화율은 {change}%입니다." + (f" 같은 기간 {stats['of']}개 시도 평균은 {average}%입니다." if average else ""),
             signed=[(change.lstrip("+-"), _sign(change))] + ([(average.lstrip("+-"), _sign(average))] if average else []))
    else:
        fact("F2", f"{label}의 최근 {months}개월 변화율은 {change}%이고, {stats['of']}개 시도 가운데 {stats['rank']}위입니다. "
                   f"{stats['of']}개 시도 평균은 {average}%입니다.",
             signed=[(change.lstrip("+-"), _sign(change)), (average.lstrip("+-"), _sign(average))])

    for number, (key, var, name, label) in enumerate(indexes):
        metric = index_metric(var)
        if not metric:
            continue
        year = change_stats(var, 12)
        if not year:
            continue
        used.append(metric)
        yoy = _signed(year["change"]) if year["change"] is not None else None
        rows.append({"key": key, "var": var, "name": name, "label": label, "period": year["period"], "now": f"{year['now']:.1f}",
                     "change": yoy + "%" if yoy else "—", "rank": year.get("rank"), "of": year.get("of")})
        if key == focus:
            if yoy:
                rank = "" if nation else f"이고, {year['of']}개 시도 가운데 {year['rank']}위"
                fact("F3", f"{label}의 1년 전 대비 변화율은 {yoy}%{rank}입니다.", signed=[(yoy.lstrip("+-"), _sign(yoy))])
            continue
        window = change_stats(var, months)
        if window and window["change"] is not None:
            moved = _signed(window["change"])
            fact(f"F{3 + number}", f"{label}의 최근 {months}개월 변화율은 {moved}%입니다 ({_ym(window['period'])} 기준).",
                 signed=[(moved.lstrip("+-"), _sign(moved))])

    for number, (key, var, name, label, digits, unit, diff_unit) in enumerate(LEVELS):
        metric = None if nation else metrics.get(var)   # 수급·전세가율·전환율은 시도 계열만 있다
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
    metric = None if nation else metrics.get(var)
    stats = _level_stats(metric, region) if metric else None
    if stats:
        used.append(metric)
        now, before = round(stats["now"]), round(stats["before"]) if stats["before"] is not None else None
        rows.append({"key": key, "var": var, "name": name, "label": label, "period": stats["period"], "now": f"{now:,}호",
                     "change": _signed((now / before - 1) * 100) + "%" if before else "—", "rank": stats["rank"], "of": stats["of"]})
        if before is not None:
            fact("F10", f"{_topic(label)} {_ym(stats['period'])} 기준 {now:,}호이고, 1년 전 값은 {before:,}호입니다.",
                 compare=[f"{now:,}", f"{before:,}", (now > before) - (now < before)])

    context = load_policy(region) if policy is None else policy
    policy_items, policies = policy_facts(region, context)
    facts.extend(policy_items)
    notes = (["전국은 한국부동산원이 공표한 전국 지수입니다. 시도 순위 대신 같은 기간 17개 시도 평균을 함께 적었습니다.",
              "월세·전세·매매의 변화는 1년 전 대비 변화율입니다. 수급·전세가율·전월세전환율·미분양은 시도별로만 봅니다."] if nation else
             ["월세·전세·매매의 변화는 1년 전 대비 변화율, 순위는 그 변화율이 높은 순입니다.",
              "수급·전세가율·전월세전환율·미분양의 변화는 1년 전 값과의 차이, 순위는 현재 값이 높은 순입니다."])
    notes.append("지표마다 최신 공표 월이 달라 기준 월을 함께 적었습니다.")
    if policy_items:
        as_of = f"({_ymd(context['as_of'])} 기준)" if context.get("as_of") else ""
        notes.append(f"정책 사실(P)은 팀이 공식 발표를 읽고 정리한 정책 원장{as_of}과 규제지역 이력에서 가져옵니다. 대책이 가격에 미친 영향은 다루지 않습니다.")

    for item in facts:
        if item["id"] in ("F1", "P1"):
            item["subject"] = region      # 이 사실로 쓴 문장에는 지역 이름이 글자 그대로 있어야 한다 (check)
    fetched = [metric.get("fetched_at") for metric in used if metric.get("fetched_at")]
    digest = hashlib.sha1(f"{region}|{months}|".encode() + "\n".join(item["text"] for item in facts).encode()).hexdigest()[:12]
    return {
        "region": region, "window_months": months, "focus": focus, "period": period, "headline": headline, "rows": rows, "facts": facts,
        "sources": [{"var": metric["var"], "label": metric.get("label", ""), "source": metric.get("source", ""),
                     "source_name": metric.get("source_name", ""), "url": metric.get("source_url", ""),
                     "period": metric["periods"][-1] if metric.get("periods") else None} for metric in used],
        "data_fetched_at": max(fetched) if fetched else None, "digest": digest, "policies": policies, "notes": notes,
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
    같은 이유로, 통계 사실과 섞여 있는 정책 사실(policy=True)은 기준 시점 검사에서만 뺀다. 숫자·금지 표현 검사는 똑같이 받는다.
    """
    banned_words = banned_words or BANNED
    by_id = {item["id"]: item for item in facts}
    problems = []
    if not 2 <= len(sentences) <= MAX_SENTENCES:
        problems.append(f"문장은 2~{MAX_SENTENCES}개여야 하는데 {len(sentences)}개입니다.")
    for order, sentence in enumerate(sentences, 1):
        text = sentence.text.strip()
        cited = [by_id[fact_id] for fact_id in sentence.facts if fact_id in by_id]
        unknown = [fact_id for fact_id in sentence.facts if fact_id not in by_id]
        if not text or len(text) > 200:
            problems.append(f"문장 {order}: 비었거나 200자를 넘습니다.")
        elif cited and all(item.get("policy") for item in cited) and len(text) > POLICY_CHARS:
            problems.append(f"문장 {order}: 정책 문장이 {len(text)}자입니다. 내용을 줄여 110자 이내의 한 문장으로 쓰세요.")
        if unknown or not cited:
            problems.append(f"문장 {order}: 근거 사실 번호가 없거나 목록에 없는 번호입니다({', '.join(unknown) or '없음'}).")
            continue
        renamed = [item["subject"] for item in cited if item.get("subject") and item["subject"] not in text]
        if renamed:
            # 2026-12-06: '강원'을 '강은'으로 쓴 문장이 다른 검사를 모두 통과했다. 숫자만 보는 검사로는 이름의 오타를 잡지 못한다.
            problems.append(f"문장 {order}: 지역 이름({renamed[0]})이 글자 그대로 들어 있지 않습니다.")
        banned = banned_words.search(text)
        if banned:
            problems.append(f"문장 {order}: 원인·전망·권유 표현('{banned.group()}')은 쓸 수 없습니다.")
        allowed = set().union(*(_numbers(item["text"]) for item in cited))
        extra = sorted(_numbers(text) - allowed)
        if extra:
            problems.append(f"문장 {order}: 근거로 적은 사실에 없는 숫자({', '.join(extra)})가 있습니다. 숫자를 바꾸거나 다른 사실의 숫자를 쓰지 마세요.")
        for fact_id, when in (_missing_periods(text, [item for item in cited if not item.get("policy")]) if periods else ()):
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
    "5. '~습니다' 체의 평이한 문장을 [쓸 내용]에 적힌 수만큼 쓴다. 통계 문장은 120자, 정책 문장은 110자 이내다.\n"
    "6. 기준 시점(예: 2026년 9월 기준)이 같은 사실끼리 한 문장에 묶고 그 시점은 문장에서 한 번만 적는다. 기준 시점이 다른 사실을 같은 문장에 넣을 때는 그 숫자 바로 앞에 그 사실의 시점을 따로 적는다. sentences 의 항목 하나에는 문장 하나만 쓴다.\n"
    "7. 번호가 P로 시작하는 사실은 정책이다. 통계 문장과 섞지 않고 따로, 한 문장으로 쓴다. 대책의 이름, 발표일, 단계, 내용, 이 지역이 대상인지만 옮긴다. "
    "대책 이름은 사실에 적힌 글자 그대로 쓴다. 이름 속 가운뎃점(·)을 마침표나 쉼표로 바꾸거나 빼지 않는다. "
    "대책이 가격을 움직였다거나 효과가 있었다는 말, 대책에 대한 평가는 쓰지 않는다.\n"
    "반드시 JSON으로만 답한다."
)


def _prompt(facts: dict) -> list[dict]:
    lines = "\n".join(f"[{item['id']}] {item['text']}" for item in facts["facts"])
    ids = {item["id"] for item in facts["facts"]}
    compare = "17개 시도 평균과의 비교" if facts["region"] == NATION else "시도 순위와 평균"
    wanted = [
        f"{INDEX_LABELS[facts.get('focus', 'rent')]}의 수준과 최근 변화율, {compare} (F1, F2)",
        "다른 가격지수의 같은 기간 변화율 (F4·F5 중 제공된 사실)",
        "나머지 통계 사실(번호가 F로 시작) 가운데 1년 전과 차이가 큰 것 한두 가지. 1년 전보다 높아졌는지 낮아졌는지(늘었는지 줄었는지)를 분명히 쓴다",
    ]
    policy = [fact_id for fact_id in ("P1", "P2", "P3") if fact_id in ids]
    if policy == ["P1"]:
        wanted.append("정책 — 규제지역 상태 (P1). 기준일은 쓰지 않는다")
    elif policy:
        # 꼴을 정해 준다. 그냥 맡기면 사실의 글을 거의 다 옮겨 150자를 넘겼다 (2026-12-06, v6 의 첫 시험).
        zone = "(지역)은 (규제지역 상태)이며, " if "P1" in ids else ""
        shape = (f"'{zone}(P3 대책 이름)((P3 발표일))에 이어 (P2 발표일) (P2 핵심 내용)을 담은 (P2 대책 이름)이 발표됐습니다.'" if {"P2", "P3"} <= ids
                 else f"'{zone}가장 최근 대책은 (발표일) 발표된 (대책 이름)으로, (핵심 내용)입니다.'")
        wanted.append(f"정책 — 규제지역 상태와 최근 대책을 한 문장으로 잇는다 ({', '.join(policy)}). 110자 이내. 꼴: {shape} "
                      "규제지역 상태의 기준일, 대책의 단계, '지역을 가리지 않는 조치'라는 말은 쓰지 않는다. 핵심 내용은 사실의 낱말로 20자 안팎")
    user = (f"[지역] {facts['region']}\n[기간] 최근 {facts['window_months']}개월\n\n[사실]\n{lines}\n\n[쓸 내용] 문장 {len(wanted)}개\n"
            + "\n".join(f"문장 {order}: {text}" for order, text in enumerate(wanted, 1)))
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def rule_sentences(facts: dict) -> list[dict]:
    """LLM 없이 사실만 이어 붙인 문장. 언제나 check 를 통과하도록 사실의 표기를 그대로 쓴다."""
    by_id = {item["id"]: item for item in facts["facts"]}
    head, months = facts["headline"], facts["window_months"]
    label = INDEX_LABELS[facts.get("focus", "rent")]
    result = [
        {"text": f"{facts['region']}의 {label}는 {_ym(facts['period'])} 기준 {head['now']}이고, 최근 {months}개월 동안 {head['change']} 움직였습니다.",
         "facts": ["F1", "F2"]},
    ]
    if head.get("rank") is not None:
        result.append({"text": f"이 변화율은 {head['of']}개 시도 가운데 {head['rank']}위이고, {head['of']}개 시도 평균은 {head['average']}입니다.", "facts": ["F2"]})
    elif head.get("average") not in (None, "—"):
        result.append({"text": f"같은 기간 {head['of']}개 시도 평균은 {head['average']}입니다.", "facts": ["F2"]})
    others = [by_id[fact_id]["text"] for fact_id in ("F4", "F5") if fact_id in by_id]
    if others:
        result.append({"text": " ".join(others), "facts": [fact_id for fact_id in ("F4", "F5") if fact_id in by_id]})
    if "F6" in by_id:
        result.append({"text": by_id["F6"]["text"], "facts": ["F6"]})
    # 정책 문장 하나: 규제지역 상태에 대책의 이름·발표일·단계를 잇는다. 정책 문장의 길이 검사에 걸리지 않게 한도 안에 드는 사실까지만 쓴다.
    line, cited = "", []
    for fact_id in ("P1", "P2", "P3"):
        part = (by_id[fact_id]["parts"] or [by_id[fact_id]["text"]])[0] if fact_id in by_id else ""
        if part and len(line) + len(part) + 1 <= POLICY_CHARS:
            line, cited = f"{line} {part}".strip(), cited + [fact_id]
    policy = [{"text": line, "facts": cited}] if line else []
    return result[:MAX_SENTENCES - len(policy)] + policy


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


def stored_or_written(kind: str, scope: str, digest: str, write, version: str = PROMPT_VERSION, valid=None) -> dict:
    """검증을 통과한 문장을 DB 에서 찾고, 없으면 write() 로 새로 써서 보관한다 (규칙 문장은 보관하지 않는다).

    열쇠에 모델 이름과 프롬프트 판(version)을 넣어, 모델이나 프롬프트를 바꾸면 새로 쓴다.
    valid: 보관된 결과를 그대로 써도 되는지 보는 함수. 검사를 고친 뒤에는 예전 검사를 통과한 문장이 남아 있을 수 있어,
    지역 브리핑은 꺼낼 때 지금의 검사로 한 번 더 본다. 통과하지 못하면 새로 쓴다.
    """
    key = f"{kind}:{scope}:{digest}:{llm.model_name() or 'none'}:{version}"
    stored = ai_store.get(key) if llm.configured() else None
    if stored and (valid is None or valid(stored)):
        return stored
    if stored:
        logger.warning("%s:%s stored sentences no longer pass the check; writing again", kind, scope)
    result = write()
    if result["source"] == "llm":
        ai_store.put(key, f"{kind}:{scope}", result)
    return result


def _write(facts: dict) -> dict:
    base = {"region": facts["region"], "window_months": facts["window_months"], "focus": facts["focus"], "period": facts["period"],
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with_policy = any(item.get("policy") for item in facts["facts"])
    written = write_verified(facts["facts"], _prompt(facts), rule_sentences(facts), label=f"region brief ({facts['region']}, {facts['window_months']}개월)",
                             max_tokens=900 if with_policy else 700)
    return {**base, **written}


def _still_passes(stored: dict, facts: list[dict]) -> bool:
    """보관해 둔 문장이 지금의 검사를 통과하는지."""
    try:
        return not check([BriefSentence(**sentence) for sentence in stored.get("sentences") or []], facts)
    except (TypeError, ValueError):
        return False


def region_brief(region: str, months: int, *, focus: str = "rent") -> dict:
    facts = region_facts(region, months, focus=focus)
    key = f"{region}:{months}:{facts['digest']}"
    hit = _briefs.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    result = stored_or_written("brief", f"{region}:{months}", facts["digest"], lambda: _write(facts), version=BRIEF_VERSION,
                               valid=lambda stored: _still_passes(stored, facts["facts"]))
    _briefs[key] = (time.time() + (BRIEF_TTL if result["source"] == "llm" else FALLBACK_TTL), result)
    return result
