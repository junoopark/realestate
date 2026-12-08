"""통합 화면(web/)의 브라우저 확인. 기본 흐름(홈 Overview 와 메뉴 네 개)과 예외 흐름(서버 장애 · 자료 없음 · AI 문장 대체)을 실제 화면에서 본다.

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
ROUTES = ["/", "/region", "/region/compare", "/region/report", "/forecast", "/forecast?h=6", "/signals", "/policy", "/policy/news", "/policy/history", "/policy/zones",
          "/dashboard", "/dashboard/rental", "/ask", "/about", "/about/notes", "/learn", "/usage"]
SLOW = 40_000   # 지표 묶음을 처음 받을 때는 오래 걸릴 수 있다


def no_overflow(page):
    extra = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert extra <= 0, f"가로로 {extra}px 넘칩니다: {page.url}"


def basic_flow(page):
    """기본 흐름: 홈의 Overview 에서 지역·기간을 골라 동향과 전망을 보고, 메뉴로 시장 특이점과 정책 화면에 간다.

    사용자 유형(정책 담당자 등)은 화면에 드러내지 않는다. 기능은 기존 메뉴 네 개 아래에 있다.
    """
    page.goto(BASE + "/")
    expect(page.locator("#site-nav .nav-top")).to_have_text(["Home", "부동산 데이터", "부동산 정책", "About"])
    for who in ("정책 담당자", "기관 투자자", "월세 투자자", "이사를 앞둔"):
        expect(page.get_by_text(who)).to_have_count(0)
    overview = page.locator("section[aria-labelledby='outlook-title']")
    expect(overview.locator(".ol-title")).to_have_text("서울 월세 · 최근 3개월 동향 및 전망")
    expect(overview.locator(".ol-verdict strong").first).to_be_visible(timeout=SLOW)      # 동향 평가 (코드가 계산)
    expect(overview.locator(".ol-verdict strong").nth(1)).to_be_visible(timeout=SLOW)     # 예측 (예측 모델 결과)
    expect(overview.locator(".ol-text p").first).to_be_visible(timeout=SLOW)              # 검증한 문장
    # 월세는 실제 전월 대비와 예측 구간의 월평균을 구분하고, 급등락 확률도 제공한다.
    chart = overview.locator(".ol-right")
    expect(chart.locator(".chart-plot")).to_be_visible(timeout=SLOW)
    expect(chart.get_by_role("button", name="전월 대비(MoM)")).to_have_attribute("aria-pressed", "true")
    expect(chart.locator(".chart-title")).to_contain_text("전월 대비 증감률(%) · 월 · 최근 5년")
    expect(chart.locator(".chart-bars rect").first).to_be_visible()
    expect(chart.locator(".chart-note", has_text="월평균").first).to_be_visible()
    chart.get_by_role("button", name="급등락 확률").click()
    expect(chart.locator(".prob-track").first).to_be_visible()
    chart.get_by_role("button", name="지수", exact=True).click()
    expect(chart.locator(".chart-title")).to_contain_text("지수 · 월")
    chart.get_by_role("button", name="전년동월 대비(YoY)").click()
    expect(chart.locator(".chart-title")).to_contain_text("전년동월 대비 증감률(%)")
    expect(chart.get_by_text(re.compile(r"\d{4}년 \d+월 [+−-]\d+\.\d% → \d{4}년 \d+월 예측 [+−-]\d+\.\d%"))).to_be_visible()
    for focus in ("매매", "전세"):
        overview.get_by_role("button", name=focus, exact=True).click()
        expect(chart.locator(".chart-title")).to_contain_text(f"아파트 {focus}가격지수")
        expect(overview.locator(".ol-vmain strong").first).to_be_visible(timeout=SLOW)
        expect(overview.get_by_role("link", name="예측 자세히")).to_have_count(0)
        expect(chart.get_by_role("button", name="급등락 확률")).to_have_count(0)
        expect(chart.locator(".chart-title")).not_to_contain_text("예측")
    overview.get_by_role("button", name="월세", exact=True).click()
    # KHMI Dashboard: 가격(전월 대비가 먼저) · 주요 금리 · 정책 세 칸
    dash = page.locator("section[aria-labelledby='dash-title']")
    expect(dash.locator(".col-title")).to_have_text(["주택시장 가격 동향", "주요 금리 동향", "주요 정책 동향"])
    expect(dash.get_by_role("button", name="전월 대비", exact=True)).to_have_attribute("aria-pressed", "true", timeout=SLOW)
    expect(dash.locator("article[aria-labelledby='rate-title'] .chart-plot")).to_be_visible(timeout=SLOW)
    # 지역과 기간을 바꾸면 제목과 숫자가 따라 바뀐다 (1 · 3 · 6 · 12 · 24개월)
    overview.get_by_label("지역").select_option("세종")
    overview.get_by_role("button", name="24개월").click()
    expect(overview.locator(".ol-title")).to_have_text("세종 월세 · 최근 24개월 동향 및 전망")
    expect(overview.locator(".ol-vlabel").first).to_have_text("동향 · 최근 24개월")
    expect(overview.locator(".ol-verdict strong").first).to_be_visible(timeout=SLOW)
    page.screenshot(path=str(OUT / "home-overview.png"), full_page=True)
    # 홈의 질문 칸 → KHMI에게 묻기
    page.get_by_label("KHMI에게 질문하기").fill("서울 월세 앞으로 오를까?")
    page.get_by_role("button", name="질문 보내기").click()
    expect(page).to_have_url(re.compile(r"/ask\?q="))
    expect(page.locator(".answer-head .chip", has_text="예측 결과")).to_be_visible(timeout=SLOW)
    # 부동산 데이터 › 시장 특이점
    nav = page.locator("#site-nav")
    nav.get_by_role("button", name="부동산 데이터 하위 메뉴 열기").click()
    nav.get_by_role("link", name=re.compile("^시장 특이점")).click()
    expect(page).to_have_url(re.compile(r"/signals$"))
    expect(nav.locator(".nav-top[aria-current='page']")).to_have_text("부동산 데이터")
    expect(page.locator(".subnav a[aria-current='page']")).to_have_text("시장 특이점")
    expect(page.locator(".heat-cell").first).to_be_visible(timeout=SLOW)
    page.locator(".heat-cell.is-flag").first.click()
    expect(page.locator(".signal-item.is-on")).to_have_count(1)
    # 부동산 정책 › 정책 기조와 대책
    nav.get_by_role("button", name="부동산 정책 하위 메뉴 열기").click()
    nav.get_by_role("link", name=re.compile("^정책 기조와 대책")).click()
    expect(page).to_have_url(re.compile(r"/policy$"))
    expect(nav.locator(".nav-top[aria-current='page']")).to_have_text("부동산 정책")
    expect(page.locator(".policy-pick").first).to_be_visible(timeout=SLOW)
    page.locator(".policy-pick", has_text="10·15 주택시장 안정화 대책").click()
    expect(page.locator("#detail-title")).to_have_text("10·15 주택시장 안정화 대책")
    expect(page.locator(".ai-box .sentences li").first).to_be_visible(timeout=SLOW)      # AI 브리핑 또는 원장 문장
    page.get_by_label("정책 검색").fill("없는낱말zz")
    expect(page.get_by_text("찾는 정책이 없습니다")).to_be_visible()                      # 빈 결과
    page.get_by_label("정책 검색").fill("")
    # 부동산 정책 › 새 발표 모니터링 (주소의 ?tab=). 수집 출처와 고르는 기준은 사이트 소개로 옮겼고, 예전 주소는 그리로 넘긴다
    page.locator(".subnav").get_by_role("link", name="새 발표 모니터링").click()
    expect(page).to_have_url(re.compile(r"/policy/news\?tab=monitor$"))
    expect(page.get_by_role("heading", level=1)).to_have_text("새 발표 모니터링")
    expect(page.locator(".subnav a[aria-current='page']")).to_have_text("새 발표 모니터링")
    page.goto(BASE + "/policy/news?tab=sources")
    expect(page).to_have_url(re.compile(r"/about#policy-sources$"))
    expect(page.locator("#policy-sources h3")).to_have_text("정책 발표를 모으고 고르는 기준")
    # 사이트 소개는 여섯 절. 만든 과정의 기록은 메뉴에 없는 개발 기록에 따로 있다
    expect(page.locator(".about-part")).to_have_count(6)
    expect(page.locator(".num-rows > li")).to_have_count(5)
    for gone in ("강점과 약점, 기회와 위협", "써 보며 고친 것", "틀렸던 것과 고친 것", "남은 한계"):
        expect(page.get_by_role("heading", name=gone)).to_have_count(0)
    expect(page.locator("#site-nav").get_by_role("link", name="개발 기록")).to_have_count(0)
    page.locator("#team").get_by_role("link", name="개발 기록").click()
    expect(page).to_have_url(re.compile(r"/about/notes$"))
    for kept in ("강점과 약점, 기회와 위협", "써 보며 고친 것", "틀렸던 것과 고친 것", "남은 한계"):
        expect(page.get_by_role("heading", name=kept)).to_be_visible()


def region_flow(page):
    """세종으로 옮기는 사람: 지역 흐름, 보고서, 비교, 예측."""
    page.goto(BASE + "/region?region=세종")
    expect(page.locator("#brief-title")).to_contain_text("세종", timeout=SLOW)
    expect(page.locator("#table-title + p + div table tbody tr, section[aria-labelledby='table-title'] tbody tr")).to_have_count(8)
    expect(page.locator(".sentences li").first).to_be_visible(timeout=SLOW)
    expect(page.locator("#cost")).to_have_count(0)                                        # 한 달 비용 계산은 뺐다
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
    page.goto(BASE + "/forecast")                                                         # 연구 모형(3·6개월): 올라온 결과가 있으면 표, 없으면 '아직 없음'
    expect(page.get_by_role("button", name="서비스 모형 · 3개월")).to_have_count(0)        # 서비스 모형은 화면에서 내렸다
    table = page.locator("section[aria-labelledby='research-all-title'] tbody tr")
    expect(table.first.or_(page.get_by_text("예측 결과가 아직 없습니다"))).to_be_visible(timeout=SLOW)
    if table.count():
        expect(table).to_have_count(17)
        expect(page.locator("section[aria-labelledby='research-model-title'] .steps > li")).to_have_count(5)   # 접어 둔 '예측 방법과 지난 성적' 안의 계산 다섯 단계
        page.get_by_role("button", name="향후 6개월", exact=True).click()
        expect(page.get_by_role("heading", name="지역별 6개월 예측 변화")).to_be_visible()
        assert "h=6" in page.url


def dashboard_monthly(browser):
    """전월 대비의 단위·빈 달 처리와 여섯 동인 사이의 보기 설정 유지를 확인한다."""
    page = browser.new_page()
    months = ["2025-11", "2025-12", "2026-01", "2026-03", "2026-04"]

    def metric(var, label, unit, freq, periods, values):
        return {"var": var, "label": label, "unit": unit, "freq": freq, "scope": "sido",
                "periods": periods, "series": {"서울": values}}

    bundle = {"generated": "2026-05-01", "origin": "db", "regions": {"sido": ["서울"], "gu": []}, "aliases": {},
              "metrics": [metric("V009", "주민등록 인구", "명", "M", months, [100, 120, 150, 300, 330]),
                          metric("V011", "청년층 비율", "%", "M", months, [1.5, 2.0, 1.75, 2.5, 2.75]),
                          metric("V015", "1인당 GRDP", "만원", "A", ["2024", "2025"], [100, 110])]}
    page.route("**/api/indicators/bundle**", lambda route: route.fulfill(json=bundle))
    try:
        page.goto(BASE + "/dashboard/demand")
        choices = page.get_by_role("group", name="값", exact=True)
        level = choices.get_by_role("button", name="수준")
        mom = choices.get_by_role("button", name="전월 대비")
        expect(level).to_have_attribute("aria-pressed", "true")
        mom.click()

        def month_value(var, date):
            return page.locator(f"#card-{var} .chart-table tr").filter(has_text=date).locator("td")

        expect(month_value("V009", "2026년 1월")).to_have_text("+25.0%")
        expect(month_value("V011", "2026년 1월")).to_have_text("−0.25%p")
        expect(month_value("V009", "2026년 3월")).to_have_text("–")
        expect(page.locator("#card-V009 .var-headline")).to_contain_text("전월 대비 +10.0%")
        annual = page.locator("#card-V015")
        expect(annual).to_contain_text("월별")
        expect(annual.locator(".chart-plot, .download-button")).to_have_count(0)

        for driver in ("supply", "finance", "rental", "trigger", "macro", "demand"):
            page.goto(BASE + "/dashboard/" + driver)
            expect(mom).to_have_attribute("aria-pressed", "true")
        choices.get_by_role("button", name="전년동기 대비").click()
        expect(annual.locator(".chart-table tbody tr").first.locator("td")).to_have_text("+10.0%")
        level.click()
        expect(month_value("V009", "2026년 1월")).to_have_text("150 명")
    finally:
        page.close()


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
    expect(page.locator(".answer-head .chip", has_text="예측 결과")).to_be_visible(timeout=SLOW)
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
    # 3) AI 가 검사를 통과하지 못해 규칙 문장으로 대신한 경우 → 'AI 작성' 표시 없이, 대신한 사실(note)만 보인다.
    rule = ('{"region":"대구","window_months":3,"period":"2026-10","sentences":[{"text":"대구의 월세통합가격지수는 2026년 10월 기준 100.4입니다.","facts":["F1"]}],'
            '"source":"rule","verified":true,"attempts":2,"model":null,"note":"AI 문장이 검증을 통과하지 못해 규칙으로 만든 문장을 보여 드립니다.",'
            '"problems":["문장 1: 근거로 적은 사실에 없는 숫자(3.5)가 있습니다."],"usage":null,"generated_at":"2026-12-03T00:00:00+00:00"}')
    page.route("**/api/ai/region/brief**", lambda route: route.fulfill(status=200, content_type="application/json", body=rule))
    page.goto(BASE + "/region?region=대구")
    expect(page.get_by_text("AI 문장이 검증을 통과하지 못해")).to_be_visible(timeout=SLOW)
    expect(page.get_by_text("AI 작성", exact=True)).to_have_count(0)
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
    page.wait_for_timeout(4000)
    page.screenshot(path=str(OUT / "mobile-home.png"), full_page=True)
    toggle = page.get_by_role("button", name="메뉴 열기")
    toggle.click()
    expect(page.locator("#site-nav")).to_be_visible()
    page.locator("#site-nav").get_by_role("link", name=re.compile("^지역 비교")).click()
    expect(page).to_have_url(re.compile(r"/region/compare"))
    expect(page.locator("#site-nav")).to_be_hidden()                                      # 화면을 옮기면 메뉴가 닫힌다
    page.get_by_role("button", name="다크 모드로 바꾸기").click()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.screenshot(path=str(OUT / "mobile-dark-compare.png"))
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(BASE + "/")
    page.wait_for_timeout(5000)
    page.screenshot(path=str(OUT / "dark-home.png"), full_page=True)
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
        steps = [("기본 흐름 (홈 Overview · 메뉴 · 특이점 · 정책)", lambda: basic_flow(page)), ("지역 흐름 (세종 · 보고서 · 비교 · 예측)", lambda: region_flow(page)),
                 ("대시보드 전월 대비", lambda: dashboard_monthly(browser)), ("그 밖의 화면", lambda: other_screens(page)),
                 ("예외 흐름", lambda: alternative_flows(context)), ("반응형과 테마", lambda: responsive(browser))]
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
