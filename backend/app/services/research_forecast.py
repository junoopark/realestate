"""연구 모형(DFMBA 10차) 3·6개월 예측의 보관과 조회 — GitHub Actions 가 올린 결과를 DB 에 두고 화면에 내준다.

학습·예측은 서버에서 하지 않는다(model/ 을 Actions 가 돌린다, docs/연구모형-이식-설계.md).
  올리기: 모양 검사(schemas_research) → 내용 검사(17개 시도, 기간, 백테스트 줄 수, 앞날 자료) → 저장
          → 이전 active 를 superseded 로 → 최근 KEEP_RUNS 회만 남김 → 메모리 캐시 비움
  읽기:   active 1건의 결과 JSON · 백테스트 · 지문(meta). 결과와 백테스트는 메모리 캐시를 거친다.
같은 (모형 판, 입력표 지문)이 다시 오면 새로 쓰지 않고 그 실행을 active 로 둔다(unchanged).
"""

import json
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.db.models import ForecastBacktest, ForecastRun
from app.db.session import get_engine
from app.schemas_research import ResearchRunIn
from app.services import cache
from app.services.content_store import utc_now
from app.services.regions import SIDO

KEEP_RUNS = 3
CACHE_PREFIX = "forecast-research:"
CACHE_TTL_SECONDS = 600
BACKTEST_FIELDS = ("y", "e2", "e1", "ar", "trend", "p_up", "p_down", "y_up", "y_down")


class Rejected(Exception):
    """올린 결과를 받을 수 없다. status = 돌려줄 HTTP 상태."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class NoRun(Exception):
    """화면에 낼(active) 실행이 아직 없다."""


def _rounded(value: float, digits: int) -> Decimal:
    # Decimal(value) 는 float 에 실제로 담긴 값 그대로다. 딱 절반이면 위로 — 화면(web)의 toFixed · Math.round 와 같은 규칙.
    # 파이썬 f'{x:.1f}' 는 딱 절반을 짝수 쪽으로 보내 110.25 를 '110.2' 로 쓰고, 화면은 '110.3' 으로 쓴다.
    return Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def fixed(value: float, digits: int = 1) -> str:
    """서버가 쓰는 예측 문장의 숫자. 화면이 같은 값을 쓴 모양(toFixed)과 끝자리까지 같다: fixed(110.25) → '110.3'."""
    rounded = _rounded(value, digits)
    return str(rounded if rounded else abs(rounded))  # -0.0 → 0.0


def signed(value: float, digits: int = 1) -> str:
    """'+2.5' · '-0.4' · '0.0'. fixed 와 같은 반올림이고, 0 으로 반올림되면 부호를 붙이지 않는다."""
    rounded = _rounded(value, digits)
    return f"{rounded:+f}" if rounded else str(abs(rounded))


def month_add(month: str, k: int) -> str:
    y, m = map(int, month.split("-"))
    n = y * 12 + (m - 1) + k
    return f"{n // 12}-{n % 12 + 1:02d}"


def check(body: ResearchRunIn) -> None:
    """모양 검사를 지난 결과의 내용 검사. 틀리면 Rejected(422)."""
    r = body.result
    if r.source.quick:
        raise Rejected(422, "점검용(--quick) 실행 결과는 올릴 수 없습니다.")
    if r.base_period != month_add(r.decision_month, -1):
        raise Rejected(422, f"base_period({r.base_period})는 결정월({r.decision_month})의 전달이어야 합니다.")
    horizons = list(r.horizons)
    if len(set(horizons)) != len(horizons):
        raise Rejected(422, "horizons 에 같은 기간이 두 번 있습니다.")
    names = [x.region for x in r.regions]
    if sorted(names) != sorted(SIDO):
        raise Rejected(422, "regions 에 17개 시도가 한 번씩 있어야 합니다.")
    if r.nation is not None:
        if r.nation.region != "전국":
            raise Rejected(422, "nation.region 은 '전국'이어야 합니다.")
        if not set(r.nation.weights) <= set(SIDO):
            raise Rejected(422, "nation.weights 에 17개 시도가 아닌 지역이 있습니다.")
    for x in [*r.regions, *([r.nation] if r.nation is not None else [])]:
        if [e.h for e in x.horizons] != horizons:
            raise Rejected(422, f"{x.region}: 예측 기간이 horizons({horizons})와 다릅니다.")
        for e in x.horizons:
            if e.target_period != month_add(r.base_period, e.h):
                raise Rejected(422, f"{x.region} {e.h}개월: target_period 가 {month_add(r.base_period, e.h)} 이어야 합니다.")
            if e.published and e.change_pct is None:
                raise Rejected(422, f"{x.region} {e.h}개월: 공개 지역인데 변화율이 없습니다.")
    if sorted(r.summary) != sorted(str(h) for h in horizons):
        raise Rejected(422, "summary 의 기간이 horizons 와 다릅니다.")
    if r.drivers is not None:
        check_drivers(r.drivers, horizons)

    counts, seen = {h: 0 for h in horizons}, set()
    for row in body.backtests:
        if row.h not in counts:
            raise Rejected(422, f"백테스트에 horizons 에 없는 기간({row.h})이 있습니다.")
        if row.region not in SIDO:
            raise Rejected(422, f"백테스트 지역 '{row.region}' 은 17개 시도가 아닙니다.")
        if row.t > month_add(r.decision_month, -row.h):   # 결정월에 정답(h개월 뒤 지수)이 아직 없던 칸
            raise Rejected(422, f"백테스트 {row.h}개월 {row.t}: 결정월 {r.decision_month} 에는 아직 실제 값이 없던 달입니다.")
        key = (row.h, row.t, row.region)
        if key in seen:
            raise Rejected(422, f"백테스트에 같은 칸이 두 번 있습니다: {key}")
        seen.add(key)
        counts[row.h] += 1
    for h in horizons:
        n = r.summary[str(h)].backtest.n
        if counts[h] != n:
            raise Rejected(422, f"{h}개월 백테스트가 {counts[h]}줄인데 요약(summary.{h}.backtest.n)은 {n}칸입니다.")


def check_drivers(drivers, horizons: list[int]) -> None:
    """동인별 기여: 17개 시도(와 전국)가 다 있고, 기간 · 동인 · 줄 길이가 맞는지."""
    groups = [g.id for g in drivers.groups]
    if len(set(groups)) != len(groups) or not groups:
        raise Rejected(422, "drivers.groups 의 동인 id 가 비었거나 겹칩니다.")
    if not set(SIDO) <= set(drivers.regions) <= {*SIDO, "전국"}:
        raise Rejected(422, "drivers.regions 에 17개 시도(와 전국)만 한 번씩 있어야 합니다.")
    for region, blocks in drivers.regions.items():
        if sorted(blocks) != sorted(str(h) for h in horizons):
            raise Rejected(422, f"drivers {region}: 예측 기간이 horizons 와 다릅니다.")
        for h, block in blocks.items():
            p = block.past
            n = len(p.t)
            if any(len(x) != n for x in (p.target, p.y, p.pred, p.base, p.residual, *p.c.values())) or sorted(p.c) != sorted(groups):
                raise Rejected(422, f"drivers {region} {h}개월: 과거 분해의 길이나 동인이 맞지 않습니다.")
            if block.forecast is not None and sorted(block.forecast.c) != sorted(groups):
                raise Rejected(422, f"drivers {region} {h}개월: 전망 분해의 동인이 맞지 않습니다.")


def save(body: ResearchRunIn, *, force: bool = False) -> dict:
    """검사 → 저장 → active 교체 → 옛 실행 정리. force=False 면 지금 화면보다 이른 결정월은 받지 않는다(409)."""
    check(body)
    r = body.result
    payload = r.model_dump(mode="json", by_alias=True, exclude_unset=True)   # 올린 그대로(없던 칸을 null 로 채우지 않음)
    try:
        json.dumps(payload, allow_nan=False)
    except ValueError:
        raise Rejected(422, "결과 JSON 에 NaN·무한대 값이 있습니다.")

    with Session(get_engine()) as session:
        active = _active(session)
        if active and not force and r.decision_month < active.decision_month:
            raise Rejected(409, f"화면의 결정월({active.decision_month})보다 이른 결정월({r.decision_month})입니다. "
                                "되돌리려면 force=true 로 올리세요.")
        run = session.scalars(select(ForecastRun).where(ForecastRun.model_version == r.model_version,
                                                        ForecastRun.input_sha256 == r.source.input_sha256)).first()
        if run is not None:
            status = "unchanged"
            rows = session.scalar(select(func.count()).select_from(ForecastBacktest).where(ForecastBacktest.run_id == run.id))
        else:
            status, rows = "created", len(body.backtests)
            run = ForecastRun(model_version=r.model_version, decision_month=r.decision_month, base_period=r.base_period,
                              input_sha256=r.source.input_sha256, code_commit=(r.source.commit or "")[:40] or None,
                              status="active", payload=payload, created_at=utc_now())
            session.add(run)
            session.flush()
            if body.backtests:
                session.execute(insert(ForecastBacktest), [
                    {"run_id": run.id, "h": row.h, "t": row.t, "region": row.region, **{f: getattr(row, f) for f in BACKTEST_FIELDS}}
                    for row in body.backtests])
        session.execute(update(ForecastRun).where(ForecastRun.id != run.id, ForecastRun.status == "active")
                        .values(status="superseded"))
        run.status = "active"
        removed = _prune(session, keep=run.id)
        session.commit()
        out = {"status": status, "run_id": run.id, "decision_month": run.decision_month, "input_sha256": run.input_sha256,
               "backtest_rows": int(rows or 0), "removed_runs": removed}
    cache.clear(CACHE_PREFIX)
    return out


def _active(session: Session) -> ForecastRun | None:
    return session.scalars(select(ForecastRun).where(ForecastRun.status == "active").order_by(ForecastRun.id.desc())).first()


def _prune(session: Session, keep: int) -> int:
    """최근 KEEP_RUNS 회(id 순)와 active 실행만 남긴다. SQLite 는 외래키 CASCADE 를 기본으로 끄므로 백테스트를 먼저 지운다."""
    ids = session.scalars(select(ForecastRun.id).order_by(ForecastRun.id.desc())).all()
    drop = [i for i in ids[KEEP_RUNS:] if i != keep]
    if drop:
        session.execute(delete(ForecastBacktest).where(ForecastBacktest.run_id.in_(drop)))
        session.execute(delete(ForecastRun).where(ForecastRun.id.in_(drop)))
    return len(drop)


def _load_active() -> dict:
    with Session(get_engine()) as session:
        run = _active(session)
        if run is None:
            raise NoRun()
        return {"run_id": run.id, "payload": dict(run.payload)}


def active_result() -> dict:
    """active 실행의 결과 JSON. 없으면 NoRun."""
    return cache.get_or_set(CACHE_PREFIX + "active", CACHE_TTL_SECONDS, _load_active)["payload"]


def drivers(region: str) -> dict | None:
    """active 실행의 한 지역 동인별 기여. 실행이 없으면 NoRun, 동인 분해가 없는 실행(옛 판)이면 None."""
    result = active_result()
    block = (result.get("drivers") or {}).get("regions", {}).get(region)
    if block is None:
        return None
    d = result["drivers"]
    return {"decision_month": result["decision_month"], "base_period": result["base_period"], "model_version": result["model_version"],
            "method": d["method"], "groups": d["groups"], "region": region, "horizons": block}


def meta() -> dict:
    """Actions 가 다시 돌릴지 정할 때 보는 active 실행의 지문. 캐시를 거치지 않는다."""
    with Session(get_engine()) as session:
        run = _active(session)
        if run is None:
            return {"active": False}
        return {"active": True, "run_id": run.id, "model_version": run.model_version, "decision_month": run.decision_month,
                "base_period": run.base_period, "input_sha256": run.input_sha256, "code_commit": run.code_commit,
                "created_at": run.created_at}


def backtest(region: str | None = None, h: int | None = None) -> dict:
    """active 실행의 백테스트(결정월 · 기간 · 지역 순). 없으면 NoRun."""
    def load():
        with Session(get_engine()) as session:
            run = _active(session)
            if run is None:
                raise NoRun()
            query = select(ForecastBacktest).where(ForecastBacktest.run_id == run.id)
            if region is not None:
                query = query.where(ForecastBacktest.region == region)
            if h is not None:
                query = query.where(ForecastBacktest.h == h)
            rows = session.scalars(query.order_by(ForecastBacktest.t, ForecastBacktest.h, ForecastBacktest.region)).all()
            return {"decision_month": run.decision_month, "model_version": run.model_version,
                    "rows": [{"t": x.t, "region": x.region, "h": x.h, "y": x.y, "e2": x.e2, "ar": x.ar, "trend": x.trend,
                              "p_up": x.p_up, "p_down": x.p_down, "y_up": x.y_up, "y_down": x.y_down} for x in rows]}
    return cache.get_or_set(f"{CACHE_PREFIX}backtest:{region or ''}:{h or ''}", CACHE_TTL_SECONDS, load)
