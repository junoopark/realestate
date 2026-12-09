"""지표 레지스트리 — 외부 API 에서 받아올 변수를 한 곳에 등록한다.

지표를 추가하는 방법
1. 아래 REGISTRY 에 항목을 하나 추가한다. id 는 데이터사전(frontend/data/drivers.json)의 변수 ID 와 맞춘다.
2. source 별로 필요한 코드를 적는다.
   - R-ONE : statbl_id(통계표 ID). item(항목명 일부)·cls(지역 분류 필터)는 선택. 모르면
             `python scripts/collect_indicators.py --probe V002` 로 실제 항목·지역 이름을 본 뒤 적는다.
   - ECOS  : stat_code(통계표 코드), item_code(항목 코드 1).
   - KOSIS : org_id, tbl_id, itm_id, obj_l1(지역 분류, 'ALL' 이면 전체).
3. `python scripts/collect_indicators.py --vars <id>` 로 한 번 받아 보고 /indicators/<id> 로 확인한다.

여기 적힌 출처(source_name·source_url·license)는 발표 자료의 '사용 데이터 및 출처' 와 /indicators 응답에 그대로 쓰인다.
"""

from dataclasses import dataclass, field, asdict

START_PERIOD = "2016-01"  # 화면 샘플(factor_sample.json)과 같은 시작 시점

SOURCES = {
    "R-ONE": {
        "name": "한국부동산원 부동산통계정보 R-ONE Open API",
        "organization": "한국부동산원",
        "url": "https://www.reb.or.kr/r-one/portal/openapi/openApiIntroPage.do",
        "license": "공공누리 제1유형(출처표시)",
        "method": "Open API (SttsApiTblData, JSON)",
    },
    "ECOS": {
        "name": "한국은행 경제통계시스템 ECOS Open API",
        "organization": "한국은행",
        "url": "https://ecos.bok.or.kr/api/",
        "license": "한국은행 Open API 이용약관(출처표시)",
        "method": "Open API (StatisticSearch, JSON)",
    },
    "KOSIS": {
        "name": "국가통계포털 KOSIS 공유서비스 Open API",
        "organization": "통계청",
        "url": "https://kosis.kr/openapi/",
        "license": "공공누리 제1유형(출처표시)",
        "method": "Open API (statisticsParameterData, JSON)",
    },
    "MOLIT": {
        "name": "국토교통부 실거래가 공개시스템 Open API (공공데이터포털)",
        "organization": "국토교통부",
        "url": "https://www.data.go.kr/data/15126468/openapi.do",
        "license": "공공데이터포털 이용허락범위 제한 없음(출처표시)",
        "method": "Open API (RTMSDataSvcAptRent · RTMSDataSvcAptTradeDev, XML) → 시군구·월별 건수(rtms_progress) → 시도·서울 구 합계",
    },
}


@dataclass(frozen=True)
class Output:
    """수집한 값을 기본 패널(indicator_series)의 어느 계열에 이어붙일지.

    scope   : 패널 계열의 지역 단위 (sido · gu · seoul · nation)
    match   : 패널 원자료 열 이름에 들어 있는 글자. 그 변수·지역 단위에 계열이 하나면 비워 둔다
    regions : 이 지역만 쓴다 (예: seoul 계열은 ('서울',)). 비우면 패널 계열에 이미 있는 지역 전부
    rename  : 수집 지역명 → 패널 지역명 (예: ECOS 전국 계열을 '서울 권역' 계열로)
    """
    scope: str
    match: str | None = None
    regions: tuple | None = None
    rename: tuple = ()  # ((수집 지역명, 패널 지역명), …) — frozen dataclass 라 dict 대신 tuple
    create: bool = False  # 기본 패널에 이 계열이 없으면 만든다 (전처리본에 없던 전국 계열 등). 이름·단위는 같은 변수의 sido 계열을 따른다

    @property
    def rename_map(self) -> dict:
        return dict(self.rename)


@dataclass(frozen=True)
class IndicatorSpec:
    id: str                 # 수집 단위 ID. 보통 변수 ID 와 같고, 한 변수를 여러 번 부르면 'V069.1' 처럼 쓴다 (10자 이내)
    label: str              # 화면 이름
    driver: str             # 동인 id (demand·supply·finance·rental·trigger·macro)
    source: str             # R-ONE · ECOS · KOSIS
    freq: str = "M"         # M 월 · Q 분기 · H 반기 · A 연
    scope: str = "sido"     # 수집 지역 단위: sido(17개 시도) · nation(전국 1계열)
    unit: str = ""
    release: str = ""       # 공표 시기 메모 (화면 해설에 사용)
    start: str = START_PERIOD
    enabled: bool = True    # False 면 수집·조회 대상에서 제외 (코드 확인 전 자리만 잡아 둔 변수)
    params: dict = field(default_factory=dict)  # source 별 호출 파라미터
    note: str = ""          # 전처리·주의 메모 (화면 'method' 로 노출)
    var: str = ""           # 데이터사전 변수 ID. 비우면 id 와 같다
    outputs: tuple = ()     # 수집값을 이어붙일 기본 패널 계열 (Output …)

    @property
    def var_id(self) -> str:
        return self.var or self.id

    @property
    def source_ref(self) -> str:
        """화면 출처 표기. 샘플 파일의 'R-ONE A_2024_00045' 와 같은 꼴."""
        p = self.params
        if self.source == "R-ONE":
            return f"R-ONE {p.get('statbl_id', '')}"
        if self.source == "ECOS":
            if p.get("segments"):
                return "ECOS " + " · ".join(f"{g['stat_code']}/{g['item_code']}" for g in p["segments"])
            return f"ECOS {p.get('stat_code', '')}/{p.get('item_code', '')}"
        if self.source == "KOSIS":
            return f"KOSIS {p.get('org_id', '')}/{p.get('tbl_id', '')}"
        if self.source == "MOLIT":
            return "국토부 RTMS " + ("RTMSDataSvcAptRent" if p.get("kind") == "apt_rent" else "RTMSDataSvcAptTradeDev")
        return self.source

    def to_dict(self) -> dict:
        d = asdict(self)
        d["source_ref"] = self.source_ref
        d["source_info"] = SOURCES.get(self.source, {})
        return d


SIDO_AND_SEOUL = (Output("sido"), Output("seoul", regions=("서울",)))  # 시도 계열 + 서울 단독 계열(같은 값)
SIDO_AND_GU = (Output("sido"), Output("gu"))  # 시도 계열 + 서울 구 계열(화면에 있는 구만)

# 공표 시기 문구 (DFMBA variables.py 의 공표 시차 표를 옮김: 한국은행 통계메타·KOSIS 통계설명서 등 공식 근거)
REL_REB = "조사기준 월 익월 15일 전후 공표 (전국주택가격동향조사)"
REL_MARKET = "시장 관측치(월평균·월말값). 해당 월 말 확정"
REL_RATE = "기준월 익월 말 공표 (금융기관 가중평균금리)"
REL_HHLOAN = "기준월 익익월 14일 이내 공표 (예금취급기관 가계대출)"
REL_DEAL = "기준월 익월 말일경 공표 (부동산거래현황)"
REL_RESIDENT = "기준월 익월 초 공표 (주민등록인구현황)"
REL_SUPPLY = "기준월 익월 말 잠정치 공표, 익년 9월 확정 (주택건설실적통계)"
REL_RENTAL = "작성기준 연도 익년 12월 공표 (임대주택통계)"
REL_RENT = "계약 후 30일 이내 신고(부동산거래신고법 제6조의2) — 기준월 자료는 익월 말에 대부분 채워진다"
REL_TRADE = "계약 후 30일 이내 신고(같은 법 제3조). 해제는 계약 후 최대 11개월까지 반영(5개월 내 98.9%)"

# V074 가계동향 소득: 구계열 2019년 4개 분기 평균 ÷ 신계열(DT_1L9V121) 같은 기간 평균 (DFMBA build_preprocessed 와 같은 값)
V074_LINK_K = 0.9416781445361877
RENT_PRIVATE = {"org_id": "116", "tbl_id": "DT_MLTM_6827", "itm_id": "ALL", "chunk": 1, "obj": {"objL1": "ALL", "objL2": "ALL"}}
RENT_ALL = {"org_id": "116", "tbl_id": "DT_MLTM_7174", "itm_id": "ALL", "chunk": 1,
            "obj": {"objL1": "ALL", "objL2": "ALL", "objL3": "ALL"}}

REGISTRY: list[IndicatorSpec] = [
    # ── 한국부동산원 R-ONE — 17개 시도 + 서울 구(gu=True). 표 코드는 DFMBA collect_rone.py 와 같다 ──
    IndicatorSpec("V002", "아파트 매매가격지수", "finance", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00045", "item": "지수", "gu": True}, note="원자료 그대로",
                  outputs=SIDO_AND_GU),
    IndicatorSpec("V026", "아파트 전세가격지수", "finance", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00050", "item": "지수", "gu": True}, note="원자료 그대로",
                  outputs=SIDO_AND_GU),
    IndicatorSpec("V001", "월세통합가격지수", "rental", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00054", "item": "지수"},
                  note="API 는 현행 계열(2015.06~). 그 이전 구지수 연결 구간과 서울 구 학습용 역산 계열은 기본 패널 값을 유지",
                  outputs=(Output("sido"),)),
    # 전국 계열: 위 세 가격지수의 같은 표에서 '전국' 행만 받는다. 홈 Overview 의 지역 '전국'(동향 숫자·차트)이 쓴다.
    # 전처리본(기본 패널)에는 전국 계열이 없어 처음 수집할 때 패널 계열을 만든다(Output.create). 시작 시점부터 한 번에 받는다.
    IndicatorSpec("V001.N", "월세통합가격지수(전국)", "rental", "R-ONE", scope="nation", var="V001", release=REL_REB,
                  params={"statbl_id": "A_2024_00054", "item": "지수"}, note="R-ONE 전국 행 그대로",
                  outputs=(Output("nation", regions=("전국",), create=True),)),
    IndicatorSpec("V026.N", "아파트 전세가격지수(전국)", "finance", "R-ONE", scope="nation", var="V026", release=REL_REB,
                  params={"statbl_id": "A_2024_00050", "item": "지수"}, note="R-ONE 전국 행 그대로",
                  outputs=(Output("nation", regions=("전국",), create=True),)),
    IndicatorSpec("V002.N", "아파트 매매가격지수(전국)", "finance", "R-ONE", scope="nation", var="V002", release=REL_REB,
                  params={"statbl_id": "A_2024_00045", "item": "지수"}, note="R-ONE 전국 행 그대로",
                  outputs=(Output("nation", regions=("전국",), create=True),)),
    IndicatorSpec("V003", "아파트 전세가율", "finance", "R-ONE", unit="%", release=REL_REB,
                  params={"statbl_id": "A_2024_00072", "item": "매매가격 대비 전세가격", "gu": True},
                  note="첫 공표 이전 역산 구간은 기본 패널 값을 유지", outputs=SIDO_AND_GU),
    IndicatorSpec("V004", "아파트 전월세전환율", "finance", "R-ONE", unit="%",
                  release="기준월 익익월 15일 전후 공표 (가격지수보다 1개월 늦음)",
                  params={"statbl_id": "A_2024_00156", "item": "전월세 전환율", "gu": True}, outputs=SIDO_AND_GU),
    IndicatorSpec("V005", "아파트 월세수급동향", "rental", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00078", "item": "지수"}, note="100 보다 크면 공급 부족, 작으면 공급 충분",
                  outputs=SIDO_AND_SEOUL),
    IndicatorSpec("V031", "아파트 매매수급동향", "finance", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00076", "item": "지수"}, outputs=SIDO_AND_SEOUL),
    IndicatorSpec("V032", "아파트 전세수급동향", "rental", "R-ONE", release=REL_REB,
                  params={"statbl_id": "A_2024_00077", "item": "지수"}, outputs=SIDO_AND_SEOUL),
    IndicatorSpec("V035.1", "아파트 거래현황(동·호수)", "rental", "R-ONE", unit="호", release=REL_DEAL, var="V035",
                  params={"statbl_id": "A_2024_00549", "itm_id": "100001", "item": "동(호)수", "gu": True, "restore_gj": True},
                  note="매매·증여 등 전체 거래. 2026-07 광주·전남 통합 뒤에는 광주 5개 구 합계와 통합 − 광주로 복원", outputs=(Output("sido", match="_동호수_"), Output("gu", match="_동호수_"))),
    IndicatorSpec("V035.2", "아파트 거래현황(면적)", "rental", "R-ONE", unit="천㎡", release=REL_DEAL, var="V035",
                  params={"statbl_id": "A_2024_00549", "itm_id": "100002", "item": "면적", "gu": True, "restore_gj": True},
                  note="매매·증여 등 전체 거래. 2026-07 광주·전남 통합 뒤에는 광주 5개 구 합계와 통합 − 광주로 복원", outputs=(Output("sido", match="_면적_"), Output("gu", match="_면적_"))),
    IndicatorSpec("V036.1", "아파트 매매거래현황(동·호수)", "finance", "R-ONE", unit="호", release=REL_DEAL, var="V036",
                  params={"statbl_id": "A_2024_00554", "itm_id": "100001", "item": "동(호)수", "gu": True, "restore_gj": True},
                  note="2026-07 광주·전남 통합 뒤에는 광주 5개 구 합계와 통합 − 광주로 복원", outputs=(Output("sido", match="_동호수_"), Output("gu", match="_동호수_"))),
    IndicatorSpec("V036.2", "아파트 매매거래현황(면적)", "finance", "R-ONE", unit="천㎡", release=REL_DEAL, var="V036",
                  params={"statbl_id": "A_2024_00554", "itm_id": "100002", "item": "면적", "gu": True, "restore_gj": True},
                  note="2026-07 광주·전남 통합 뒤에는 광주 5개 구 합계와 통합 − 광주로 복원", outputs=(Output("sido", match="_면적_"), Output("gu", match="_면적_"))),
    IndicatorSpec("V037", "주택시장 소비심리지수", "trigger", "R-ONE",
                  release="익월 중순 공표 (국토연구원 부동산시장 소비자심리조사, R-ONE 게시는 더 늦을 수 있음)",
                  params={"statbl_id": "T232543129897499", "item": "지수"}, note="원자료 그대로",
                  outputs=SIDO_AND_SEOUL),
    IndicatorSpec("V038", "미분양주택현황", "supply", "R-ONE", unit="호", release="기준월 익월 말 공표 (미분양주택현황보고)",
                  params={"statbl_id": "T237973129847263", "item": "미분양", "gu": True, "zero_fill_gu": True, "restore_gj": True},
                  note="미분양이 0 인 구는 행이 없다 — 서울 25개 구 합계가 서울 값과 같은 달은 빠진 구를 0 으로. 2026-07 광주·전남 통합 뒤에는 광주 5개 구 합계와 통합 − 광주로 복원",
                  outputs=SIDO_AND_GU),
    # ── 한국은행 ECOS — 전국 (V050 만 시도별). 표·항목 코드는 DFMBA collect_ecos.py 와 같다 ──
    IndicatorSpec("V043", "한국은행 기준금리", "macro", "ECOS", scope="nation", unit="연%",
                  release="금통위 결정 즉시 반영. 월말값", params={"stat_code": "722Y001", "item_code": "0101000"},
                  outputs=(Output("nation"),)),
    IndicatorSpec("V044", "시장금리 CD(91일)", "macro", "ECOS", scope="nation", unit="연%", release=REL_MARKET,
                  params={"stat_code": "721Y001", "item_code": "2010000"}, outputs=(Output("nation"),)),
    IndicatorSpec("V045", "시장금리 국고채 3년", "macro", "ECOS", scope="nation", unit="연%", release=REL_MARKET,
                  params={"stat_code": "721Y001", "item_code": "5020000"}, outputs=(Output("nation"),)),
    IndicatorSpec("V046", "M2 통화량(평잔, 원계열)", "macro", "ECOS", scope="nation", unit="십억원",
                  release="기준월 익익월 14일 이내 공표 (통화 및 유동성)",
                  params={"stat_code": "161Y006", "item_code": "BBHA00"}, outputs=(Output("nation"),)),
    IndicatorSpec("V047", "가계신용 총액", "macro", "ECOS", freq="Q", scope="nation", unit="십억원",
                  release="분기 종료 후 약 1.5개월 공표 (가계신용, 잠정치)", start="2016Q1",
                  params={"stat_code": "151Y001", "item_code": "1000000"}, outputs=(Output("nation"),)),
    IndicatorSpec("V048", "소비자물가지수 총지수", "macro", "ECOS", scope="nation", unit="2020=100",
                  release="기준월 익월 초 공표 (소비자물가조사)",
                  params={"stat_code": "901Y009", "item_code": "0"}, outputs=(Output("nation"),)),
    IndicatorSpec("V049", "시간당 명목임금지수(비농전산업)", "macro", "ECOS", freq="Q", scope="nation", unit="2020=100",
                  release="분기 종료 후 다음 분기 중 공표 (노동생산성지수)", start="2016Q1",
                  params={"stat_code": "901Y102", "item_code": "A10001"}, outputs=(Output("nation"),)),
    IndicatorSpec("V050", "지역별 주택관련대출(예금은행)", "macro", "ECOS", scope="sido", unit="십억원",
                  release="기준월 익익월 중순경 공표 (지역별여수신)", note="말잔(월말 잔액). 지역마다 따로 호출해 17개 시도를 모은다",
                  params={"stat_code": "151Y003", "item_code": "11110A0",
                          "region_items": {"서울": "A00", "부산": "B00", "대구": "C00", "인천": "D00", "대전": "E00",
                                           "광주": "F00", "울산": "G00", "세종": "H00", "경기": "L00", "강원": "M00",
                                           "충북": "N00", "충남": "P00", "전북": "Q00", "전남": "R00", "경북": "S00",
                                           "경남": "T00", "제주": "U00"}},
                  outputs=SIDO_AND_SEOUL),
    IndicatorSpec("V056", "예금은행 대출금리 주택담보(신규)", "macro", "ECOS", scope="nation", unit="연%", release=REL_RATE,
                  params={"stat_code": "121Y006", "item_code": "BECBLA0302"}, outputs=(Output("nation"),)),
    IndicatorSpec("V057", "예금은행 대출금리 전세자금(신규)", "macro", "ECOS", scope="nation", unit="연%", release=REL_RATE,
                  params={"stat_code": "121Y006", "item_code": "BECBLA03041"},
                  note="통계 작성 전 구간(~2016)은 기본 패널의 대용값을 유지", outputs=(Output("nation"),)),
    IndicatorSpec("V059", "비은행 대출금리 주택담보", "macro", "ECOS", scope="nation", unit="연%", release=REL_RATE,
                  params={"stat_code": "121Y007", "item_code": "BEDBMC41"},
                  note="통계 작성 전 구간은 기본 패널의 대용값을 유지", outputs=(Output("nation"),)),
    IndicatorSpec("V060", "대출행태서베이 대출태도(국내은행 가계주택)", "macro", "ECOS", freq="Q", scope="nation",
                  release="분기 첫 월 공표 (금융기관 대출행태조사, 다음 분기 전망치)", start="2016Q1",
                  params={"stat_code": "514Y001", "item_code": "AA04"}, outputs=(Output("nation"),)),
    IndicatorSpec("V061", "주택가격전망CSI 서울", "trigger", "ECOS", scope="nation", release="기준월 말 공표 (소비자동향조사)",
                  params={"stat_code": "511Y002", "item_code": "FMFB/F0001"},
                  outputs=(Output("nation", rename=(("전국", "서울 권역"),)),)),
    IndicatorSpec("V062", "주택가격전망CSI 6대광역시", "trigger", "ECOS", scope="nation", release="기준월 말 공표 (소비자동향조사)",
                  params={"stat_code": "511Y002", "item_code": "FMFB/F0002"},
                  outputs=(Output("nation", rename=(("전국", "6대광역시 권역"),)),)),
    IndicatorSpec("V063", "주택가격전망CSI 기타도시", "trigger", "ECOS", scope="nation", release="기준월 말 공표 (소비자동향조사)",
                  params={"stat_code": "511Y002", "item_code": "FMFB/F0003"},
                  outputs=(Output("nation", rename=(("전국", "기타도시 권역"),)),)),
    IndicatorSpec("V064", "KOSPI 종가", "macro", "ECOS", scope="nation", unit="1980.01.04=100", release=REL_MARKET,
                  params={"stat_code": "901Y014", "item_code": "1070000"}, outputs=(Output("nation"),)),
    IndicatorSpec("V066", "사업체노동력조사 월임금총액", "macro", "ECOS", scope="nation", unit="원",
                  release="기준월 약 3개월 뒤 공표 (사업체노동력조사)",
                  note="산업분류 개정으로 표가 바뀐다: 10차(901Y052, 2020~2025) · 11차(901Y148, 2026~). 2019년 이전은 기본 패널(KOSIS 9차) 유지",
                  params={"segments": [{"stat_code": "901Y052", "item_code": "A/I72BI/1", "until": "2025-12"},
                                       {"stat_code": "901Y148", "item_code": "A/I72BI/1", "from": "2026-01"}]},
                  outputs=(Output("nation"),)),
    IndicatorSpec("V067", "경기선행지수 순환변동치", "macro", "ECOS", scope="nation", unit="2020=100",
                  release="기준월 익월 말 공표 (경기종합지수)",
                  params={"stat_code": "901Y067", "item_code": "I16E"}, outputs=(Output("nation"),)),
    IndicatorSpec("V069.1", "예금취급기관 가계대출(전체)", "macro", "ECOS", scope="nation", unit="십억원", release=REL_HHLOAN,
                  var="V069", params={"stat_code": "151Y005", "item_code": "1110000"},
                  outputs=(Output("nation", match="(전체)"),)),
    IndicatorSpec("V069.2", "예금취급기관 가계대출(주택관련)", "macro", "ECOS", scope="nation", unit="십억원", release=REL_HHLOAN,
                  var="V069", params={"stat_code": "151Y005", "item_code": "11100A0"},
                  outputs=(Output("nation", match="(주택관련)"),)),
    IndicatorSpec("V070", "수출금액(통관)", "macro", "ECOS", scope="nation", unit="천불", release="기준월 익월 초 공표 (수출입동향)",
                  params={"stat_code": "901Y118", "item_code": "T002"}, outputs=(Output("nation"),)),
    IndicatorSpec("V071", "정책대출(주금공·주택도시기금)", "macro", "ECOS", scope="nation", unit="십억원", release=REL_HHLOAN,
                  params={"stat_code": "151Y005", "item_code": "1120093"}, outputs=(Output("nation"),)),
    # ── 통계청 KOSIS — 표·항목 코드와 가공 규칙은 DFMBA collect_kosis.py · preprocess/prep_kosis_*.py 와 같다 ──
    #    reader 는 kosis_readers.py 참고. 같은 표를 여러 수집 단위가 쓰면 한 번만 부른다(클라이언트 캐시).
    *[IndicatorSpec(vid, label, "demand", "KOSIS", unit=unit, release=REL_RESIDENT,
                    params={"org_id": "101", "tbl_id": tbl, "itm_id": f"{itm}+", "item": itm, "reader": "admin", "chunk": 5},
                    note="2026-07 광주·전남 통합 뒤: 광주 = 통합 아래 광주 5개 구 합계, 전남 = 통합 - 광주", outputs=SIDO_AND_GU)
      for vid, label, unit, tbl, itm in (("V009", "주민등록 인구", "명", "DT_1B040A3", "T20"),
                                         ("V010", "주민등록 세대수", "세대", "DT_1B040B3", "T1"))],
    *[IndicatorSpec(f"V011.{i}", f"주민등록 인구 {name}", "demand", "KOSIS", unit=unit, release=REL_RESIDENT, var="V011",
                    params={"org_id": "101", "tbl_id": "DT_1B04006", "itm_id": "T2+", "reader": "age", "band": band, "chunk": 2},
                    note=note, outputs=(Output("sido", match=match), Output("gu", match=match)))
      for i, (name, unit, band, match, note) in enumerate((
          ("20–29세", "명", "20-29", "_20-29세_", "1세별 인구(20~29세) 합계"),
          ("30–39세", "명", "30-39", "_30-39세_", "1세별 인구(30~39세) 합계"),
          ("20–39세", "명", "20-39", "_20-39세_명", "1세별 인구(20~39세) 합계"),
          ("20–39세 비중", "%", "share", "20-39세비중", "20~39세 인구 ÷ 총인구 x 100")), start=1)],
    IndicatorSpec("V012", "인구이동 순이동자수", "demand", "KOSIS", unit="명", release="기준월 익월 말 전후 공표 (국내인구이동통계)",
                  params={"org_id": "101", "tbl_id": "DT_1B26001_A01", "itm_id": "T25+", "item": "T25", "reader": "admin", "chunk": 5},
                  note="2026-07 광주·전남 통합 뒤: 광주 = 광주 5개 구 합계, 전남 = 통합 - 광주 (옛 코드는 0 으로 와서 쓰지 않는다)",
                  outputs=SIDO_AND_GU),
    *[IndicatorSpec(f"V013.{i}", f"경제활동인구조사 {name}", "demand", "KOSIS", unit=unit, var="V013",
                    release="조사기준 월 익월 중순 공표 (경제활동인구조사)",
                    params={"org_id": "101", "tbl_id": "DT_1DA7004S", "itm_id": "T30+T90+", "item": itm, "reader": "name"},
                    outputs=(Output("sido", match=f"_{name}_"), Output("seoul", match=f"_{name}_", regions=("서울",))))
      for i, (name, unit, itm) in enumerate((("고용률", "%", "T90"), ("취업자", "천명", "T30")), start=1)],
    *[IndicatorSpec(f"V013H.{i}", f"지역별고용조사 서울 구 {name}", "demand", "KOSIS", freq="H", scope="gu", unit=unit, var="V013",
                    start="2021H1", release="상반기 8월 · 하반기 익년 2월 공표 (지역별고용조사)",
                    params={"org_id": "101", "tbl_id": "DT_1ES3A01S", "itm_id": "T3+T7+", "item": itm, "reader": "seoul_gu"},
                    outputs=(Output("gu", match=f"서울구반기_{name}"),))
      for i, (name, unit, itm) in enumerate((("고용률", "%", "T7"), ("취업자", "천명", "T3")), start=1)],
    *[IndicatorSpec(f"{vid}.{j}", f"{label}{suffix}", "demand", "KOSIS", freq="A", unit=unit, var=vid, start="2016",
                    release="작성기준 연도 익년 12월 공표 (지역소득)",
                    params={"org_id": "101", "tbl_id": "DT_1C96", "itm_id": "T1+T3+", "item": itm, "reader": "name",
                            "ratio_nation": ratio},
                    note="시도 값 ÷ 같은 해 전국 값" if ratio else "", outputs=(Output("sido", match=match),))
      for vid, label, itm in (("V015", "1인당 GRDP", "T1"), ("V017", "1인당 가계총처분가능소득", "T3"))
      for j, (suffix, unit, ratio, match) in enumerate((("", "천원", False, "_천원"), (" 전국대비", "전국=1", True, "_전국대비")),
                                                       start=1)],
    IndicatorSpec("V021", "주택건설 아파트 인허가", "supply", "KOSIS", unit="호", release=REL_SUPPLY,
                  params={"org_id": "116", "tbl_id": "DT_MLTM_1948", "itm_id": "13103871090T1+", "reader": "name", "ytd": True, "merged_gj": True,
                          "chunk": 1, "obj": {"objL1": "ALL", "objL2": "ALL", "objL3": "ALL", "objL4": "13102871090D.0009+"}},
                  note="월별 누계 표라 전월 누계를 빼서 월 실적으로. 2024년까지 빈 달 보완값은 기본 패널 유지. 2026-07 이후 광주·전남은 통합값만 공표돼 화면에서 비우고, 통합값은 지역 '전남광주'로 따로 둔다",
                  outputs=SIDO_AND_SEOUL),
    *[IndicatorSpec(vid, label, "supply", "KOSIS", unit="호", release=REL_SUPPLY,
                    params={"org_id": "116", "tbl_id": tbl, "itm_id": f"13103{code}T1+", "reader": "name", "chunk": 1, "merged_gj": True,
                            "obj": {"objL1": "ALL", "objL2": "ALL", "objL3": "ALL", "objL4": f"13102{code}D.0008+"}},
                    note="월계 표. 2024년까지 빈 달 0 채움 값은 기본 패널 유지. 2026-07 이후 광주·전남은 통합값만 공표돼 화면에서 비우고, 통합값은 지역 '전남광주'로 따로 둔다",
                    outputs=SIDO_AND_SEOUL)
      for vid, label, tbl, code in (("V022", "주택건설 아파트 착공", "DT_MLTM_5387", "766969"),  # 항목 13103…, 분류 13102…
                                    ("V023", "주택건설 아파트 준공", "DT_MLTM_5373", "766973"))],
    *[IndicatorSpec(f"V024.{i}", f"서울 구 주거용 신축허가 {name}", "supply", "KOSIS", freq="A", scope="gu", unit=unit, var="V024",
                    start="2016", release="작성기준 연도 익년 공표 (서울특별시 기본통계)",
                    params={"org_id": "201", "tbl_id": "DT_201004_O090005", "itm_id": "T001+T002+", "item": itm,
                            "reader": "seoul_gu", "per_household": per_hh,
                            "obj": {"objL1": "ALL", "objL2": "002+", "objL3": "001001+", "objL4": "001+"}},
                    note="그해 12월 주민등록세대수(V010) 1천 세대당" if per_hh else "",
                    outputs=(Output("gu", match=match),))
      for i, (name, unit, itm, per_hh, match) in enumerate((
          ("동수", "동", "T001", False, "_동수_동"), ("연면적", "㎡", "T002", False, "_연면적_"),
          ("동수(천 세대당)", "동/천세대", "T001", True, "_동수_천세대당")), start=1)],
    IndicatorSpec("V072", "주택보급률(국토부, 다가구 구분거처 반영)", "supply", "KOSIS", freq="A", unit="%", start="2016",
                  release="작성기준 연도 익년 공표 (국토교통부 주택보급률)",
                  params={"org_id": "116", "tbl_id": "DT_MLTM_2100", "itm_id": "13103871096T6+", "item": "13103871096T6",
                          "reader": "name"},
                  outputs=(Output("sido"),)),
    IndicatorSpec("V074", "가계동향 도시 2인 이상 월평균소득(신계열 연결)", "macro", "KOSIS", freq="Q", scope="nation", unit="원",
                  start="2020Q1", release="분기 종료 후 약 2개월 공표 (가계동향조사)",
                  params={"org_id": "101", "tbl_id": "DT_1L9V121", "itm_id": "T210+", "reader": "link",
                          "obj": {"objL1": "A+"}, "link_from": "2020Q1", "link_k": V074_LINK_K},
                  note=f"구계열(DT_1L9I002)은 2019Q4 종료. 2020Q1~ = 신계열 x {V074_LINK_K:.4f} (2019년 4개 분기 평균 비율)",
                  outputs=(Output("nation", match="신계열연결"),)),
    IndicatorSpec("V076.1", "임대주택공급 민간임대(2020~)", "supply", "KOSIS", freq="A", unit="호", var="V076", start="2020",
                  release=REL_RENTAL, params={**RENT_PRIVATE, "reader": "sum"},
                  note="임대사업자 유형 x 주택유형 전체 합계", outputs=(Output("sido", match="민간임대(2020~)_호"),)),
    IndicatorSpec("V076.2", "임대주택공급 민간임대(2020~, 천 세대당)", "supply", "KOSIS", freq="A", unit="호/천세대", var="V076",
                  start="2020", release=REL_RENTAL, params={**RENT_PRIVATE, "reader": "sum", "per_household": True},
                  note="그해 12월 주민등록세대수(V010) 1천 세대당", outputs=(Output("sido", match="민간임대(2020~)_천세대당"),)),
    *[IndicatorSpec(f"V076.{i}", f"임대주택공급 {name}(2024~){' 천 세대당' if per_hh else ''}", "supply", "KOSIS", freq="A",
                    unit="호/천세대" if per_hh else "호", var="V076", start="2024", release=REL_RENTAL,
                    params={**RENT_ALL, "reader": "pick", "pick": pick, "per_household": per_hh},
                    note="그해 12월 주민등록세대수(V010) 1천 세대당" if per_hh else "",
                    outputs=(Output("sido", match=f"{name}(2024~)_{'천세대당' if per_hh else '호'}"),))
      for i, (name, pick, per_hh) in enumerate((
          ("공공+민간총계", ("임대주택 총계 (공공+민간)", "총계", "총계"), False),
          ("공공임대", ("공공임대주택", "계", "계"), False),
          ("민간임대", ("민간임대주택", "계", "계"), False),
          ("공공+민간총계", ("임대주택 총계 (공공+민간)", "총계", "총계"), True),
          ("공공임대", ("공공임대주택", "계", "계"), True),
          ("민간임대", ("민간임대주택", "계", "계"), True)), start=3)],
    # ── 국토교통부 실거래 — 건별 원자료는 저장하지 않고 시군구·월별 건수만(rtms_progress). 최근 6개월만 호출 한도 안에서 다시 받는다 ──
    #    API 호출은 scripts/collect_rtms.py(services/rtms.py) 가 맡고, 이 수집 단위들은 그 건수를 시도·서울 구로 합쳐 화면 계열에 이어붙인다.
    *[IndicatorSpec(sid, label, driver, "MOLIT", unit="건", var=var, release=release,
                    params={"kind": kind, "field": field, "provisional_months": 3},
                    note=note + " 최근 3개월은 신고·해제가 계속 반영되는 잠정치. 시도는 소속 시군구를 모두 받은 달만 합계.",
                    outputs=(Output("sido", match=match), Output("gu", match=match)))
      for sid, label, driver, var, kind, field, match, release, note in (
          ("V006.1", "아파트 전월세 실거래 신고건수(전체)", "rental", "V006", "apt_rent", "count_all", "_전체_", REL_RENT, "신고 원본 행 수."),
          ("V006.2", "아파트 전월세 실거래 신고건수(월세, 보증부 포함)", "rental", "V006", "apt_rent", "count_monthly", "_월세(", REL_RENT,
           "월세액이 0 보다 크면 월세."),
          ("V006.3", "아파트 전월세 실거래 신고건수(전세)", "rental", "V006", "apt_rent", "count_jeonse", "_전세_", REL_RENT, "월세액 0 이면 전세."),
          ("V007", "아파트 매매 실거래 신고건수(해제 제외)", "finance", "V007", "apt_trade", "count_all", None, REL_TRADE,
           "해제 건(cdealType='O')은 뺀다."))],
]

BY_ID: dict[str, IndicatorSpec] = {s.id: s for s in REGISTRY}


def enabled_specs(source: str | None = None) -> list[IndicatorSpec]:
    return [s for s in REGISTRY if s.enabled and (source is None or s.source == source)]


def get_spec(spec_id: str) -> IndicatorSpec | None:
    return BY_ID.get(spec_id.upper())


def specs_for_var(var_id: str) -> list[IndicatorSpec]:
    """변수 하나에 딸린 수집 단위들 (예: V069 → V069.1, V069.2)."""
    v = var_id.upper()
    return [s for s in REGISTRY if s.var_id == v]
