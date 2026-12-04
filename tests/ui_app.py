"""통합 화면(web/)의 브라우저 확인. 기본 흐름(시나리오 순서)과 예외 흐름(서버 장애 · 자료 없음 · AI 문장 대체)을 실제 화면에서 본다.

먼저 서버와 화면을 띄운다 (web/README.md):
    backend:  uvicorn app.main:app --port 8000
    web:      npm run dev            (http://127.0.0.1:5173)
그다음:   python tests/ui_app.py                       (다른 주소를 보려면: python tests/ui_app.py https://www.khmi.kr)

playwright 와 로컬 Edge 가 필요하다(개인 브라우저 프로필은 쓰지 않는다). 캡처는 저장소에 올리지 않는 tmp/ui 에 남는다.
예외 흐름은 브라우저에서 해당 요청만 가로채 실패시키는 방식이라, 서버를 실제로 끄지 않는다.
"""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("KHMI_UI_BASE", "http://127.0.0.1:5173")).rstrip("/")
OUT = Path(__file__).resolve().parents[1] / "tmp" / "ui"
ROUTES = ["/", "/region", "/region/compare", "/region/report", "/forecast", "/signals", "/policy", "/policy/news", "/policy/history", "/policy/zones",
          "/dashboard", "/dashboard/rental", "/ask", "/about", "/learn", "/usage"]
SLOW = 40_000   # 지표 묶음을 처음 받을 때는 오래 걸릴 수 있다


def no_overflow(page):
    extra = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert extra <= 0, f"가로로 {extra}px 넘칩니다: {page.url}"


def basic_flow(page):
    """기본 흐름: 홈에서 시나리오를 고르고 안내 줄을 따라간다."""
    page.goto(BASE + "/")
    expect(page.locator(".scenario")).to_have_count(4)
    page.locator(".scenario").first.get_by_role("button", name=re.compile("이 순서로 보기")).click()
    expect(page).to_have_url(re.compile(r"/signals$"))
    guide = page.locator(".guide")
    expect(guide).to_contain_text("정책 담당자 시나리오")
    expect(guide.locator("a[aria-current='step']")).to_have_text(re.compile("시장 특이점"))
    expect(page.locator(".heat-cell").first).to_be_visible(timeout=SLOW)
    flagged = page.locator(".heat-cell.is-flag").first
    flagged.click()
    expect(page.locator(".signal-item.is-on")).to_have_count(1)
    guide.get_by_role("link", name=re.compile("정책 점검")).click()
    expect(page).to_have_url(re.compile(r"/policy$"))
    expect(guide.locator("a[aria-current='step']")).to_have_text(re.compile("정책 점검"))
    expect(page.locator(".policy-pick").first).to_be_visible(timeout=SLOW)
    page.locator(".policy-pick", has_text="10·15 주택시장 안정화 대책").click()
    expect(page.locator("#detail-title")).to_have_text("10·15 주택시장 안정화 대책")
    expect(page.locator(".ai-box .sentences li").first).to_be_visible(timeout=SLOW)      # AI 브리핑 또는 원장 문장
    page.get_by_label("정책 검색").fill("없는낱말zz")
    expect(page.get_by_text("찾는 정책이 없습니다")).to_be_visible()                      # 빈 결과
    page.get_by_label("정책 검색").fill("")
    guide.get_by_role("button", name="안내 끄기").click()
    expect(page.locator(".guide")).to_have_count(0)


def region_flow(page):
    """세종으로 옮기는 사람: 지역 흐름, 전세·월세 비용 계산, 보고서."""
    page.goto(BASE + "/region?region=세종")
    expect(page.locator("#brief-title")).to_contain_text("세종", timeout=SLOW)
    expect(page.locator("#table-title + p + div table tbody tr, section[aria-labelledby='table-title'] tbody tr")).to_have_count(8)
    expect(page.locator(".sentences li").first).to_be_visible(timeout=SLOW)
    cost = page.locator("#cost")
    expect(cost.locator(".tile-value").first).to_be_visible(timeout=SLOW)
    before = cost.locator(".tile-value").nth(1).inner_text()
    cost.get_by_label("가진 돈 (만 원)").fill("30000")
    assert cost.locator(".tile-value").nth(1).inner_text() != before                      # 전세 대출 이자가 다시 계산된다
    page.goto(BASE + "/region/report?region=세종")
    for title in ("1. 지역 상황", "2. 정책 현황", "3. 주의할 점"):
        expect(page.get_by_role("heading", name=title)).to_be_visible(timeout=SLOW)
    expect(page.get_by_role("button", name="인쇄 · PDF로 저장")).to_be_visible()
    page.goto(BASE + "/region/compare?view=rent")
    rows = page.locator(".compare-table tbody tr")
    expect(rows).to_have_count(17, timeout=SLOW)
    first = rows.first.locator("th").inner_text()
    page.locator(".compare-table thead .sort").first.click()                              # 같은 머리글을 다시 누르면 오름차순
    assert rows.first.locator("th").inner_text() != first
    rows.first.locator("input[type=checkbox]").check()
    expect(page.get_by_role("heading", name="고른 지역 1곳")).to_be_visible()
    page.goto(BASE + "/forecast")
    expect(page.locator("section[aria-labelledby='all-title'] tbody tr")).to_have_count(17, timeout=SLOW)
    expect(page.get_by_text("경보는 예측값이 기준을 넘는지만 본 것입니다")).to_be_visible()   # 경보의 과거 성적을 경보 아래에 둔다


def other_screens(page):
    page.goto(BASE + "/policy/zones")
    expect(page.locator(".zone-shape").first).to_be_visible(timeout=SLOW)
    date = page.locator(".zone-date").inner_text()
    page.get_by_role("button", name="이전 변경일").click()
    assert page.locator(".zone-date").inner_text() != date
    page.goto(BASE + "/dashboard/rental")
    expect(page.locator(".var-card").first).to_be_visible(timeout=SLOW)
    plot = page.locator(".chart-plot").first
    plot.focus()
    page.keyboard.press("ArrowLeft")                                                      # 키보드로 시점을 옮기면 말풍선이 나온다
    expect(page.locator(".tooltip").first).to_be_visible()
    page.goto(BASE + "/policies.html")                                                    # 통합 전의 주소
    expect(page).to_have_url(re.compile(r"/policy/news$"))
    expect(page.locator(".item-card").first).to_be_visible(timeout=SLOW)
    page.goto(BASE + "/ask")
    page.get_by_role("button", name="서울 월세 앞으로 오를까?").click()                    # 전망 질문: 모델을 부르지 않고 예측 모델 결과만
    expect(page.locator(".answer-head .chip", has_text="전망은 예측 모델 결과로만")).to_be_visible(timeout=SLOW)
    expect(page.locator(".answer .source")).not_to_have_count(0)
    page.goto(BASE + "/learn")
    expect(page.locator(".term")).to_have_count(36, timeout=SLOW)
    page.get_by_role("searchbox").fill("LTV")
    expect(page.locator(".term").first).to_contain_text("LTV")


def alternative_flows(context):
    """예외 흐름: 요청 하나를 실패시켜도 나머지는 보이고, 다시 시도할 수 있다."""
    page = context.new_page()
    # 1) 시장 특이점 서버 계산이 실패 → 오류 상자와 '다시 시도'. 다시 시도하면 정상.
    page.route("**/api/ai/signals", lambda route: route.fulfill(status=503, content_type="application/json", body='{"detail": "지표 자료를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요."}'))
    page.goto(BASE + "/signals")
    expect(page.get_by_text("불러오지 못했습니다").first).to_be_visible(timeout=SLOW)
    expect(page.get_by_text("지표 자료를 받지 못했습니다").first).to_be_visible()
    page.unroute("**/api/ai/signals")
    page.get_by_role("button", name="다시 시도").first.click()
    expect(page.locator(".heat-cell").first).to_be_visible(timeout=SLOW)
    page.screenshot(path=str(OUT / "alt-signals-retry.png"))
    # 2) AI 문장만 실패 → 숫자와 표는 그대로, 문장 자리에만 오류.
    page.route("**/api/ai/region/brief**", lambda route: route.abort())
    page.goto(BASE + "/region?region=부산")
    expect(page.locator("section[aria-labelledby='table-title'] tbody tr")).to_have_count(8, timeout=SLOW)
    expect(page.locator("section[aria-labelledby='brief-title']").get_by_text("서버에 연결하지 못했습니다")).to_be_visible(timeout=SLOW)
    page.screenshot(path=str(OUT / "alt-brief-down.png"))
    page.unroute("**/api/ai/region/brief**")
    # 3) AI 가 검사를 통과하지 못해 규칙 문장으로 대신한 경우 → 그 사실을 표시.
    rule = ('{"region":"대구","window_months":3,"period":"2026-10","sentences":[{"text":"대구의 월세통합가격지수는 2026년 10월 기준 100.4입니다.","facts":["F1"]}],'
            '"source":"rule","verified":true,"attempts":2,"model":null,"note":"AI 문장이 검증을 통과하지 못해 규칙으로 만든 문장을 보여 드립니다.",'
            '"problems":["문장 1: 근거로 적은 사실에 없는 숫자(3.5)가 있습니다."],"usage":null,"generated_at":"2026-12-03T00:00:00+00:00"}')
    page.route("**/api/ai/region/brief**", lambda route: route.fulfill(status=200, content_type="application/json", body=rule))
    page.goto(BASE + "/region?region=대구")
    expect(page.get_by_text("규칙으로 만든 문장", exact=True)).to_be_visible(timeout=SLOW)
    expect(page.get_by_text("AI 문장이 검증을 통과하지 못해")).to_be_visible()
    page.unroute("**/api/ai/region/brief**")
    # 4) 자료가 없는 지역(404) → 빈 결과.
    page.route("**/api/ai/region/facts**", lambda route: route.fulfill(status=404, content_type="application/json", body='{"detail": "제주의 월세통합가격지수 자료가 없습니다."}'))
    page.goto(BASE + "/region?region=제주")
    expect(page.get_by_text("보여 드릴 자료가 없습니다").first).to_be_visible(timeout=SLOW)
    page.unroute("**/api/ai/region/facts**")
    # 5) 지표 서버에 닿지 않음 → 받아 둔 자료로 그리고 그 사실을 알린다.
    page.goto(BASE + "/dashboard")
    expect(page.locator(".var-headline").first).to_be_visible(timeout=SLOW)               # 한 번 받아 브라우저에 보관
    page.route("**/api/indicators/bundle**", lambda route: route.abort())
    page.reload()
    expect(page.get_by_text("받아 둔 자료를 보여 드립니다")).to_be_visible(timeout=SLOW)
    expect(page.locator(".var-headline").first).to_be_visible()
    page.screenshot(path=str(OUT / "alt-stale-bundle.png"))
    page.unroute("**/api/indicators/bundle**")
    # 6) 챗봇 요청 한도(429) → 다시 질문 안내.
    page.route("**/api/ai/ask", lambda route: route.fulfill(status=429, content_type="application/json", body='{"detail": "질문이 짧은 시간에 많이 들어왔습니다. 1분쯤 뒤에 다시 질문해 주세요."}'))
    page.goto(BASE + "/ask")
    page.locator("#question").fill("8·13 대책 내용이 뭐야?")
    page.get_by_role("button", name="보내기").click()
    expect(page.get_by_text("질문이 짧은 시간에 많이 들어왔습니다")).to_be_visible(timeout=SLOW)
    expect(page.get_by_role("button", name="다시 질문")).to_be_visible()
    page.close()


def responsive(browser):
    """휴대전화 폭에서 모든 화면이 가로로 넘치지 않고, 메뉴가 열리고 닫힌다. 다크 모드는 다시 열어도 유지된다."""
    context = browser.new_context(viewport={"width": 390, "height": 800}, color_scheme="light")
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(f"{page.url}: {exc}"))
    for route in ROUTES:
        page.goto(BASE + route, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        no_overflow(page)
    page.goto(BASE + "/")
    toggle = page.get_by_role("button", name="메뉴 열기")
    toggle.click()
    expect(page.locator("#site-nav")).to_be_visible()
    page.locator("#site-nav").get_by_role("link", name="지역 비교").click()
    expect(page).to_have_url(re.compile(r"/region/compare"))
    expect(page.locator("#site-nav")).to_be_hidden()                                      # 화면을 옮기면 메뉴가 닫힌다
    page.get_by_role("button", name="다크 모드로 바꾸기").click()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.screenshot(path=str(OUT / "mobile-dark-compare.png"))
    assert not errors, errors
    context.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, color_scheme="light")
        context.set_default_timeout(15_000)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(f"{page.url}: {exc}"))
        steps = [("기본 흐름 (정책 담당자 시나리오)", lambda: basic_flow(page)), ("지역 흐름 (세종 · 보고서 · 비교 · 예측)", lambda: region_flow(page)),
                 ("그 밖의 화면", lambda: other_screens(page)), ("예외 흐름", lambda: alternative_flows(context)), ("반응형과 테마", lambda: responsive(browser))]
        failed = 0
        for name, run in steps:
            try:
                run()
                print(f"통과  {name}")
            except Exception as exc:   # 한 단계가 실패해도 나머지를 계속 본다
                failed += 1
                page.screenshot(path=str(OUT / f"failed-{steps.index((name, run))}.png"))
                print(f"실패  {name}\n      {str(exc).splitlines()[0][:300]}")
        if errors:
            failed += 1
            print("화면 오류:", *errors[:5], sep="\n  ")
        browser.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
