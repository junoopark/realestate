"""서비스 지표 패널 읽기 — /indicators/bundle 응답(또는 저장해 둔 JSON)에서 계열을 '기간 × 지역' 표로 꺼낸다.

번들의 계열 하나는 {var, scope, column, freq, periods, series{지역: 값 배열}} 이다. scope 가 nation 이면 지역은 '전국' 하나다.
패널은 DB(indicator_series_values)가 원본이고 Open API 로 받는 변수는 매일 새 값이 이어 붙는다(docs/indicator-pipeline.md).
"""

import gzip
import json
import os
from pathlib import Path

import pandas as pd
import requests

DEFAULT_BASE = "https://www.khmi.kr/api"


class PanelError(Exception):
    """번들을 받지 못했거나, 명세가 가리키는 계열이 없거나 여러 개다."""


def load_bundle(source: str | os.PathLike | None = None) -> dict:
    """source 가 없으면 INDICATOR_API_BASE(없으면 운영 주소)의 /indicators/bundle?set=all, 'http'로 시작하면 그 주소, 아니면 .json·.json.gz 파일."""
    if source is None:
        base = os.getenv("INDICATOR_API_BASE", "").strip().rstrip("/") or DEFAULT_BASE
        source = f"{base}/indicators/bundle?set=all"
    text = str(source)
    if text.startswith("http"):
        try:
            response = requests.get(text, timeout=(10, 120), headers={"User-Agent": "KHMI-model/0.1"})
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            raise PanelError(f"지표 번들을 받지 못했습니다: {exc}") from exc
    path = Path(source)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def series(bundle: dict, var: str, contains: str, scope: str) -> pd.DataFrame:
    """변수·지역 단위가 같고 열 이름에 contains 가 들어간 계열 하나. 행 = 기간 문자열('2026-08'·'2026Q3'·'2024'), 열 = 지역."""
    found = [m for m in bundle["metrics"] if m["var"] == var and m["scope"] == scope and contains in m["column"]]
    if len(found) != 1:
        names = [m["column"] for m in found] or "없음"
        raise PanelError(f"{var} {scope} '{contains}' 계열이 하나가 아닙니다: {names}")
    metric = found[0]
    table = pd.DataFrame({region: pd.to_numeric(pd.Series(values), errors="coerce").values
                          for region, values in metric["series"].items()}, index=list(metric["periods"]))
    return table.astype(float)
