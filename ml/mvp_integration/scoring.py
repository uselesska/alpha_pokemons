"""Evidence relevance rubric v1. No fabricated monetary impact or probability."""

from ml.mvp_integration.feed_ranking import ranking_for


def ratings_for(candidate, item=None):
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
        **({"ranking": ranking_for(candidate, item)} if item is not None else {}),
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
