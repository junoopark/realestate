"""model/data/supplement.csv 만들기 — 서비스 패널에 없는 기간·변수를 DFMBA 원자료에서 한 번 뽑아 둔다.

무엇을 담나 (features.csv 의 supplement_until 까지)
  - 2016-01 이전 버퍼: 패널은 2016-01 부터라, 12개월 변화·저빈도 변화를 2014-01 결정월부터 연구와 같게 계산하려면 그 앞 값이 필요하다.
  - 패널에 없는 변수 전체: V024(서울 구 신축허가의 서울 합계), V077(임대주택 공급, 표 5개 연결).
    V078(LTV·DSTI 규제 더미)은 사람이 고치는 별도 파일 data/v078_ltv_dsti.csv 로, 없을 때만 처음 만든다.
  - V074 의 2019년까지: 연구는 2019Q1 부터 신계열을 쓰는데 패널의 연결 계열은 2019년에 구계열 값을 쓴다.
  - 타깃 V001(월세통합가격지수, 구지수 연결)의 2016-01 이전.
값은 '변환 전 원자료' 단위다(연구 variable_card 가 변환에 넘기는 표와 같음: V006 월세 비중 %, V011 20-39세 비중 %, V061 권역 매핑,
V021 은 누계를 월값으로 바꾼 것, V021~V023 은 KOSIS 가 생략한 0 을 채운 것).

사용 (DFMBA 저장소 체크아웃과 그 requirements 가 필요하다. 서비스 운영에는 필요 없다):
  python model/tools/build_supplement.py <DFMBA 경로>
출처 커밋은 출력 파일 첫 줄 주석에 남는다.
"""

import csv
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FEATURES = ROOT / "features.csv"
OUT = ROOT / "data" / "supplement.csv"
V078 = ROOT / "data" / "v078_ltv_dsti.csv"
START = pd.Period("2010-01", "M")          # 2014-01 결정월의 12개월 변화 + 공표시차 12개월(저빈도)까지 덮는다
REGIONS = ["전국", "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]


def end_month(period: str) -> pd.Period:
    """'2015-07' · '2015Q3' · '2015H2' · '2015' → 그 기간의 끝 달."""
    if "Q" in period:
        return pd.Period(f"{period[:4]}-{int(period[-1]) * 3:02d}", "M")
    if "H" in period:
        return pd.Period(f"{period[:4]}-{'06' if period.endswith('1') else '12'}", "M")
    if len(period) == 4:
        return pd.Period(f"{period}-12", "M")
    return pd.Period(period, "M")


def write_v078(vc, vid, commit):
    """V078(LTV·DSTI 규제 변경 더미)는 사람이 고치는 파일이라, 없을 때만 DFMBA 원자료 CSV 에서 처음 만든다."""
    if V078.exists():
        print(f"{V078.relative_to(ROOT.parent)}: 이미 있어 그대로 둔다")
        return
    raw = pd.read_csv(vc.V078_PATH, encoding="utf-8-sig")
    raw["month"] = pd.to_datetime(raw["Month"], format="%b-%y").dt.to_period("M")
    events = raw[(raw["LTV_dummy"] != 0) | (raw["DSTI_dummy"] != 0)]
    with open(V078, "w", encoding="utf-8", newline="") as fh:
        fh.write(f"# checked_through: {raw['month'].max()}\n")
        fh.write(f"# LTV·DSTI 규제 변경 달: 강화 +1, 완화 -1 (두 규제는 따로). 적지 않은 달은 0, checked_through 뒤는 아직 모름(빈칸).\n")
        fh.write(f"# 처음 만든 곳: DFMBA {commit} raw/6_거시경기금융시장여건/V078_Korea_LTV_DSTI_monthly_dummies_1990_2026.csv\n")
        writer = csv.writer(fh)
        writer.writerow(["month", "ltv", "dsti"])
        for _, row in events.iterrows():
            writer.writerow([str(row["month"]), int(row["LTV_dummy"]), int(row["DSTI_dummy"])])
    print(f"{V078.relative_to(ROOT.parent)}: 변경 {len(events)}건, 확인한 마지막 달 {raw['month'].max()}")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    dfmba = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(dfmba / "analysis"), str(dfmba)]
    os.chdir(dfmba)
    import variable_card as vc  # noqa: E402  (DFMBA 코드)

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=dfmba, capture_output=True, text=True).stdout.strip()
    features = pd.read_csv(FEATURES, dtype=str).fillna("")
    ctx = vc.load_context()
    tables = {"V001": (ctx["targets"]["R_panel"], "2015-12")}
    for _, f in features.iterrows():
        vid = f["var"]
        if f["derive"] == "v078_events":
            write_v078(vc, vid, commit)
            continue
        parsed = [vc.parse_raw_file(p, vid) for p in vc.find_raw_files(vid)]
        derived = vc.derived_raw(vid, parsed, "sido")
        wide = derived[0] if derived is not None else next(iter(vc.select_items(vid, parsed, "sido").values()))
        if vid in vc.ZERO_GAPS and vc.zero_check(vid, wide)["ok"]:
            wide = vc.fill_gaps_zero(wide)
        if vid in vc.CUMULATIVE:
            wide = vc.monthly_flow_from_cumulative(wide)
        tables[vid] = (wide, f["supplement_until"])

    rows = []
    for vid, (wide, until) in tables.items():
        limit = pd.Period(until, "M")
        for period, values in wide.iterrows():
            label = str(period)
            month = end_month(label)
            if month < START or month > limit:
                continue
            cells = [values.get(r) for r in REGIONS]
            if all(pd.isna(c) for c in cells):
                continue
            rows.append([vid, label] + ["" if pd.isna(c) else repr(float(c)) for c in cells])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        fh.write(f"# DFMBA {commit} 원자료에서 model/tools/build_supplement.py 로 생성. 손으로 고치지 않는다\n")
        writer = csv.writer(fh)
        writer.writerow(["var", "period"] + REGIONS)
        writer.writerows(sorted(rows, key=lambda r: (r[0], end_month(r[1]))))
    print(f"{OUT.relative_to(ROOT.parent)}: {len(rows)}행, 변수 {len({r[0] for r in rows})}개 (DFMBA {commit})")


if __name__ == "__main__":
    main()
