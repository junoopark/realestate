"""정책 원장(/policies/ledger)과 규제지역(/zones): 프로토타입에서 옮긴 자료가 서로 맞는지, 주소가 답하는지 본다.

두 JSON(backend/data/policy-ledger.json · zones.json)과 지도 도형(web/src/data/sigungu.json)은
scripts/extract_w5_data.py 가 w5-prototype 의 HTML 에서 옮긴 것이다. 여기서는 옮긴 뒤의 파일만 보고도
알 수 있는 것(지수와 사건, 상태 문자열과 시군구, 비중과 사건이 서로 맞는지)을 확인한다.
"""

import json
import re
import types
from calendar import monthrange
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services.content_store import get_content, read_seed
from app.services.regions import SIDO

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "extract_w5_data.py"
PROTOTYPE = ROOT / "w5-prototype"
needs_prototype = pytest.mark.skipif(not (PROTOTYPE / "zone.html").is_file(), reason="프로토타입 원본(w5-prototype)이 있어야 다시 만들어 볼 수 있다")


def is_date(value):
    """'YYYY-MM-DD' 꼴이고 달력에 있는 날짜인가."""
    return isinstance(value, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)) and bool(date.fromisoformat(value))


def is_link(value):
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def sido_shares(zones, states):
    """상태 문자열에서 시도별 규제지역 비중을 다시 계산한다 (state_legend 의 weight: 일부 지정은 0.5)."""
    weight = {char: state["weight"] for char, state in zones["state_legend"]["reg"].items()}
    total, size = Counter(), Counter()
    for code, char in zip(zones["codes"], states):
        sido = zones["names"][code].split(" ")[0]
        size[sido] += 1
        total[sido] += weight[char]
    return {sido: total[sido] / size[sido] for sido in size}


def load_extractor():
    """스크립트를 모듈로 읽는다 (scripts/ 는 패키지가 아니고, 실행해도 __main__ 이 아니라 파일을 쓰지 않는다)."""
    module = types.ModuleType("extract_w5_data")
    module.__file__ = str(SCRIPT)
    exec(compile(SCRIPT.read_text(encoding="utf-8"), str(SCRIPT), "exec"), module.__dict__)
    return module


@pytest.fixture(scope="module")
def ledger():
    return read_seed("policy-ledger")


@pytest.fixture(scope="module")
def zones():
    return read_seed("zones")


# ── 정책 원장 ──


def test_stance_points_are_the_counted_events_stacked_up(ledger):
    stance = ledger["stance"]
    points, events = stance["points"], stance["events"]
    assert points[0] == {"date": "2016-01-01", "value": 50}
    counted = [event for event in events if event["counted"]]
    assert [(point["date"], point["value"]) for point in points[1:]] == [(event["date"], event["after"]) for event in counted]
    assert [event["date"] for event in events] == sorted(event["date"] for event in events)
    level = points[0]["value"]
    for event in events:  # 사건의 delta 를 차례로 더하면 그 사건 뒤의 지수(after)가 된다
        assert is_date(event["date"]) and event["id"] == "e" + event["date"].replace("-", "")
        assert event["counted"] == (event["delta"] != 0) and event["delta"] % 5 == 0
        assert (event["delta"] > 0) - (event["delta"] < 0) == {"tight": 1, "ease": -1}.get(event["kind"], 0)
        assert event["kind"] == event["chips"][0]["kind"]
        level += event["delta"]
        assert event["after"] == level
        assert is_link(event["url"]) and event["title"] and event["summary"] and event["org"]
    assert level == points[-1]["value"] == stance["now"] == 130
    assert stance["now"] == max(point["value"] for point in points)  # summary: '2016년 이후 가장 강화된 수준'
    assert stance["scale"]["min"] <= min(point["value"] for point in points) and stance["now"] <= stance["scale"]["max"]


def test_stance_events_point_to_existing_policies(ledger):
    dates = {policy["id"]: policy["date"] for policy in ledger["policies"]}
    linked = [event for event in ledger["stance"]["events"] if event["policy_id"] is not None]
    assert linked and all(dates.get(event["policy_id"]) == event["date"] for event in linked)
    assert len({event["policy_id"] for event in linked}) == len(linked)


def test_every_policy_has_a_source_link_and_a_real_date(ledger):
    policies, labels = ledger["policies"], ledger["labels"]
    assert policies and len({policy["id"] for policy in policies}) == len(policies)
    assert [policy["date"] for policy in policies] == sorted(policy["date"] for policy in policies)
    for policy in policies:
        assert is_date(policy["date"]) and policy["date"] <= ledger["as_of"]
        assert policy["sources"] and all(is_link(source["url"]) and source["title"] and source["org"] for source in policy["sources"])
        for field in ("short", "name", "agency", "kind", "direction", "status", "summary", "change", "timing", "reading",
                      "commentary", "checkpoint", "ask"):
            assert isinstance(policy[field], str) and policy[field], (policy["id"], field)
        assert policy["highlights"] and policy["tools"] and policy["watch"] and isinstance(policy["zone"], bool)
        assert policy["cats"] and set(policy["cats"]) <= set(labels["categories"])
        assert list(policy["audience"]) == list(labels["audience"]) and all(policy["audience"].values())
        assert len(policy["review"]) == 3
        assert all(row["grade"] in ("높음", "보통", "낮음") and row["name"] and row["question"] and row["why"] for row in policy["review"])
        assert all(re.fullmatch(r"\d{4}-\d{2}", month) and (value is None or value > 0) for month, value in policy["market"])
    fields = set(policies[0])
    assert all(set(tab["fields"]) <= fields for tab in labels["tabs"])  # 탭이 가리키는 항목이 대책에 있다


def test_news_flows_and_tools_keep_the_contract_shape(ledger):
    assert is_date(ledger["as_of"]) and is_date(ledger["verified_at"]) and ledger["source_note"]
    news = ledger["news"]
    assert news and len({item["id"] for item in news}) == len(news)
    assert [item["date"] for item in news] == sorted((item["date"] for item in news), reverse=True)  # 최근 것부터
    for item in news:
        assert is_date(item["date"]) and item["date"] <= ledger["as_of"] and is_link(item["url"])
        assert item["cat"] in ledger["labels"]["categories"]
        assert all(item[field] for field in ("title", "line", "body", "status", "who", "when", "agency", "checkpoint"))
    for flow in ledger["flows"]:
        assert flow["cat"] in ledger["labels"]["categories"] and flow["now"] and flow["check"]
        assert [step["stage"] for step in flow["steps"]] == ledger["labels"]["flow_stages"] == ["이전", "전환점", "지금"]
        assert all(step["date"] and step["title"] and step["sub"] for step in flow["steps"])
    assert ledger["tools"] and all(set(tool) == {"name", "state", "kind"} for tool in ledger["tools"])
    # 최근 12개월 대책 수는 기조 사건을 세어도 같다
    since = f"{int(ledger['as_of'][:4]) - 1}{ledger['as_of'][4:]}"
    seen = Counter(chip["kind"] for event in ledger["stance"]["events"] if since < event["date"] <= ledger["as_of"] for chip in event["chips"])
    assert ledger["recent_12m"] == {kind: seen[kind] for kind in ("tight", "ease", "supply")}


# ── 규제지역 ──


def test_zone_events_give_one_state_per_sigungu(zones):
    codes, legend, events = zones["codes"], zones["state_legend"], zones["events"]
    assert len(codes) == len(set(codes)) == 250 and list(zones["names"]) == codes
    assert len(events) == 24
    assert [event["date"] for event in events] == sorted({event["date"] for event in events})  # 날짜순, 겹치지 않음
    assert zones["as_of"] == events[-1]["date"] and is_date(zones["verified_at"])
    for event in events:
        assert is_date(event["date"]) and is_date(event["announced"]) and event["announced"] <= event["date"]
        assert len(event["reg"]) == len(event["ltp"]) == len(codes)
        assert set(event["reg"]) <= set(legend["reg"]) and set(event["ltp"]) <= set(legend["ltp"])
        assert is_link(event["url"]) and isinstance(event["official"], bool) and event["title"] and event["source"]
        assert set(event["counts"]) == {"adj", "over", "spec", "ltp", "ltp_sigungu"}
        assert event["counts"]["ltp_sigungu"] == sum(char != "0" for char in event["ltp"])
        assert event["changes"] and all(zones["change_signs"][change["sign"]] in change["head"] and change["body"] for change in event["changes"])
        # sido: 그날의 시도별 비중. 상태 문자열로 다시 계산해도 같다 (0 인 시도는 적지 않는다)
        assert {name: share for name, share in event["sido"]} == {name: round(share, 3) for name, share in sido_shares(zones, event["reg"]).items() if share}
    assert set(legend["reg"]) == set("0123abBc") and set(legend["ltp"]) == set("0fp")
    for layer in ("reg", "ltp"):  # 지도 범례는 모든 상태 문자를 한 번씩 덮는다
        assert sorted(char for row in zones["map_legend"][layer] for char in row["states"]) == sorted(legend[layer])
        assert all(state["label"] and re.fullmatch(r"#[0-9a-f]{6}", state["color"]) for state in legend[layer].values())


def test_zone_shares_cover_17_sido_and_match_the_events(zones):
    periods, series = zones["shares"]["periods"], zones["shares"]["series"]
    assert list(series) == SIDO  # 17개 시도, 대시보드와 같은 이름과 순서
    assert len(periods) == 130 and periods[0] == "2016-01" and periods[-1] == "2026-10" and periods == sorted(set(periods))
    assert all(len(values) == len(periods) for values in series.values())
    assert all(0 <= value <= 1 for values in series.values() for value in values)
    for number, period in enumerate(periods):  # 그 달 말일까지의 마지막 변경으로 다시 계산한 비중과 같다
        month_end = f"{period}-{monthrange(int(period[:4]), int(period[5:]))[1]:02d}"
        past = [event for event in zones["events"] if event["date"] <= month_end]
        again = sido_shares(zones, past[-1]["reg"]) if past else dict.fromkeys(SIDO, 0)
        assert all(abs(series[name][number] - again[name]) < 0.0001 for name in SIDO), period


def test_zone_history_uses_known_codes_and_event_dates(zones):
    codes, history = set(zones["codes"]), zones["history"]
    days = {event["date"] for event in zones["events"]}
    assert set(history) <= codes
    for rows in history.values():
        assert rows and all(row["date"] in days and row["zone"] and row["action"] for row in rows)
        assert [row["date"] for row in rows] == sorted(row["date"] for row in rows)
    ever = {code for event in zones["events"] for code, reg, ltp in zip(zones["codes"], event["reg"], event["ltp"]) if reg != "0" or ltp != "0"}
    assert ever == set(history)  # 한 번이라도 지정된 시군구에는 이력이 있고, 이력이 있는 시군구는 지정된 적이 있다


def test_sigungu_shapes_line_up_with_zone_codes(zones):
    sigungu = json.loads((ROOT / "web" / "src" / "data" / "sigungu.json").read_text(encoding="utf-8"))
    assert [shape["code"] for shape in sigungu["shapes"]] == zones["codes"]  # reg·ltp 의 i 번째 글자 = i 번째 도형
    assert all(shape["name"] == zones["names"][shape["code"]] and shape["d"].startswith("M") for shape in sigungu["shapes"])
    assert set(sigungu["viewBox"]) == {"all", "capital"} and "2018" in sigungu["source"]
    assert len(sigungu["outlines"]) == len(SIDO)


# ── 만드는 스크립트 ──


@needs_prototype
def test_data_files_are_exactly_what_the_extractor_makes():
    built = load_extractor().build_all()
    assert [path.name for path in built] == ["policy-ledger.json", "zones.json", "sigungu.json"]
    for path, value in built.items():
        assert json.loads(path.read_text(encoding="utf-8")) == value, path.name


@needs_prototype
@pytest.mark.parametrize("page,before,after", [
    ("policy.html", "this.EV = ", "this.EVENTS = "),                              # 찾는 값이 없다
    ("policy.html", "정책 기조 125 → 130 (규칙 1개 강화)", "정책 기조 125 → 135 (규칙 1개 강화)"),  # 지수가 맞지 않는다
    ("policy.html", "kind: 'tight', dir: '강화', name: '10·15", "kind: 'tight', memo: '', dir: '강화', name: '10·15"),  # 모르는 항목
    ("policy.html", "date: '2025.10.15'", "date: '2025.10.32'"),                  # 달력에 없는 날짜
    ("index.html", "{ name: '세제', state: '완화 후 유지'", "{ name: '세제', state: '강화'"),  # 두 화면의 값이 다르다
    ("zone.html", '<title>서울 종로구</title>', '<title>서울 종로</title>'),            # 도형과 이름이 맞지 않는다
    ("region.html", "N = 130,", "N = 129,"),                                      # 월 수가 맞지 않는다
])
def test_extractor_stops_instead_of_writing_partial_data(monkeypatch, page, before, after):
    extractor = load_extractor()
    original = extractor.read

    def changed(name):
        text = original(name)
        if name != page:
            return text
        assert text.count(before) == 1  # 시험이 고치려는 곳이 원본에 있다
        return text.replace(before, after)

    monkeypatch.setattr(extractor, "read", changed)
    with pytest.raises(extractor.ExtractError):
        extractor.build_all()


# ── 주소 ──


def test_seeds_are_loaded_into_storage(local_database):
    for key in ("policy-ledger", "zones"):
        assert read_seed(key) and get_content(key) == read_seed(key)


def test_ledger_and_zones_endpoints(local_database):
    from app.main import app
    with TestClient(app) as client:
        response = client.get("/policies/ledger")
        assert response.status_code == 200
        body = response.json()
        assert {"as_of", "stance", "tools", "flows", "policies", "news", "storage"} <= set(body)
        assert {"now", "label", "base_note", "points", "events"} <= set(body["stance"]) and body["stance"]["now"] == 130
        assert {"id", "date", "title", "summary", "change", "kind", "delta", "after", "counted", "url", "org", "policy_id"} <= set(body["stance"]["events"][0])
        assert {"id", "short", "date", "kind", "direction", "name", "agency", "tools", "cats", "status", "zone", "summary", "highlights",
                "change", "timing", "reading", "audience", "relation", "commentary", "checkpoint", "watch", "review", "sources", "ask"} <= set(body["policies"][0])
        assert {"id", "date", "cat", "title", "line", "status", "who", "when", "url"} <= set(body["news"][0])
        assert body["storage"]["available"] is True and body["storage"]["type"] == "sqlite"
        assert {key: value for key, value in body.items() if key != "storage"} == read_seed("policy-ledger")
        assert client.get("/api/policies/ledger").json() == body  # '/api' 를 붙여도 같은 답

        response = client.get("/zones")
        assert response.status_code == 200
        body = response.json()
        assert {"as_of", "codes", "names", "events", "history", "shares", "state_legend", "notes", "storage"} <= set(body)
        assert {"date", "announced", "title", "source", "url", "official", "counts", "reg", "ltp", "changes", "sido"} <= set(body["events"][0])
        assert set(body["shares"]) == {"periods", "series"} and len(body["events"]) == 24
        assert {key: value for key, value in body.items() if key != "storage"} == read_seed("zones")
        assert client.get("/api/zones").json() == body

        paths = client.get("/api/openapi.json").json()["paths"]
        assert paths["/policies/ledger"]["get"]["summary"] and paths["/zones"]["get"]["summary"]
        assert client.get("/policies/history").status_code == 200  # 이웃한 기존 주소는 그대로다


def test_endpoints_fall_back_to_reviewed_files_when_storage_fails(local_database, monkeypatch):
    from app.main import app
    from app.routers import qualitative

    def unavailable(*args):
        raise RuntimeError("postgres://private-user:secret@private-host/db")

    with TestClient(app) as client:
        monkeypatch.setattr(qualitative, "get_content", unavailable)
        for path, key in (("/policies/ledger", "policies"), ("/zones", "events")):
            response = client.get(path)
            assert response.status_code == 200 and response.json()[key]
            assert response.json()["storage"]["available"] is False
            assert "secret" not in response.text
        monkeypatch.setattr(qualitative, "read_seed", lambda key: None)
        assert client.get("/policies/ledger").status_code == 503
        assert client.get("/zones").status_code == 503


def test_policy_responses_are_cached_only_when_storage_answers(local_database, monkeypatch):
    """정책 목록·연표는 정상 응답만 CDN 에 보관한다. 저장소 대신 검토 파일로 답한 응답은 보관하지 않는다."""
    from app.main import app
    from app.routers import qualitative
    from app.services import http_cache

    with TestClient(app) as client:
        for path in ("/policies", "/policies/history"):
            response = client.get(path)
            assert response.status_code == 200 and response.json()["storage"]["available"] is True
            assert response.headers["cache-control"] == http_cache.BROWSER
            assert response.headers["cdn-cache-control"] == http_cache.CDN

        # 저장소는 답했지만 자동 요약을 합치지 못하면 검토 자료만 보이므로 보관하지 않는다
        monkeypatch.setattr(qualitative, "merge_briefs", lambda content: (_ for _ in ()).throw(RuntimeError("db")))
        response = client.get("/policies")
        assert response.json()["storage"]["available"] is False
        assert response.headers["cdn-cache-control"] == "no-store"

        monkeypatch.setattr(qualitative, "get_content", lambda *args: (_ for _ in ()).throw(RuntimeError("db")))
        for path in ("/policies", "/policies/history"):
            response = client.get(path)
            assert response.status_code == 200 and response.json()["storage"]["available"] is False
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["cdn-cache-control"] == "no-store"
