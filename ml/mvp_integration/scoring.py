"""Evidence relevance rubrics. No fabricated monetary impact or probability.

v1 scores the Semantic decision, quotes and role grounding: every conditional
card got 40+20+20 = 80 whatever the event. v2 (cards found by
event-discovery/4) scores how the company is connected: the channel the bridge
actually uses, how narrow the event's audience is, the decision and the
source modality. A rate decision reaching most borrowers lands near 40-50; an
event addressed to the company's own activity lands near 90.
"""

from ml.event_scope_v1 import discovery as event_discovery

SPECIFIC = event_discovery.SPECIFIC
LIMITATION_V2 = (
    "Индекс по правилам: насколько конкретен канал связи события с компанией и "
    "насколько узок круг затронутых компаний портфеля. Это не вероятность и не "
    "размер финансового эффекта; статистическая калибровка не проводилась."
)


def _used_channel(discovery, refs, facts):
    """The discovered channel whose feature and event fact the bridge cites."""
    channel = event_discovery.used_channel(discovery, refs, facts)
    if channel is None:
        raise ValueError("semantic_bridge_outside_discovery")
    return channel


def _channel_points(channel):
    points, label = _base_points(channel)
    if channel.get("geography") == "unconfirmed":
        # Regional measure, company registered elsewhere: whether it operates
        # there is the essential unknown, so the channel counts half.
        return points // 2, label + "; география деятельности не подтверждена"
    return points, label


def _base_points(channel):
    kind = channel["kind"]
    if kind == "activity":
        if channel["relation"] == "covers":
            return 22, "Основной ОКВЭД компании шире затронутой деятельности"
        points = {1: 26, 2: 34}.get(channel["depth"], 40)
        return points, "Основной ОКВЭД компании входит в затронутую деятельность"
    if kind == "counterparty":
        share = min(channel["share"] / 0.5, 1)
        side = (
            "покупателей" if channel["counterparty_side"] == "buyers" else "поставщиков"
        )
        if channel.get("affected_depth", 1) > 1:
            # Payments know only the OKVED division, not the affected activity.
            label = (
                f"Заметная доля платежей {side} из раздела затронутой отрасли "
                "(конкретная деятельность контрагентов не подтверждена)"
            )
            return 14 + round(10 * share), label
        label = f"Заметная доля платежей {side} из затронутой отрасли"
        return 18 + round(14 * share), label
    if kind == "trade":
        return 14, "Страна внешней торговли компании названа в факте о торговле"
    if kind == "financing":
        return 10, "Общеэкономический канал: банковский продукт компании"
    return 10, "Общеэкономический канал: работники компании"


def ratings_v2(candidate):
    payload = candidate["ml_payload"]
    analysis = payload["business_analysis"]
    semantic = payload["semantic"]["result"]
    discovery = payload["discovery"]
    draft = analysis["draft"]
    decision = semantic["decision"]
    if decision not in ("direct", "supported_conditional"):
        raise ValueError("validated_match_required_for_scoring")
    refs = set(semantic["company_feature_refs"])
    known = {feature["id"] for feature in analysis["context"]["company_features"]}
    if not refs or not refs <= known or semantic["unsupported_premises"]:
        raise ValueError("observed_company_evidence_required")
    channel = _used_channel(discovery, refs, semantic["event_evidence_refs"])
    channel_points, channel_label = _channel_points(channel)
    kind = "specific" if channel["kind"] in SPECIFIC else "any"
    audience = discovery["audiences"][kind]
    total = discovery["portfolio"]
    specificity = round(20 * (1 - audience / total)) if total else 0
    modality = payload["event"]["assertion_status"]
    factual = bool(semantic["event_evidence_refs"] and candidate["facts"])
    role_grounded = any(
        set(claim["feature_ids"]) & refs
        for claim in draft["personalized_conclusions"] + draft["actions"]
    )
    factors = [
        {
            "code": "channel",
            "label": channel_label,
            "points": channel_points,
            "max_points": 40,
        },
        {
            "code": "specificity",
            "label": f"Событие затрагивает {audience} из {total} компаний портфеля по такому каналу",
            "points": max(specificity, 0),
            "max_points": 20,
        },
        {
            "code": "match",
            "label": "Связь проверена: прямая — 15, условная — 8",
            "points": 15 if decision == "direct" else 8,
            "max_points": 15,
        },
        {
            "code": "modality",
            "label": "Статус события: состоялось или объявлено — 10, проект — 5, прогноз или мнение — 0",
            "points": {"occurred": 10, "announced": 10, "proposed": 5}.get(modality, 0),
            "max_points": 10,
        },
        {
            "code": "evidence",
            "label": "Точные цитаты события и ролевые выводы с опорой на признаки компании",
            "points": (8 if factual else 0) + (7 if role_grounded else 0),
            "max_points": 15,
        },
    ]
    ratings = _common(payload, semantic, draft, decision)
    ratings["relevance_score"] = sum(f["points"] for f in factors) / 100
    ratings["assessment"] = {
        "version": "evidence-relevance/2",
        "kind": "rules_index",
        "decision": decision,
        "factors": factors,
        "limitation": LIMITATION_V2,
        "impact_status": "not_assessed",
        "confidence_basis": ratings.pop("confidence_basis"),
    }
    return ratings


def _common(payload, semantic, draft, decision):
    confidence = (
        "medium"
        if decision == "supported_conditional" or semantic["missing_evidence"]
        else "high"
    )
    if payload["event"]["assertion_status"] in ("forecast", "opinion", "uncertain"):
        confidence = "low"
    risks, opportunities = bool(draft["risks"]), bool(draft["opportunities"])
    direction = (
        "mixed"
        if risks and opportunities
        else "risk"
        if risks
        else "opportunity"
        if opportunities
        else "neutral"
    )
    return {
        "impact": {"direction": direction, "level": "unknown", "score": 0.0},
        "consequence_level": "unknown",
        "confidence": confidence,
        "confidence_basis": "Качественная оценка по типу связи, модальности источника и отсутствующим данным. Она не измеряет вероятность правильного ответа.",
    }


def ratings_for(candidate):
    discovery = candidate["ml_payload"].get("discovery") or {}
    if discovery.get("version") == event_discovery.VERSION:
        return ratings_v2(candidate)
    return ratings_v1(candidate)


def ratings_v1(candidate):
    payload = candidate["ml_payload"]
    analysis = payload["business_analysis"]
    semantic = payload["semantic"]["result"]
    draft = analysis["draft"]
    decision = semantic["decision"]
    if decision not in ("direct", "supported_conditional"):
        raise ValueError("validated_match_required_for_scoring")
    refs = set(semantic["company_feature_refs"])
    known = {feature["id"] for feature in analysis["context"]["company_features"]}
    if not refs or not refs <= known or semantic["unsupported_premises"]:
        raise ValueError("observed_company_evidence_required")
    factual = bool(semantic["event_evidence_refs"] and candidate["facts"])
    role_grounded = any(
        set(claim["feature_ids"]) & refs
        for claim in draft["personalized_conclusions"] + draft["actions"]
    )
    factors = [
        {
            "code": "match",
            "label": "Связь события с наблюдаемыми признаками компании: прямая — 60, условная — 40",
            "points": 60 if decision == "direct" else 40,
            "max_points": 60,
        },
        {
            "code": "facts",
            "label": "Факты события подтверждены точными цитатами",
            "points": 20 if factual else 0,
            "max_points": 20,
        },
        {
            "code": "role",
            "label": "Ролевые выводы или вопросы опираются на признаки компании",
            "points": 20 if role_grounded else 0,
            "max_points": 20,
        },
    ]
    # Many citations or repeated features do not add points. Unknown exposure
    # cannot become direct merely by producing more prose.
    confidence = (
        "medium"
        if decision == "supported_conditional" or semantic["missing_evidence"]
        else "high"
    )
    if payload["event"]["assertion_status"] in ("forecast", "opinion", "uncertain"):
        confidence = "low"
    risks, opportunities = bool(draft["risks"]), bool(draft["opportunities"])
    direction = (
        "mixed"
        if risks and opportunities
        else "risk"
        if risks
        else "opportunity"
        if opportunities
        else "neutral"
    )
    return {
        "impact": {"direction": direction, "level": "unknown", "score": 0.0},
        "relevance_score": sum(f["points"] for f in factors) / 100,
        "consequence_level": "unknown",
        "confidence": confidence,
        "assessment": {
            "version": "evidence-relevance/1",
            "kind": "rules_index",
            "decision": decision,
            "factors": factors,
            "limitation": "Индекс по правилам, а не вероятность или размер финансового эффекта. Шкала экспериментальная; статистическая калибровка не проводилась.",
            "impact_status": "not_assessed",
            "confidence_basis": "Качественная оценка по типу связи, модальности источника и отсутствующим данным. Она не измеряет вероятность правильного ответа.",
        },
    }
