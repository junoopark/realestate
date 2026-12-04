"""5주차 프로토타입(w5-prototype)의 HTML 안에 들어 있던 자료를 저장소의 데이터 파일로 옮긴다.

프로토타입은 정적 HTML 이라 정책 원장, 정책 기조 지수, 규제지역 이력, 시군구 지도 도형이 HTML 과
그 안의 스크립트에 값으로 들어 있다. 이 스크립트는 그 값을 읽어 아래 세 파일로 옮긴다. 자료의 출처는
프로토타입 파일이며, 여기서는 값을 새로 지어내지 않고 이름과 날짜 표기를 바꾸거나 흩어져 있던 값을 한데 모은다.

읽는 파일 (w5-prototype/)
  policy.html  정책 기조 사건(EV), 주요 대책(P·X·EVAL), 새 발표(NEWS), 평가 기준·분류·탭 이름, 기조 지수 그림
  index.html   분야별 흐름(FLOWS), 수단별 상태(TOOLS), 새 발표 한 줄 요약(NEWS), 최근 12개월 대책 수
  zone.html    규제지역 변경 이력과 시군구별 상태(this.D), 상태 문자 설명(RN·LN·COL·범례), 시군구 도형(svg path)
  region.html  시도별 규제지역 비중의 월별 값(this.D 의 reg)
  README.md    자료 기준일

쓰는 파일
  backend/data/policy-ledger.json  GET /policies/ledger 가 돌려주는 자료
  backend/data/zones.json          GET /zones 가 돌려주는 자료
  web/src/data/sigungu.json        규제지역 지도의 시군구 도형

응답 모양은 docs/통합-설계.md 4장에 있다. 옮기면서 바꾸는 것은 다음과 같다.
  - 날짜: '2025.10.15', '2016.11.3 발표' → '2025-10-15'. 월은 '2023.01' → '2023-01'.
    분야별 흐름의 표시용 날짜('2025.06~10')는 그대로 둔다.
  - 이름: hl → highlights, aud → audience, src → sources, dir → direction, rel → relation, ai → commentary,
    check → checkpoint, see → watch, mkt → market. 규제지역은 d → date, a → announced, t → title,
    src → source, off → official, n·nl → counts, r → reg, l → ltp, ch → changes, sd → sido, hist → history.
  - 정책 기조 사건의 change 문장('정책 기조 50 → 55 (규칙 1개 강화)')에서 after·delta·counted 를 읽고,
    그 값으로 계단 꼴 points 를 만든다.
  - 새 발표의 line 은 홈 화면에 한 줄 요약이 있는 3건만 그 문장이고, 나머지는 body 를 그대로 쓴다.
  - 프로토타입에 그대로 있지 않고 여기서 적는 것: source_note, sigungu.json 의 source, notes.example(화면의
    '예시' 표시를 옮긴 문장), 그리고 아래 상수 SHARE_WEIGHT(state_legend 의 weight)와 SIGN_WORDS(change_signs).
    두 상수는 프로토타입의 값과 맞는지 실행할 때마다 확인한다.
화면 배치용 값(pos, xs, href, 색 이름표)은 옮기지 않는다.

찾는 값이 프로토타입에 없거나 값끼리 서로 맞지 않으면 파일을 쓰지 않고 오류로 멈춘다.
일부만 옮긴 자료가 남지 않게 하려는 것이다. 표준 라이브러리만 쓴다.

사용법:
  python scripts/extract_w5_data.py           세 파일을 다시 만든다
  python scripts/extract_w5_data.py --check   저장소의 세 파일이 프로토타입과 같은지만 본다 (다르면 실패)
"""

import argparse
import html
import json
import re
from calendar import monthrange
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTO = ROOT / "w5-prototype"
LEDGER = ROOT / "backend" / "data" / "policy-ledger.json"
ZONES = ROOT / "backend" / "data" / "zones.json"
SIGUNGU = ROOT / "web" / "src" / "data" / "sigungu.json"

LEDGER_SOURCE_NOTE = (
    "팀이 정부·관계기관의 공식 발표를 검토해 정리한 자료입니다. "
    "5주차 중간발표 프로토타입(policy.html·index.html)에 넣어 두었던 값을 옮겼습니다."
)
ZONES_SOURCE_NOTE = (
    "팀이 국토교통부·기획재정부·지자체 발표와 이를 전한 보도를 검토해 정리한 자료입니다. "
    "사건마다 official 로 공식 원문과 언론 보도를 구분합니다. "
    "5주차 중간발표 프로토타입(zone.html·region.html)에 넣어 두었던 값을 옮겼습니다."
)
SIGUNGU_SOURCE = "통계청 2018년 시군구 경계 (프로토타입 zone.html 에서 옮김)"

# 프로토타입 항목의 키. 여기에 없는 키가 나오면 멈춘다 (모르는 값을 말없이 버리지 않으려고).
STANCE_EVENT_KEYS = ("date", "title", "summary", "change", "url", "org", "chips", "detail", "pos")
POLICY_KEYS = ("id", "short", "date", "kind", "dir", "name", "agency", "tools", "summary", "hl", "change",
               "timing", "reading", "aud", "mkt", "src", "ask")
NEWS_KEYS = ("id", "date", "cat", "kind", "status", "dirLabel", "title", "agency", "body", "who", "when", "url", "check")
ZONE_EVENT_KEYS = ("d", "a", "t", "src", "url", "off", "n", "nl", "r", "l", "ch", "sd")

# 시도별 규제지역 비중을 셀 때 상태 문자 하나의 무게. 프로토타입에는 '일부 지정은 0.5로 셉니다'라는 문장만 있다.
# 이 표로 다시 계산한 값이 zone.html 의 sd 와 region.html 의 reg 전부와 같아야 하며, build_zones 가 매번 확인한다.
# B(조정대상지역 + 투기과열지구 일부)는 시군구 전체가 조정대상지역이라 1 이다.
SHARE_WEIGHT = {"0": 0, "1": 1, "2": 1, "3": 1, "a": 0.5, "b": 0.5, "B": 1, "c": 0.5}

# '이날 바뀐 것'의 부호와 머리말에 꼭 들어 있는 낱말. '−' 는 빼기표(U+2212)다.
SIGN_WORDS = {"+": "지정", "−": "해제", "~": "범위 조정"}

PATH_D = re.compile(r"(?:M-?\d+ -?\d+l-?\d+(?: -?\d+|-\d+)*z)+")


class ExtractError(Exception):
    """프로토타입에서 기대한 값을 찾지 못했거나 값이 서로 맞지 않는다."""


def check(ok, message):
    if not ok:
        raise ExtractError(message)


# ── 프로토타입 파일 읽기 ──


def read(name):
    path = PROTO / name
    check(path.is_file(), f"프로토타입 파일이 없습니다: w5-prototype/{name}")
    return path.read_text(encoding="utf-8")


def find(pattern, text, what):
    """정규식에 맞는 곳이 꼭 한 군데여야 한다. 없거나 여러 곳이면 멈춘다."""
    found = list(re.finditer(pattern, text))
    check(len(found) == 1, f"{what}: 한 곳에서 찾아야 하는데 {len(found)}곳입니다 (패턴 {pattern})")
    return found[0]


def page_text(pattern, text, what):
    """HTML 본문에서 문장 하나를 읽는다 (엔티티를 풀고 앞뒤 공백을 뗀다)."""
    return html.unescape(find(pattern, text, what).group(1)).strip()


def unique_pairs(pairs):
    keys = [key for key, _ in pairs]
    check(len(keys) == len(set(keys)), f"같은 키가 두 번 나옵니다: {sorted(k for k, n in Counter(keys).items() if n > 1)}")
    return dict(pairs)


def json_at(pattern, text, what):
    """pattern 바로 뒤에 오는 JSON 값을 읽는다."""
    start = find(pattern, text, what).end()
    try:
        return json.JSONDecoder(object_pairs_hook=unique_pairs).raw_decode(text, start)[0]
    except json.JSONDecodeError as error:
        raise ExtractError(f"{what}: JSON 으로 읽지 못했습니다 ({error})") from None


class JsLiteral:
    """JS 리터럴을 파이썬 값으로 바꾼다.

    프로토타입의 P·FLOWS·TOOLS 등은 JSON 이 아니라 JS 로 적혀 있다(작은따옴표 문자열, 따옴표 없는 키).
    다루는 문법은 객체·배열·문자열·숫자·true·false·null 과 문자열 + 문자열뿐이고,
    이름은 names 로 넘겨받은 문자열 상수(예: M + '95092627' 의 M)만 안다. 그 밖의 것을 만나면 멈춘다.
    """

    NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
    WORD = re.compile(r"[A-Za-z_$][\w$]*")

    def __init__(self, text, pos, what, names=None):
        self.text, self.pos, self.what, self.names = text, pos, what, names or {}

    def fail(self, message):
        line = self.text.count("\n", 0, self.pos) + 1
        raise ExtractError(f"{self.what}: {message} ({line}번째 줄 '{self.text[self.pos:self.pos + 30]}')")

    def skip(self):
        while self.text[self.pos:self.pos + 1] in (" ", "\t", "\r", "\n"):
            self.pos += 1

    def take(self, token):
        self.skip()
        if self.text.startswith(token, self.pos):
            self.pos += len(token)
            return True
        return False

    def value(self):
        result = self.term()
        while self.take("+"):
            other = self.term()
            if not (isinstance(result, str) and isinstance(other, str)):
                self.fail("문자열끼리만 + 로 이을 수 있습니다")
            result += other
        return result

    def term(self):
        self.skip()
        char = self.text[self.pos:self.pos + 1]
        if char == "{":
            return self.items("}", keyed=True)
        if char == "[":
            return self.items("]", keyed=False)
        if char in ("'", '"'):
            return self.string()
        number = self.NUMBER.match(self.text, self.pos)
        if number:
            self.pos = number.end()
            return float(number.group()) if re.search(r"[.eE]", number.group()) else int(number.group())
        word = self.WORD.match(self.text, self.pos)
        if word and word.group() in ("true", "false", "null"):
            self.pos = word.end()
            return {"true": True, "false": False, "null": None}[word.group()]
        if word and word.group() in self.names:
            self.pos = word.end()
            return self.names[word.group()]
        self.fail("읽을 수 없는 값입니다")

    def items(self, close, keyed):
        """'{' 또는 '[' 에서 시작해 닫는 괄호까지 읽는다. 마지막 쉼표는 있어도 된다."""
        self.pos += 1
        result = {} if keyed else []
        while not self.take(close):
            if keyed:
                key = self.key()
                if not self.take(":"):
                    self.fail("':' 가 와야 합니다")
                if key in result:
                    self.fail(f"키 {key} 가 두 번 나옵니다")
                result[key] = self.value()
            else:
                result.append(self.value())
            if not self.take(","):
                if not self.take(close):
                    self.fail(f"',' 또는 '{close}' 가 와야 합니다")
                break
        return result

    def key(self):
        self.skip()
        if self.text[self.pos:self.pos + 1] in ("'", '"'):
            return self.string()
        word = self.WORD.match(self.text, self.pos)
        if not word:
            self.fail("키가 와야 합니다")
        self.pos = word.end()
        return word.group()

    def string(self):
        quote = self.text[self.pos]
        end = self.text.find(quote, self.pos + 1)
        if end < 0:
            self.fail("문자열이 닫히지 않았습니다")
        body = self.text[self.pos + 1:end]
        if "\\" in body or "\n" in body:
            self.fail("역슬래시나 줄바꿈이 든 문자열은 다루지 않습니다")
        self.pos = end + 1
        return body


def js_at(pattern, text, what, names=None):
    """pattern 바로 뒤에 오는 JS 리터럴을 읽는다."""
    return JsLiteral(text, find(pattern, text, what).end(), what, names).value()


def expect_keys(item, keys, what, optional=()):
    """프로토타입 항목의 키가 예상과 같은지 본다."""
    check(isinstance(item, dict), f"{what}: 객체가 아닙니다")
    have, need = set(item), set(keys)
    check(need <= have <= need | set(optional),
          f"{what}: 키가 예상과 다릅니다 (모르는 키 {sorted(have - need - set(optional))}, 없는 키 {sorted(need - have)})")


def iso_date(value, what):
    """'2025.10.15', '2016.11.3 발표' → '2025-10-15'. 달력에 없는 날짜면 멈춘다."""
    found = re.fullmatch(r"(\d{4})\.(\d{1,2})\.(\d{1,2})(?: 발표)?", value)
    check(found, f"{what}: 날짜를 읽지 못했습니다 ({value})")
    try:
        return date(*map(int, found.groups())).isoformat()
    except ValueError:
        raise ExtractError(f"{what}: 달력에 없는 날짜입니다 ({value})") from None


def iso_month(value, what):
    """'2023.01' → '2023-01'."""
    found = re.fullmatch(r"(\d{4})\.(\d{2})", value)
    check(found and 1 <= int(found.group(2)) <= 12, f"{what}: 월을 읽지 못했습니다 ({value})")
    return f"{found.group(1)}-{found.group(2)}"


def real_date(value, what):
    """이미 'YYYY-MM-DD' 로 적힌 날짜가 달력에 있는지 본다."""
    check(isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), f"{what}: 날짜 모양이 아닙니다 ({value})")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ExtractError(f"{what}: 달력에 없는 날짜입니다 ({value})") from None
    return value


def http_url(value, what):
    check(isinstance(value, str) and re.match(r"https?://\S+$", value), f"{what}: 주소가 http(s) 가 아닙니다 ({value})")
    return value


def basis_date(pages):
    """자료 기준일. README 의 '정책 발표 2026년 11월 21일까지'에서 읽고, 화면 위 안내문의 월·일과 같은지 본다."""
    found = find(r"정책 발표 (\d{4})년 (\d{1,2})월 (\d{1,2})일까지", read("README.md"), "자료 기준일(README.md)")
    year, month, day = map(int, found.groups())
    for name, text in pages.items():
        banner = find(r"정책 발표는 (\d{1,2})월 (\d{1,2})일까지의 실제 자료", text, f"자료 기준일({name})")
        check((int(banner.group(1)), int(banner.group(2))) == (month, day), f"{name}: 안내문의 기준일이 README 와 다릅니다")
    return date(year, month, day).isoformat()


# ── 정책 원장 (policy.html · index.html → policy-ledger.json) ──


def build_stance(policy, index):
    """정책 기조 지수: 지금 값과 설명, 계단 꼴 points, 사건 events."""
    raw_events = json_at(r"this\.EV = (?=\{)", policy, "정책 기조 사건(EV)")
    links = json_at(r"\bEVP = (?=\{)", policy, "사건과 대책의 연결(EVP)")
    check(set(links) <= set(raw_events), "EVP 에 EV 에 없는 사건이 있습니다")

    rule_note = page_text(r'<h2 id="trend-title"[^>]*>[^<]*</h2>\s*<p[^>]*>([^<]+)</p>', policy, "기조 지수 계산 규칙")
    points_per_rule = find(r"강화하면 \+(\d+), 완화하면 −(\d+)", rule_note, "규칙 하나의 점수")
    check(points_per_rule.group(1) == points_per_rule.group(2), "강화와 완화의 점수가 다릅니다")
    step = int(points_per_rule.group(1))
    first_month = find(r'aria-label="(\d{4})년 (\d{1,2})월부터 \d{4}년 \d{1,2}월까지 전국 정책 기조 흐름', policy, "기조 지수 시작 월")
    start = date(int(first_month.group(1)), int(first_month.group(2)), 1).isoformat()
    # 그림에서 이름을 붙여 보여 주는 대책 (x 좌표로 사건과 잇는다)
    chart_labels = {float(x): name for x, name in re.findall(
        r'<text x="([\d.]+)" y="[\d.]+" text-anchor="middle" font-size="12" font-weight="700" fill="#1f3166">([^<]+)</text>', policy)}
    check(chart_labels, "기조 지수 그림의 대책 이름표를 찾지 못했습니다")

    events, points, counted, level, last_day = [], [], [], None, ""
    for key, raw in raw_events.items():
        what = f"정책 기조 사건 {key}"
        expect_keys(raw, STANCE_EVENT_KEYS, what)
        day = iso_date(raw["date"], what)
        check(key == "e" + day.replace("-", ""), f"{what}: id 와 날짜({day})가 다릅니다")
        check(day > last_day, f"{what}: 날짜순이 아닙니다")
        last_day = day
        check(raw["detail"] == (key in links), f"{what}: detail 표시와 EVP 연결이 다릅니다")
        check(raw["chips"] and all(len(chip) == 2 for chip in raw["chips"]), f"{what}: chips 모양이 다릅니다")
        check(raw["pos"] and set(raw["pos"]) <= {"m", "b"}, f"{what}: pos 모양이 다릅니다")
        kind = raw["chips"][0][1]
        moved = re.fullmatch(r"정책 기조 (\d+) → (\d+) \(규칙 (\d+)개 (강화|완화)\)", raw["change"])
        kept = re.fullmatch(r"정책 기조 (\d+) 그대로 · .+", raw["change"])
        check(moved or kept, f"{what}: 지수 변화 문장을 읽지 못했습니다 ({raw['change']})")
        before = int((moved or kept).group(1))
        if level is None:  # 첫 사건 직전의 값이 지수의 출발점이다
            level = before
            points.append({"date": start, "value": level})
        check(before == level, f"{what}: 직전 지수({level})와 문장의 값({before})이 다릅니다")
        if moved:
            after, rules = int(moved.group(2)), int(moved.group(3))
            sign = 1 if moved.group(4) == "강화" else -1
            check(after - before == sign * step * rules, f"{what}: 규칙 {rules}개 × {step}점과 지수 변화가 맞지 않습니다")
            check(kind == ("tight" if sign > 0 else "ease"), f"{what}: 첫 이름표({kind})와 지수 방향이 다릅니다")
            check("m" in raw["pos"], f"{what}: 지수가 바뀐 사건인데 선 위의 점(pos.m)이 없습니다")
            level = after
            points.append({"date": day, "value": after})
            counted.append(key)
        else:
            check(kind not in ("tight", "ease"), f"{what}: 강화·완화 사건인데 지수가 그대로입니다")
        marker = raw["pos"].get("m")
        events.append({
            "id": key, "date": day, "title": raw["title"], "summary": raw["summary"], "change": raw["change"],
            "kind": kind, "chips": [{"name": name, "kind": tone} for name, tone in raw["chips"]],
            "delta": level - before, "after": level, "counted": bool(moved),
            "url": http_url(raw["url"], what), "org": raw["org"], "policy_id": links.get(key),
            "label": chart_labels.pop(marker[0], None) if marker else None,
        })
    check(not chart_labels, f"기조 지수 그림의 이름표가 사건과 이어지지 않습니다: {sorted(chart_labels.values())}")
    check_stance_chart(policy, points, [raw_events[key]["pos"]["m"][0] for key in counted])

    head = find(r"정책 기조 지수 · ((\d+) = [^<]+)</p>\s*<p[^>]*><span[^>]*>(\d+)</span><span[^>]*>([^<]+)</span></p>",
                policy, "지금 정책 기조")
    base_note, base, now, summary = head.group(1), int(head.group(2)), int(head.group(3)), head.group(4)
    home = find(r"정책 기조 지수 · ([^<]+)</span>\s*<span[^>]*><span[^>]*>(\d+)</span><span[^>]*>([^<]+)</span><span[^>]*>([^<]+)</span></span>",
                index, "홈 화면의 정책 기조")
    check((home.group(1), int(home.group(2)), home.group(4)) == (base_note, now, summary), "홈 화면과 정책 화면의 정책 기조가 다릅니다")
    scale = find(r'aria-label="(\d+)부터 (\d+)까지의 눈금에서 지금은 (\d+)입니다\.', policy, "기조 지수 눈금")
    scale_home = find(r'aria-label="(\d+)부터 (\d+)까지의 눈금에서 지금은 (\d+)입니다\. ([^"]+)"', index, "홈 화면의 눈금 설명")
    check(scale.groups() == scale_home.groups()[:3], "홈 화면과 정책 화면의 눈금이 다릅니다")
    check(now == level == int(scale.group(3)), f"지금 값이 서로 다릅니다 (화면 {now}, 사건을 쌓은 값 {level}, 눈금 {scale.group(3)})")
    return {
        "now": now, "label": home.group(3), "summary": summary, "base_note": base_note,
        "rule_note": rule_note,
        "scope_note": find(r"규제지역 지정·해제는 넣지 않았습니다\.", policy, "기조 지수의 범위 설명").group(),
        "scale_note": scale_home.group(4),
        "scale": {"min": int(scale.group(1)), "base": base, "max": int(scale.group(2))},
        "points": points, "events": events,
    }


def check_stance_chart(policy, points, marker_xs):
    """기조 지수 그림(SVG 계단선)이 points 와 같은 값을 그리는지 본다."""
    grid = re.findall(r'<line x1="44" y1="([\d.]+)" x2="944" y2="\1" stroke="#[0-9a-f]{6}" stroke-width="1"></line>\s*<text x="36"[^>]*>(\d+)</text>', policy)
    check(len(grid) >= 2, "기조 지수 그림의 눈금선을 찾지 못했습니다")
    marks = sorted((int(value), float(y)) for y, value in grid)
    (low, low_y), (high, high_y) = marks[0], marks[-1]
    line = find(r'<path d="M[\d.]+ ([\d.]+)((?:H[\d.]+V[\d.]+)+)H[\d.]+" fill="none" stroke="#1f3166"', policy, "기조 지수 계단선")
    steps = [(float(x), float(y)) for x, y in re.findall(r"H([\d.]+)V([\d.]+)", line.group(2))]
    heights = [float(line.group(1))] + [y for _, y in steps]
    check(len(heights) == len(points), f"계단선의 단 수({len(heights)})와 points 의 수({len(points)})가 다릅니다")
    for height, point in zip(heights, points):
        drawn = low + (low_y - height) * (high - low) / (low_y - high_y)
        check(abs(drawn - point["value"]) < 0.5, f"계단선의 높이({drawn:.1f})와 {point['date']} 의 지수({point['value']})가 다릅니다")
    for (x, _), marker_x in zip(steps, marker_xs):
        check(abs(x - marker_x) < 0.05, f"계단선이 꺾이는 곳({x})과 사건의 점({marker_x})이 다릅니다")


def build_recent(policy, index, events, as_of):
    """최근 12개월 강화·완화·공급 확대 대책 수. 두 화면의 숫자가 같고, 기조 사건을 세어도 같은지 본다."""
    shown = find(r"최근 12개월 강화 (\d+) · 완화 (\d+) · 공급 확대 (\d+)</p>", policy, "최근 12개월 대책 수(policy.html)")
    counts = dict(zip(("tight", "ease", "supply"), map(int, shown.groups())))
    tiles = r"\s*".join(rf"<span[^>]*><span[^>]*>(\d+)</span><span[^>]*>{name}</span></span>" for name in ("강화", "완화", "공급 확대"))
    home = find(r"최근 12개월 대책</span>\s*<div[^>]*>\s*" + tiles, index, "최근 12개월 대책 수(index.html)")
    check(list(map(int, home.groups())) == list(counts.values()), "최근 12개월 대책 수가 두 화면에서 다릅니다")
    since = f"{int(as_of[:4]) - 1}{as_of[4:]}"
    seen = Counter(chip["kind"] for event in events if since < event["date"] <= as_of for chip in event["chips"])
    check(all(seen[kind] == count for kind, count in counts.items()),
          f"최근 12개월 대책 수가 기조 사건과 다릅니다 (화면 {counts}, 사건 {dict(seen)})")
    return counts


def build_tools(policy, index):
    """수단별 지금 상태. 두 화면에 같은 값이 있어 서로 같은지 본다."""
    rows = json_at(r"\btools: (?=\[\[)", policy, "수단별 상태(policy.html)")
    tools = js_at(r"\bvar TOOLS = (?=\[)", index, "수단별 상태(index.html TOOLS)")
    for tool in tools:
        expect_keys(tool, ("name", "state", "kind"), "수단별 상태(TOOLS)")
    check([[tool["name"], tool["state"], tool["kind"]] for tool in tools] == rows, "수단별 상태가 두 화면에서 다릅니다")
    return tools


def build_flows(index):
    """분야별 흐름과 단계 이름. 표의 열 이름(이전 · 전환점 · 지금)을 단계 이름으로 쓴다."""
    stages = re.findall(r'<span role="columnheader">([^<]+)</span>', index)[1:]
    check(stages, "분야별 흐름 표의 열 이름을 찾지 못했습니다")
    flows = []
    for raw in js_at(r"\bvar FLOWS = (?=\[)", index, "분야별 흐름(FLOWS)"):
        numbered = [f"{part}{number}" for number in range(1, len(stages) + 1) for part in "dts"]
        expect_keys(raw, ["cat", "now", "check", "href", *numbered], "분야별 흐름(FLOWS)")
        flows.append({
            "cat": raw["cat"], "now": raw["now"], "check": raw["check"],
            "steps": [{"stage": stage, "date": raw[f"d{number}"], "title": raw[f"t{number}"], "sub": raw[f"s{number}"]}
                      for number, stage in enumerate(stages, 1)],
        })
    check(flows, "분야별 흐름(FLOWS)이 비어 있습니다")
    return stages, flows


def build_labels(policy):
    """화면에 쓰는 이름: 분류, 상세 탭과 그 탭이 보여 주는 항목, 상황별 이름."""
    categories = js_at(r"\bvar CATS = (?=\[)", policy, "분류(CATS)")
    check(categories[:1] == ["all"], "분류 목록의 첫 값이 'all'(전체)이 아닙니다")
    renamed = {"hl": "highlights", "aud": "audience"}
    tabs = []
    for key, label in js_at(r"\bvar TABS = (?=\[)", policy, "상세 탭(TABS)"):
        shown = find(rf"st\.tab === '{key}'\) panel = ([^\n]+)", policy, f"탭 {key} 의 내용").group(1)
        fields = list(dict.fromkeys(re.findall(r"\bpp\.(\w+)", shown)))  # 그 탭이 읽는 대책 항목
        check(fields, f"탭 {key}: 보여 주는 항목을 찾지 못했습니다")
        tabs.append({"key": key, "label": label, "fields": [renamed.get(name, name) for name in fields]})
    return {
        "categories": categories[1:],
        "tabs": tabs,
        "audience": js_at(r"\bvar LBL = (?=\{)", policy, "상황별 이름(LBL)"),
        "timing": find(r"\{ head: '([^']+)', text: pp\.timing\b", policy, "시행 시점의 이름").group(1),
        "reading": find(r"\{ head: '([^']+)', text: pp\.reading\b", policy, "주의의 이름").group(1),
    }


def build_policies(policy, labels):
    """주요 대책. P(본문) · X(분류·해설) · EVAL(기준별 평가)을 대책 하나로 합친다."""
    majors = js_at(r"\bvar P = (?=\[)", policy, "주요 대책(P)")
    extras = json_at(r"\bvar X = (?=\{)", policy, "대책별 분류·해설(X)")
    grades = json_at(r"\bEVAL = (?=\{)", policy, "기준별 평가(EVAL)")
    criteria = js_at(r"\bvar EVN = (?=\[)", policy, "평가 기준(EVN)")
    check(all(len(row) == 2 for row in criteria), "평가 기준(EVN)의 모양이 다릅니다")
    ids = [raw.get("id") for raw in majors]
    check(len(ids) == len(set(ids)) and set(ids) == set(extras) == set(grades), "P·X·EVAL 의 대책 id 가 서로 다릅니다")
    result = []
    for raw in majors:
        what = f"대책 {raw['id']}"
        expect_keys(raw, POLICY_KEYS, what, optional=("zone",))
        extra = extras[raw["id"]]
        expect_keys(extra, ("cats", "status", "rel", "ai", "check", "see"), f"{what} 의 X")
        expect_keys(raw["aud"], labels["audience"], f"{what} 의 aud")
        check(set(extra["cats"]) <= set(labels["categories"]), f"{what}: 분류 목록에 없는 분류가 있습니다")
        check(isinstance(raw.get("zone", False), bool), f"{what}: zone 이 참·거짓이 아닙니다")
        rows = grades[raw["id"]]
        check(len(rows) == len(criteria) and all(len(row) == 2 for row in rows), f"{what}: 기준별 평가의 모양이 다릅니다")
        check(raw["src"], f"{what}: 출처가 없습니다")
        for source in raw["src"]:
            expect_keys(source, ("title", "org", "url"), f"{what} 의 출처")
            http_url(source["url"], f"{what} 의 출처")
        check(all(len(pair) == 2 and (pair[1] is None or isinstance(pair[1], (int, float))) for pair in raw["mkt"]),
              f"{what}: mkt 모양이 다릅니다")
        result.append({
            "id": raw["id"], "short": raw["short"], "date": iso_date(raw["date"], what), "kind": raw["kind"],
            "direction": raw["dir"], "name": raw["name"], "agency": raw["agency"], "tools": raw["tools"],
            "cats": extra["cats"], "status": extra["status"], "zone": raw.get("zone", False),
            "summary": raw["summary"], "highlights": raw["hl"], "change": raw["change"],
            "timing": raw["timing"], "reading": raw["reading"], "audience": raw["aud"],
            "relation": extra["rel"], "commentary": extra["ai"], "checkpoint": extra["check"], "watch": extra["see"],
            "review": [{"name": name, "question": question, "grade": grade, "why": why}
                       for (name, question), (grade, why) in zip(criteria, rows)],
            "market": [[iso_month(month, what), value] for month, value in raw["mkt"]],
            "sources": raw["src"], "ask": raw["ask"],
        })
    return sorted(result, key=lambda item: item["date"])


def build_news(policy, index, categories):
    """새 발표. policy.html 의 목록에 홈 화면(index.html)의 한 줄 요약을 주소로 맞춰 붙인다."""
    prefix = js_at(r"\bvar M = (?=')", index, "국토부 보도자료 주소의 앞부분(M)")
    lines = {}
    for item in js_at(r"\bvar NEWS = (?=\[)", index, "홈 화면의 새 발표(NEWS)", {"M": prefix}):
        expect_keys(item, ("tag", "kind", "date", "title", "line", "src"), "홈 화면의 새 발표(NEWS)")
        check(item["src"] not in lines, "홈 화면의 새 발표에 같은 주소가 두 번 있습니다")
        lines[item["src"]] = item
    news = []
    for raw in json_at(r"\bNEWS = (?=\[)", policy, "새 발표(NEWS)"):
        expect_keys(raw, NEWS_KEYS, "새 발표(NEWS)")
        what = f"새 발표 {raw['id']}"
        day = iso_date(raw["date"], what)
        check(raw["cat"] in categories, f"{what}: 분류 목록에 없는 분류입니다")
        home = lines.pop(raw["url"], None)
        if home:
            check(iso_date(home["date"], what) == day and home["tag"] == raw["status"], f"{what}: 홈 화면의 날짜·상태와 다릅니다")
        news.append({
            "id": raw["id"], "date": day, "cat": raw["cat"], "kind": raw["kind"], "status": raw["status"],
            "direction": raw["dirLabel"], "title": raw["title"], "agency": raw["agency"],
            "line": home["line"] if home else raw["body"],  # 한 줄 요약은 홈 화면에 있는 것만 있다
            "body": raw["body"], "who": raw["who"], "when": raw["when"],
            "url": http_url(raw["url"], what), "checkpoint": raw["check"],
        })
    check(not lines, f"홈 화면의 새 발표가 policy.html 의 목록에 없습니다: {sorted(lines)}")
    ids, days = [item["id"] for item in news], [item["date"] for item in news]
    check(len(ids) == len(set(ids)), "새 발표의 id 가 겹칩니다")
    check(days == sorted(days, reverse=True), "새 발표가 최근 날짜순이 아닙니다")
    return news


def build_ledger_notes(policy):
    """화면에 함께 적혀 있던 설명. 프로토타입이 '예시'라고 표시한 항목도 여기에 남긴다."""
    ai_badge = page_text(r"AI 브리핑 <span[^>]*>([^<]+)</span>", policy, "AI 브리핑의 예시 표시")
    review = find(r'<h3 id="ev-t"[^>]*>기준별 평가 <span[^>]*>([^<]+)</span></h3>\s*<p[^>]*>([^<]+)</p>', policy, "기준별 평가의 설명")
    market = find(r"mkt: '([^']+)' \+ mk\.map\(.+?\)\.join\('[^']*'\) \+ '([^']+)'", policy, "같은 시기 지수 문장")
    return {
        "example": (
            f"프로토타입 화면에서 AI 브리핑(대책의 commentary·checkpoint·watch, 새 발표의 line·body·checkpoint)에는 ‘{ai_badge}’, "
            f"기준별 평가(review)에는 ‘{review.group(1)}’ 표시가 붙어 있었습니다."
        ),
        "review": review.group(2).strip(),
        "market": market.group(1).rstrip(": ") + market.group(2),
        "news": page_text(r'(?s)value="\{\{d\.news\}\}"[^>]*>\s*<dl.*?</dl>\s*<p[^>]*>([^<]+)</p>', policy, "새 발표의 설명"),
    }


def build_ledger():
    policy, index = read("policy.html"), read("index.html")
    as_of = basis_date({"policy.html": policy, "index.html": index})
    stance = build_stance(policy, index)
    labels = build_labels(policy)
    policies = build_policies(policy, labels)
    dates = {item["id"]: item["date"] for item in policies}
    for event in stance["events"]:
        if event["policy_id"] is not None:
            check(dates.get(event["policy_id"]) == event["date"],
                  f"정책 기조 사건 {event['id']}: 이어진 대책({event['policy_id']})이 없거나 날짜가 다릅니다")
    news = build_news(policy, index, labels["categories"])
    labels["flow_stages"], flows = build_flows(index)
    # 홈 화면은 '흐름 2026.9.21 · 발표 2026.11.20 기준'이라고 적는다. 가장 최근 대책·새 발표의 날짜와 같아야 한다.
    home = find(r'<h2 id="pol-t"[^>]*>정책 브리핑 <span[^>]*>[^<]*</span> <span[^>]*>([^<]+)</span></h2>\s*'
                r"<span[^>]*>흐름 ([\d.]+) · 발표 ([\d.]+) 기준</span>", index, "홈 화면의 정책 브리핑 머리말")
    check((iso_date(home.group(2), "흐름 기준일"), iso_date(home.group(3), "발표 기준일")) == (policies[-1]["date"], news[0]["date"]),
          "홈 화면에 적힌 흐름·발표 기준일이 가장 최근 대책·새 발표의 날짜와 다릅니다")
    return {
        "as_of": as_of,
        "verified_at": as_of,
        "source_note": LEDGER_SOURCE_NOTE,
        "headline": page_text(r"<h1[^>]*>정책 브리핑 <span[^>]*>[^<]*</span></h1>\s*<p[^>]*>([^<]+)</p>", policy, "정책 브리핑 한 줄 요약"),
        "home_headline": html.unescape(home.group(1)).strip(),
        "stance": stance,
        "recent_12m": build_recent(policy, index, stance["events"], as_of),
        "tools": build_tools(policy, index),
        "flows": flows,
        "policies": policies,
        "news": news,
        "labels": labels,
        "notes": build_ledger_notes(policy),
    }


# ── 규제지역 (zone.html · region.html → zones.json, sigungu.json) ──


def sido_shares(states, codes, sido_of):
    """상태 문자열에서 시도별 규제지역 비중을 다시 계산한다."""
    total, size = Counter(), Counter()
    for code, char in zip(codes, states):
        size[sido_of[code]] += 1
        total[sido_of[code]] += SHARE_WEIGHT[char]
    return {name: total[name] / size[name] for name in size}


def build_state_legend(zone):
    """reg·ltp 문자열에 쓰는 상태 문자의 뜻(RN·LN), 칠하는 색(COL·빗금 무늬), 지도 범례."""
    fills = js_at(r"\bvar COL = (?=\{)", zone, "상태별 색(COL)")
    names = {
        "reg": js_at(r"\bvar RN = (?=\{)", zone, "규제지역 상태 이름(RN)"),
        "ltp": js_at(r"\bvar LN = (?=\{)", zone, "토지거래허가 상태 이름(LN)"),
    }
    check(set(fills) == set(names["reg"]) | set(names["ltp"]), "COL 과 RN·LN 의 상태 문자가 다릅니다")
    check(set(names["reg"]) == set(SHARE_WEIGHT), "RN 의 상태 문자와 비중 계산표(SHARE_WEIGHT)가 다릅니다")
    patterns = {name: (base, stripe) for name, base, stripe in re.findall(
        r'<pattern id="(\w+)"[^>]*><rect[^>]*fill="(#[0-9a-f]{6})"></rect><rect[^>]*fill="(#[0-9a-f]{6})"></rect></pattern>', zone)}
    swatch = js_at(r"\bvar SW = (?=')", zone, "범례 견본의 모양(SW)")
    legend, map_legend = {}, {}
    for layer, rows_name in (("reg", "legendReg"), ("ltp", "legendLtp")):
        states = {}
        for char, name in names[layer].items():
            hatch = re.fullmatch(r"url\(#(\w+)\)", fills[char])
            state = {"label": name.removeprefix(" · ")}  # LN 은 ' · 토지거래허가'처럼 뒤에 붙이는 꼴이다
            if layer == "reg":
                state["weight"] = SHARE_WEIGHT[char]
            if hatch:  # 빗금 = 시군구의 일부만 걸린 상태
                check(hatch.group(1) in patterns, f"상태 {char}: 빗금 무늬 {hatch.group(1)} 가 없습니다")
                state.update(partial=True, color=patterns[hatch.group(1)][1], base=patterns[hatch.group(1)][0])
            else:
                check(re.fullmatch(r"#[0-9a-f]{6}", fills[char]), f"상태 {char}: 색을 읽지 못했습니다 ({fills[char]})")
                state.update(partial=False, color=fills[char])
            states[char] = state
        rows = []
        for row in js_at(rf"\bvar {rows_name} = (?=\[)", zone, f"지도 범례({rows_name})", {"SW": swatch}):
            expect_keys(row, ("label", "sw"), f"지도 범례({rows_name})")
            if "repeating-linear-gradient" in row["sw"]:  # 빗금 견본 하나가 '일부만' 상태 전부를 대표한다
                chars = [char for char, state in states.items() if state["partial"]]
            else:
                color = find(r"background: (#[0-9a-f]{6})$", row["sw"], f"범례 '{row['label']}' 의 색").group(1)
                chars = [char for char, state in states.items() if not state["partial"] and state["color"] == color]
            check(chars, f"범례 '{row['label']}' 에 해당하는 상태가 없습니다")
            rows.append({"label": row["label"], "states": chars})
        check(sorted(char for row in rows for char in row["states"]) == sorted(states), f"지도 범례({rows_name})가 상태 문자와 맞지 않습니다")
        for char, state in states.items():
            if not state["label"]:  # LN['0'] 은 빈 문자열이다. 범례의 이름('지정 없음')을 쓴다
                state["label"] = next(row["label"] for row in rows if char in row["states"])
        legend[layer], map_legend[layer] = states, rows
    return legend, map_legend


def build_zone_events(data, legend, sido_of):
    """규제지역 변경 사건. 날짜는 효력이 생긴 날(d)이고 발표일(a)은 announced 로 둔다."""
    codes, events, last_day = data["codes"], [], ""
    for raw in data["ev"]:
        expect_keys(raw, ZONE_EVENT_KEYS, "규제지역 변경(ev)")
        what = f"규제지역 변경 {raw['d']}"
        day, announced = real_date(raw["d"], what), real_date(raw["a"], what)
        check(announced <= day, f"{what}: 발표일이 효력일보다 늦습니다")
        check(day > last_day, f"{what}: 날짜순이 아니거나 같은 날짜가 두 번 있습니다")
        last_day = day
        check(len(raw["r"]) == len(raw["l"]) == len(codes), f"{what}: 상태 문자열의 길이가 시군구 수와 다릅니다")
        check(set(raw["r"]) <= set(legend["reg"]) and set(raw["l"]) <= set(legend["ltp"]), f"{what}: 설명에 없는 상태 문자가 있습니다")
        expect_keys(raw["n"], ("adj", "over", "spec", "ltp"), f"{what} 의 n")
        check(all(isinstance(value, int) for value in raw["n"].values()), f"{what}: 개수가 정수가 아닙니다")
        check(raw["nl"] == sum(char != "0" for char in raw["l"]), f"{what}: nl 이 토지거래허가 시군구 수와 다릅니다")
        check(isinstance(raw["off"], bool), f"{what}: off 가 참·거짓이 아닙니다")
        check(raw["ch"] and all(len(change) == 3 for change in raw["ch"]), f"{what}: 바뀐 것(ch)의 모양이 다릅니다")
        for sign, head, _ in raw["ch"]:
            check(SIGN_WORDS.get(sign, "?") in head, f"{what}: 부호 '{sign}' 와 머리말 '{head}' 가 맞지 않습니다")
        shown = {name: share for name, share in raw["sd"]}
        check(len(shown) == len(raw["sd"]), f"{what}: sd 에 같은 시도가 두 번 있습니다")
        again = {name: round(share, 3) for name, share in sido_shares(raw["r"], codes, sido_of).items() if share}
        check(shown == again, f"{what}: sd 가 상태 문자열로 다시 계산한 시도별 비중과 다릅니다")
        events.append({
            "date": day, "announced": announced, "title": raw["t"], "source": raw["src"],
            "url": http_url(raw["url"], what), "official": raw["off"],
            "counts": {"adj": raw["n"]["adj"], "over": raw["n"]["over"], "spec": raw["n"]["spec"],
                       "ltp": raw["n"]["ltp"], "ltp_sigungu": raw["nl"]},
            "reg": raw["r"], "ltp": raw["l"],
            "changes": [{"sign": sign, "head": head, "body": body} for sign, head, body in raw["ch"]],
            "sido": raw["sd"],
        })
    check(events, "규제지역 변경 사건이 없습니다")
    return events


def build_history(data, events):
    """시군구별 지정·해제 이력."""
    codes, days = data["codes"], {event["date"] for event in events}
    history = {}
    for code, rows in data["hist"].items():
        what = f"시군구 {code} 의 이력"
        check(code in data["names"], f"{what}: 시군구 목록에 없는 코드입니다")
        check(rows and all(len(row) == 3 for row in rows), f"{what}: 모양이 다릅니다")
        row_days = [real_date(row[0], what) for row in rows]
        check(row_days == sorted(row_days) and set(row_days) <= days, f"{what}: 날짜순이 아니거나 변경 사건에 없는 날짜입니다")
        history[code] = [{"date": day, "zone": zone, "action": action} for day, zone, action in rows]
    ever = {code for event in events for code, reg, ltp in zip(codes, event["reg"], event["ltp"]) if reg != "0" or ltp != "0"}
    check(ever == set(history), "이력이 있는 시군구와 한 번이라도 지정된 시군구가 다릅니다")
    return history


def build_shares(region, events, codes, sido_of):
    """시도별 규제지역 비중(월말 기준). region.html 의 값이 변경 사건으로 다시 계산한 값과 같은지 본다."""
    data = json_at(r"this\.D = (?=\{)", region, "지역 자료(region.html this.D)")
    expect_keys(data, ("order", "d", "x"), "지역 자료(region.html this.D)")
    order = data["order"]
    check(len(order) == len(set(order)) and set(order) == set(sido_of.values()) == set(data["d"]),
          "region.html 의 시도 목록이 zone.html 의 시군구 이름과 다릅니다")
    months = int(find(r"\bN = (\d+)\b", region, "월 수(N)").group(1))
    first_year = int(find(r"function ym\(i\) \{ var m = i % 12 \+ 1; return \((\d{4}) \+ Math\.floor\(i / 12\)\)", region, "첫 해(ym)").group(1))
    periods = [f"{first_year + number // 12}-{number % 12 + 1:02d}" for number in range(months)]
    series = {}
    for name in order:
        expect_keys(data["d"][name], ("sale", "jeonse", "rent", "reg"), f"region.html 의 {name}")
        values = data["d"][name]["reg"]
        check(len(values) == months and all(isinstance(value, (int, float)) and 0 <= value <= 1 for value in values),
              f"{name}: 규제지역 비중이 {months}개월의 0~1 값이 아닙니다")
        series[name] = values
    for number, period in enumerate(periods):
        month_end = f"{period}-{monthrange(int(period[:4]), int(period[5:]))[1]:02d}"
        past = [event for event in events if event["date"] <= month_end]
        again = sido_shares(past[-1]["reg"], codes, sido_of) if past else dict.fromkeys(order, 0)
        for name in order:
            check(abs(series[name][number] - again[name]) < 0.0001,
                  f"{name} {period}: 규제지역 비중({series[name][number]})이 변경 사건으로 다시 계산한 값({again[name]:.4f})과 다릅니다")
    return periods, series


def build_sigungu(zone, data, sido_count):
    """지도의 시군구 도형과 시도 경계선."""
    svg = find(r'(?s)<svg viewBox="\{\{vb\}\}"[^>]*>(.*?)</svg>', zone, "규제지역 지도(svg)").group(1)
    shapes = re.findall(r'<path d="([^"]+)" fill="\{\{rf\.c(\d{5})\}\}" onClick="\{\{rk\.c\2\}\}"[^>]*><title>([^<]+)</title></path>', svg)
    outlines = re.findall(r'<path d="([^"]+)" fill="none" stroke="#[0-9a-f]{6}"[^>]*></path>', svg)
    check(len(shapes) + len(outlines) == svg.count("<path "), "지도에 읽지 못한 도형이 있습니다")
    check([code for _, code, _ in shapes] == data["codes"], "지도 도형의 시군구 코드가 codes 와 다릅니다 (수 또는 순서)")
    check(all(html.unescape(name) == data["names"][code] for _, code, name in shapes), "지도 도형의 이름이 names 와 다릅니다")
    check(len(outlines) == sido_count, f"시도 경계선이 {sido_count}개가 아닙니다 ({len(outlines)}개)")
    for d in [d for d, _, _ in shapes] + outlines:
        check(PATH_D.fullmatch(d), f"도형이 'M … l … z' 꼴이 아닙니다 ({d[:40]})")
        check(all(len(re.findall(r"-?\d+", part)) % 2 == 0 for part in d.split("M")[1:]), f"도형의 좌표가 짝이 맞지 않습니다 ({d[:40]})")
    for name in ("vbAll", "vbCap"):
        check(re.fullmatch(r"-?\d+ -?\d+ \d+ \d+", data[name]), f"{name}: viewBox 모양이 아닙니다 ({data[name]})")
    find(r"경계는 통계청 2018년 시군구입니다", zone, "지도 경계의 출처")  # source 문장의 근거가 화면에 있는지 본다
    return {
        "source": SIGUNGU_SOURCE,
        "viewBox": {"all": data["vbAll"], "capital": data["vbCap"]},
        "shapes": [{"code": code, "name": data["names"][code], "d": d} for d, code, _ in shapes],
        "outlines": outlines,
    }


def build_zones():
    zone, region = read("zone.html"), read("region.html")
    verified_at = basis_date({"zone.html": zone, "region.html": region})
    data = json_at(r"this\.D = (?=\{)", zone, "규제지역 자료(zone.html this.D)")
    expect_keys(data, ("codes", "names", "ev", "hist", "xs", "vbAll", "vbCap"), "규제지역 자료(zone.html this.D)")
    codes, names = data["codes"], data["names"]
    check(len(codes) == len(set(codes)) and all(re.fullmatch(r"\d{5}", code) for code in codes), "codes 가 겹치거나 5자리 숫자가 아닙니다")
    check(list(names) == codes and all(re.fullmatch(r"\S+ \S+", name) for name in names.values()),
          "names 가 codes 와 순서가 다르거나 '시도 시군구' 꼴이 아닙니다")
    sido_of = {code: name.split(" ")[0] for code, name in names.items()}

    legend, map_legend = build_state_legend(zone)
    events = build_zone_events(data, legend, sido_of)
    periods, series = build_shares(region, events, codes, sido_of)
    limits = re.findall(r"<p[^>]*>([^<]+)</p>", find(r"(?s)<h2[^>]*>자료와 한계</h2>(.*?)</div>", zone, "자료와 한계").group(1))
    check(limits, "'자료와 한계'의 문장을 찾지 못했습니다")
    source_labels = find(r"chkLabel: ev\.off \? '([^']+)' : '([^']+)'", zone, "근거의 구분 이름")
    zones = {
        "as_of": events[-1]["date"],
        "verified_at": verified_at,
        "source_note": ZONES_SOURCE_NOTE,
        "basis": {
            "date": page_text(r"<p[^>]*>[^<]*?(날짜는 효력이 생긴 날 기준[^<]*)</p>", zone, "날짜 기준"),
            "counts": page_text(r"<p[^>]*>(발표 표기 기준[^<.]*\.)", zone, "개수 기준"),
            "partial": page_text(r"<p[^>]*>[^<]*?(빗금은 [^<]*)</p>", zone, "일부 지정의 설명"),
            "shares": page_text(r"<p[^>]*>(시도 안 시군구 가운데 규제지역[^<]*)</p>", zone, "시도별 비중의 설명"),
        },
        "codes": codes,
        "names": names,
        "events": events,
        "history": build_history(data, events),
        "shares": {"periods": periods, "series": series},
        "state_legend": legend,
        "map_legend": map_legend,
        "change_signs": dict(SIGN_WORDS),
        "source_labels": {"official": source_labels.group(1), "press": source_labels.group(2)},
        "notes": [html.unescape(text).strip() for text in limits],
    }
    return zones, build_sigungu(zone, data, len(set(sido_of.values())))


# ── 파일 쓰기 ──


def dump(value, indent=0, width=120):
    """JSON 문자열로 바꾼다. 한 줄에 들어가는 배열·객체와 숫자·짧은 코드만 든 배열은 한 줄로 쓰고, 나머지는 줄을 나눈다."""
    flat = json.dumps(value, ensure_ascii=False)
    if not isinstance(value, (dict, list)) or not value:
        return flat
    packed = isinstance(value, list) and all(
        item is None or isinstance(item, (int, float)) or (isinstance(item, str) and len(item) <= 8) for item in value)
    if packed or indent + len(flat) <= width:
        return flat
    pad, inner = " " * indent, " " * (indent + 2)
    if isinstance(value, dict):
        rows = [f"{inner}{json.dumps(key, ensure_ascii=False)}: {dump(item, indent + 2, width)}" for key, item in value.items()]
        return "{\n" + ",\n".join(rows) + "\n" + pad + "}"
    return "[\n" + ",\n".join(inner + dump(item, indent + 2, width) for item in value) + "\n" + pad + "]"


def sigungu_text(value):
    """지도 도형은 한 줄에 하나씩, 공백 없이 쓴다 (도형 문자열이 길다)."""
    def compact(item):
        return json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    head = compact({"source": value["source"], "viewBox": value["viewBox"]})[:-1]
    return (head + ',"shapes":[\n' + ",\n".join(map(compact, value["shapes"]))
            + '\n],"outlines":[\n' + ",\n".join(map(compact, value["outlines"])) + "\n]}")


def build_all():
    """세 파일의 내용을 만든다. 하나라도 맞지 않으면 예외가 나고, 그때는 아무 파일도 쓰지 않는다."""
    ledger = build_ledger()
    zones, sigungu = build_zones()
    return {LEDGER: ledger, ZONES: zones, SIGUNGU: sigungu}


def main():
    parser = argparse.ArgumentParser(description="5주차 프로토타입(w5-prototype)의 자료를 데이터 파일로 옮긴다.")
    parser.add_argument("--check", action="store_true", help="파일을 쓰지 않고, 저장소의 파일이 프로토타입과 같은지만 본다")
    args = parser.parse_args()
    outputs = []
    for path, value in build_all().items():
        name = path.relative_to(ROOT).as_posix()
        text = (sigungu_text(value) if path == SIGUNGU else dump(value)) + "\n"
        check(json.loads(text) == value, f"{name}: 쓴 글을 다시 읽으니 값이 달라집니다")
        outputs.append((path, name, value, text))
    if args.check:
        stale = [name for path, name, value, _ in outputs
                 if not path.is_file() or json.loads(path.read_text(encoding="utf-8")) != value]
        if stale:
            raise SystemExit(f"프로토타입과 다른 파일: {', '.join(stale)}. python scripts/extract_w5_data.py 로 다시 만드세요.")
        print("세 파일이 프로토타입과 같습니다.")
        return
    for path, name, _, text in outputs:  # 세 파일을 모두 만들고 확인한 뒤에 쓴다
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        print(f"{name}: {len(text.encode('utf-8')):,} bytes")


if __name__ == "__main__":
    main()
