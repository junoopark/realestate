"""RAG 색인 대상 — 검토한 정책 자료(JSON)를 검색 단위(청크)로 나눈다.

원자료는 다섯 가지다: 주요 정책(policies, 자동 수집한 공식 발표의 원문 발췌 포함) · 최근 10년 정책 연혁(policy-history) ·
부동산 기초(knowledge) · 정책 원장(policy-ledger, '정책 기조와 대책' 화면의 대책과 최근 발표) · 규제지역 이력(zones).
모두 팀이 공식 원문을 읽고 정리한 자료이며, 청크마다 공식 원문 주소를 붙인다(발표 원문 전체를 색인한 것은 아니다).
글자 수로 자르지 않고 뜻 단위로 나눈다: 청크 하나는 정책 한 건의 요약, 용어 하나, 절차 한 단계처럼 한 가지 내용만 담는다.
그래야 답의 근거 번호가 한 가지 사실을 가리키고, 답 속 숫자를 근거와 대조할 수 있다.
"""

import hashlib


def korean_date(value: str | None) -> str:
    """'2026-10-01' → '2026년 10월 1일'. 답에 날짜가 이 모양으로 나오므로 근거에도 같은 모양으로 적는다."""
    if not value or len(value) < 10:
        return value or ""
    year, month, day = value[:10].split("-")
    return f"{year}년 {int(month)}월 {int(day)}일"


def _lines(items) -> str:
    return "\n".join(f"- {item}" for item in items or [])


def _chunk(chunk_id, doc_id, kind, title, text, *, agency=None, published_at=None, source_url=None, source_name=None):
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    digest = hashlib.sha256("\n".join([title, text, source_url or "", published_at or ""]).encode("utf-8")).hexdigest()
    return {"id": chunk_id, "doc_id": doc_id, "kind": kind, "title": title, "agency": agency, "published_at": published_at,
            "source_url": source_url, "source_name": source_name, "text": text, "content_hash": digest}


def policy_chunks(content: dict) -> list[dict]:
    """주요 정책 한 건 → 두 청크: (요약·핵심 내용) 과 (적용 시점·유의점).

    자동 수집한 공식 발표의 원문 발췌(review_status="automatic")는 종류를 brief 로 따로 둔다:
    화면에서 사람이 검토한 자료와 구분해 보여 주기 위해서다.
    """
    chunks = []
    for policy in content.get("policies", []):
        kind = "brief" if policy.get("review_status") == "automatic" else "policy"
        meta = {"agency": policy.get("agency"), "published_at": policy.get("published_at"),
                "source_url": policy.get("original_source_url") or policy.get("source_url"),
                "source_name": policy.get("source_name") or policy.get("agency")}
        head = f"{policy['title']} ({policy.get('agency')}, {korean_date(policy.get('published_at'))} 발표, 상태: {policy.get('status')})"
        chunks.append(_chunk(f"policy:{policy['id']}#summary", policy["id"], kind, policy["title"],
                             f"{head}\n분야: {policy.get('category')}\n요약: {policy.get('summary')}\n{_lines(policy.get('highlights'))}", **meta))
        effective = korean_date(policy.get("effective_date")) or "시행일이 따로 정해지지 않았습니다."
        chunks.append(_chunk(f"policy:{policy['id']}#apply", policy["id"], kind, policy["title"],
                             f"{head}\n시행: {effective} {policy.get('effective_note') or ''}\n상태 설명: {policy.get('status_note') or ''}\n"
                             f"영향 경로: {policy.get('impact_path') or ''}\n확인할 점:\n{_lines(policy.get('risk_points'))}", **meta))
    return chunks


def history_chunks(content: dict) -> list[dict]:
    """정책 연혁의 사건 한 건 → 한 청크, 시기 구분 하나 → 한 청크."""
    chunks = []
    for event in content.get("events", []):
        source = (event.get("sources") or [{}])[0]
        kind_of_date = event.get("date_kind") or "발표"
        chunks.append(_chunk(
            f"history:{event['id']}", event["id"], "history", event["title"],
            f"{event['title']} ({event.get('agency')}, {korean_date(event.get('date'))} {kind_of_date})\n요약: {event.get('summary')}\n"
            f"달라진 점: {event.get('change')}\n배경: {event.get('context')}\n{_lines(event.get('highlights'))}\n"
            f"적용 시점: {event.get('timing_note') or ''}\n읽을 때 유의: {event.get('reading_note') or ''}",
            agency=event.get("agency"), published_at=event.get("date"), source_url=source.get("url"), source_name=source.get("organization")))
    for era in content.get("eras", []):
        chunks.append(_chunk(
            f"era:{era['id']}", f"era-{era['id']}", "era", f"{era.get('period')} · {era.get('title')}",
            f"주택정책 시기 구분 {era.get('period')}: {era.get('title')}\n{era.get('summary')}\n흐름: {era.get('shift')}\n초점: {', '.join(era.get('focus') or [])}",
            source_name="KHMI 정책 연혁 (공식 발표를 검토해 정리)"))
    return chunks


def knowledge_chunks(content: dict) -> list[dict]:
    """부동산 기초: 용어 하나, 거래 절차 한 단계, 평가 지표 하나가 각각 한 청크."""
    sources = {source["id"]: source for source in content.get("sources", [])}

    def meta(ids):
        source = sources.get((ids or [None])[0], {})
        return {"source_url": source.get("url"), "source_name": source.get("organization") or source.get("name")}

    chunks = []
    for term in content.get("glossary", []):
        chunks.append(_chunk(f"term:{term['id']}", f"term-{term['id']}", "term", f"용어 · {term['term']}",
                             f"용어: {term['term']} ({term.get('category')})\n뜻: {term.get('definition')}\n왜 중요한가: {term.get('why')}",
                             **meta(term.get("source_ids"))))
    flows = [(f"flow-{flow['id']}", f"{flow['title']} 거래 절차", flow) for flow in content.get("transactions", [])]
    flows += [(f"flow-{key}", content[key].get("title", key), content[key]) for key in ("development", "investment") if content.get(key)]
    for doc_id, title, flow in flows:
        info = meta(flow.get("source_ids"))
        steps = flow.get("steps", [])
        chunks.append(_chunk(f"{doc_id}#intro", doc_id, "guide", title,
                             f"{title}\n{flow.get('intro') or ''}\n단계: " + " → ".join(step["title"] for step in steps), **info))
        for number, step in enumerate(steps, 1):
            chunks.append(_chunk(f"{doc_id}#step{number}", doc_id, "guide", f"{title} · {number}단계 {step['title']}",
                                 f"{title} {number}단계: {step['title']}\n{step.get('description')}\n확인할 것:\n{_lines(step.get('checks'))}", **info))
        if flow.get("pitfalls"):
            chunks.append(_chunk(f"{doc_id}#pitfalls", doc_id, "guide", f"{title} · 주의할 점", f"{title}에서 주의할 점\n{_lines(flow['pitfalls'])}", **info))
        for metric in flow.get("metrics", []):
            chunks.append(_chunk(f"{doc_id}#metric:{metric['name']}", doc_id, "guide", f"평가 지표 · {metric['name']}",
                                 f"부동산 투자 평가 지표: {metric['name']}\n계산: {metric.get('formula')}\n뜻: {metric.get('meaning')}\n주의: {metric.get('caution')}", **info))
    return chunks


AUDIENCE = (("buy", "집을 사는 사람"), ("rent", "세입자"), ("supply", "공급·사업자"), ("flow", "정책 흐름"))


def ledger_chunks(content: dict) -> list[dict]:
    """정책 원장(정책 기조와 대책 화면)의 대책 한 건 → 두 청크: (요약·핵심·달라진 점) 과 (적용 시점·읽을 때 유의·대상별 영향).

    2026-12-08: 화면의 'KHMI에게 묻기' 추천 질문은 원장에서 나오는데 원장이 색인에 없어서, 원장에만 있는 대책(1·29, 6·30)을
    물으면 '자료에서 찾지 못함'이 나왔다. 화면에 보이는 대책은 챗봇도 답할 수 있게 원장을 함께 색인한다.
    검토 등급(review)은 팀의 평가라 넣지 않고, 공식 발표를 옮긴 항목만 넣는다.
    """
    chunks = []
    for policy in content.get("policies", []):
        source = (policy.get("sources") or [{}])[0]
        meta = {"agency": policy.get("agency"), "published_at": policy.get("date"),
                "source_url": source.get("url"), "source_name": source.get("org") or policy.get("agency")}
        head = f"{policy['name']} ({policy.get('agency')}, {korean_date(policy.get('date'))} 발표, 상태: {policy.get('status')})"
        audience = policy.get("audience") or {}
        chunks.append(_chunk(f"ledger:{policy['id']}#summary", policy["id"], "ledger", policy["name"],
                             f"{head}\n요약: {policy.get('summary')}\n{_lines(policy.get('highlights'))}\n"
                             f"달라진 점: {policy.get('change') or ''}", **meta))
        chunks.append(_chunk(f"ledger:{policy['id']}#apply", policy["id"], "ledger", policy["name"],
                             f"{head}\n적용 시점: {policy.get('timing') or ''}\n읽을 때 유의: {policy.get('reading') or ''}\n"
                             + "\n".join(f"{label}: {audience[key]}" for key, label in AUDIENCE if audience.get(key))
                             + f"\n확인할 점: {policy.get('checkpoint') or ''}", **meta))
    for news in content.get("news", []):
        # 원장의 '최근 발표'(대책보다 작은 발표). 한 건이 짧아 한 청크로 둔다.
        head = (f"{news['title']} ({news.get('agency')}, {korean_date(news.get('date'))} 발표, 상태: {news.get('status')}"
                + (f", 방향: {news['direction']}" if news.get("direction") else "") + ")")
        chunks.append(_chunk(f"ledger:{news['id']}", news["id"], "ledger", news["title"],
                             f"{head}\n{news.get('line') or ''}\n{news.get('body') or ''}\n대상: {news.get('who') or ''}\n"
                             f"시점: {news.get('when') or ''}\n확인할 점: {news.get('checkpoint') or ''}",
                             agency=news.get("agency"), published_at=news.get("date"), source_url=news.get("url"), source_name=news.get("agency")))
    return chunks


ZONE_COUNTS = (("adj", "조정대상지역"), ("over", "투기과열지구"), ("spec", "투기지역"), ("ltp_sigungu", "토지거래허가구역(주택, 시군구)"))


def _zone_names(names: list[str]) -> str:
    """'서울 종로구', '서울 중구', '경기 과천시' → '서울 종로구·중구, 경기 과천시'. 시도마다 한 번만 적어 청크를 짧게 한다."""
    groups: dict[str, list[str]] = {}
    for name in names:
        sido, _, rest = name.partition(" ")
        groups.setdefault(sido, []).append(rest or sido)
    return ", ".join(f"{sido} {'·'.join(rest)}" for sido, rest in groups.items())


def zone_chunks(content: dict) -> list[dict]:
    """규제지역 이력(규제지역 지도) → 지정·해제 발표 한 건마다 한 청크 + '지금 어디가 규제지역인가' 한 청크.

    2026-12-12: '동탄·기흥·구리 규제지역 지정으로 뭐가 달라져?', '1·3 때 풀린 규제지역은 지금 어떻게 됐어?' 처럼
    지금 상태를 묻는 질문에 근거가 없었다. 시점별 개수와 지역 상태는 팀이 원문과 대조해 만든 zones.json 을 그대로 옮긴다.
    """
    events = sorted(content.get("events", []), key=lambda event: event["date"])
    if not events:
        return []
    chunks = []
    for event in events:
        counts = event.get("counts") or {}
        changes = "\n".join(f"{change.get('sign', '')} {change.get('head', '')}: {change.get('body', '')}" for change in event.get("changes") or [])
        announced = event.get("announced") or event["date"]
        text = (f"{event['title']}\n{korean_date(announced)} 발표, {korean_date(event['date'])} 시행\n{changes}\n"
                "시행 뒤 전국 지정 현황: " + ", ".join(f"{label} {counts[key]}곳" for key, label in ZONE_COUNTS if counts.get(key) is not None)
                + f"\n근거: {event.get('source')} ({'공식 발표' if event.get('official') else '언론 보도'})")
        chunks.append(_chunk(f"zone:{event['date']}:{hashlib.sha1(event['title'].encode('utf-8')).hexdigest()[:6]}", "zones", "zone",
                             f"규제지역 변경 · {event['title']}", text, published_at=announced, source_url=event.get("url"),
                             source_name=event.get("source")))
    latest = events[-1]
    codes, names, legend = content.get("codes", []), content.get("names", {}), content.get("state_legend", {})
    groups: dict[str, list[str]] = {}
    for index, code in enumerate(codes):
        state = latest["reg"][index] if index < len(latest.get("reg", "")) else "0"
        if state != "0":
            groups.setdefault(legend.get("reg", {}).get(state, {}).get("label", state), []).append(names.get(code, code))
    permit = [names.get(code, code) for index, code in enumerate(codes) if index < len(latest.get("ltp", "")) and latest["ltp"][index] != "0"]
    lines = [f"{label} {len(found)}곳: {_zone_names(found)}" for label, found in groups.items()]
    if permit:
        lines.append(f"토지거래허가구역(주택) {len(permit)}곳: {_zone_names(permit)}")
    chunks.append(_chunk("zone:current", "zones", "zone", f"규제지역 현재 상태 ({korean_date(latest['date'])} 기준)",
                         f"규제지역 현재 상태: {korean_date(latest['date'])} 시행분까지 반영 (마지막 변경: {latest['title']})\n" + "\n".join(lines)
                         + "\n정확한 지정 범위(제외 읍면, 대상 단지)는 각 근거 원문으로 확인해야 한다.",
                         published_at=latest["date"], source_url=latest.get("url"), source_name="KHMI 규제지역 이력(팀 정리)"))
    return chunks


def build_chunks(policies: dict | None, history: dict | None, knowledge: dict | None, ledger: dict | None = None,
                 zones: dict | None = None) -> list[dict]:
    chunks = (policy_chunks(policies or {}) + history_chunks(history or {}) + knowledge_chunks(knowledge or {})
              + ledger_chunks(ledger or {}) + zone_chunks(zones or {}))
    seen = set()
    for chunk in chunks:
        if chunk["id"] in seen:
            raise ValueError(f"중복된 청크 ID: {chunk['id']}")
        seen.add(chunk["id"])
    return chunks
