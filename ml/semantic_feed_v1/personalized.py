"""Offline, role-aware presentation over explicit immutable semantic decision layers.

Roles affect reading order and questions only. They never affect applicability,
evidence, validation, or turn research into a supported company impact.
"""

import copy
import json
from collections import Counter, defaultdict, deque

from ml.business_analysis_v1.contracts import (
    ContextV2,
    DraftV2,
    Evidence,
    Gap,
    SemanticReview,
)
from ml.business_analysis_v1.engine import (
    PROMPT_VERSION_V2,
    input_fingerprint,
    verify,
)
from ml.business_analysis_v1.engine import (
    request as analysis_request,
)
from ml.business_analysis_v1.engine import run as analyze

from .semantic import Decision, fingerprint, validate_result

VERSIONS = ("validated-v1", "validated-v2", "reviewed", "raw")
ROLES = ("owner", "ceo", "cfo", "chief_accountant", "treasurer", "operations")
ROLE_QUESTIONS = {
    "operations": "Какие подтверждённые процессы, трудовые ресурсы, логистические условия и затраты нужно проверить при реализации события?",
    "owner": "Какие подтверждённые направления бизнеса требуют дополнительной проверки?",
    "ceo": "Какие процессы и планы компании стоит проверить при реализации этих условий?",
    "cfo": "Какие статьи затрат и финансового плана стоит проверить без предположений о размере эффекта?",
    "chief_accountant": "Какие подтверждённые изменения правил и документы необходимо проверить?",
    "treasurer": "Какие условия платежей, ликвидности и действующих договоров необходимо уточнить?",
}
ROLE_TOPICS = {
    "operations": (
        "labour_market",
        "labor",
        "wage",
        "logistic",
        "supply",
        "cost",
        "regulat",
    ),
    "owner": ("regulat", "export", "import", "demand"),
    "ceo": ("regulat", "wage", "labour_market", "labor", "demand", "logistic"),
    "cfo": ("wage", "labour_market", "tax", "key_rate", "credit", "cost", "inflation"),
    "chief_accountant": ("tax", "regulat", "wage", "labour_market", "account"),
    "treasurer": ("key_rate", "currency", "credit", "payment", "liquid"),
}


def decision_layer(trace, version):
    """Select a named layer without writing to the trace or substituting an overlay."""
    if version not in VERSIONS:
        raise ValueError("unknown semantic decision version")
    trace = trace or {}
    provenance = {
        "layer": version,
        "cache_key": trace.get("cache_key"),
        "raw_fingerprint": trace.get("raw_fingerprint"),
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
        "model": trace.get("identity", {}).get("request", {}).get("model"),
        "matcher_version": trace.get("identity", {}).get("matcher_version"),
        "prompt_version": trace.get("identity", {}).get("prompt_version"),
        "schema_version": trace.get("identity", {}).get("schema_version"),
    }
    result, error, overlay = None, "verification_unavailable", None
    try:
        identity = trace["identity"]
        if (
            fingerprint(identity) != trace["cache_key"]
            or trace["context"] != identity["context"]
            or fingerprint(trace["raw_response"]) != trace["raw_fingerprint"]
        ):
            raise ValueError("semantic trace identity or raw integrity mismatch")
        if version == "raw":
            raw = trace.get("raw_response")
            if raw:
                result = Decision.model_validate_json(raw).model_dump()
                error = None
        elif version == "validated-v2":
            from .semantic_validation_v2 import revalidate_trace

            overlay = revalidate_trace(trace)
            result, error = overlay["result"], overlay["error"]
            provenance["validation_version"] = overlay["validation_version"]
        elif version == "reviewed":
            review = trace.get("ai_review") or {}
            result = review.get("reviewed_result")
            if result:
                if (
                    review.get("cache_key") != trace["cache_key"]
                    or review.get("pair_id") != trace["context"]["pair_id"]
                ):
                    raise ValueError(
                        "review overlay does not belong to this saved trace"
                    )
                # Review remains an explicit AI-assisted layer, never human gold.
                result = validate_result(json.dumps(result), trace["context"])
                provenance["review_notes"] = review.get("review_notes")
                provenance["review_version"] = review.get(
                    "version", "continuation-ai-review/1"
                )
                error = None
        elif trace.get("result") and not trace.get("error"):
            result = validate_result(trace["raw_response"], trace["context"])
            if result != trace["result"]:
                raise ValueError("saved semantic result mismatch")
            provenance["validation_version"] = "semantic-validation/1"
            error = None
    except (ValueError, TypeError, KeyError):
        result, error = None, "verification_unavailable"
    return {
        "result": result,
        "error": error,
        "provenance": provenance,
        "overlay": overlay,
    }


def analyst_context(trace, result, role):
    """Adapt grounded semantic evidence to the existing Analyst7 / Gate4 contract.

    The caller must select a validated supported result first. This boundary
    rechecks source identity and cited evidence; it does not dispatch a model.
    """
    if role not in ROLES or result["decision"] not in (
        "direct",
        "supported_conditional",
    ):
        raise ValueError("validated supported decision and known role required")
    if role == "operations":
        raise ValueError(
            "operations is experimental feed-only; existing Analyst role contract does not support it"
        )
    context = trace["context"]
    decision = Decision.model_validate(result).model_dump()
    if any(
        decision[k] != context[k]
        for k in ("company_id", "pair_id", "event_id", "event_modality")
    ):
        raise ValueError("semantic/analysis identity mismatch")
    if decision["unsupported_premises"]:
        raise ValueError("unresolved principal premise cannot enter Analyst")
    facts = {f["id"]: f for f in context["event_facts"]}
    excerpts = {f["id"]: f for f in context["source_excerpts"]}
    features = {f["id"]: f for f in context["company_features"]}
    news_refs, feature_refs = (
        set(decision["event_evidence_refs"]),
        set(decision["company_feature_refs"]),
    )
    if (
        not news_refs <= facts.keys() | excerpts.keys()
        or not feature_refs <= features.keys()
    ):
        raise ValueError("unknown semantic evidence")
    if not news_refs.intersection(facts) or not feature_refs:
        raise ValueError("principal evidence required")
    if any(features[k].get("observed_active") is False for k in feature_refs):
        raise ValueError("inactive company feature")
    bank_gap = "Подтверждённая позиция Альфа-Банка по этому событию отсутствует."
    gaps = list(
        dict.fromkeys(
            context.get("limitations", [])
            + decision["realization_conditions"]
            + decision["missing_evidence"]
            + [bank_gap]
        )
    )
    return ContextV2(
        company_id=context["company_id"],
        news_id=context["news_id"],
        role=role,
        event_type=context["event_type"],
        facts=[
            Evidence(
                id=k,
                kind="news",
                text=f["quote"],
                assertion_status=f.get("assertion_status", context["event_modality"]),
                source={
                    "url": f["url"],
                    "ref": f["source_ref"],
                    "field": f["field"],
                    "published_at": context["source"]["published_at"],
                },
            )
            for k in sorted(news_refs)
            for f in [facts.get(k) or excerpts[k]]
        ],
        company_features=[
            Evidence(
                id=k,
                kind="company",
                text=json.dumps(
                    {"path": features[k]["path"], "value": features[k]["value"]},
                    ensure_ascii=False,
                ),
                source=features[k]["source"],
            )
            for k in sorted(feature_refs)
        ],
        bank_position=[],
        data_gaps=gaps,
        gaps=[Gap(id=f"gap:{i}", explanation=text) for i, text in enumerate(gaps)],
        hypotheses=[decision["economic_bridge"]],
    )


def run_analyst(
    trace,
    *,
    role,
    complete,
    version="validated-v2",
    model=None,
    generation_settings=None,
):
    """Explicit injected provider/cache callback; reuse Analyst, Gate and Critic.

    There is intentionally no default provider or automatic paid fallback.
    """
    if version == "raw":
        raise ValueError("unvalidated raw decisions cannot enter Analyst")
    selected = decision_layer(trace, version)
    if not selected["result"] or selected["error"]:
        raise ValueError("semantic verification unavailable")
    context = analyst_context(trace, selected["result"], role)
    kwargs = {"model": model} if model else {}
    if generation_settings is not None:
        kwargs["generation_settings"] = generation_settings
    result = {
        **analyze(context, complete, **kwargs),
        "semantic_provenance": selected["provenance"],
    }
    if generation_settings is not None:
        result["generation_settings"] = copy.deepcopy(generation_settings)
    return result


def _checked_analysis(analysis, context):
    """Recheck an explicit saved Analyst trace before surfacing its draft."""
    if analysis.get("context") != context.model_dump() or analysis.get(
        "input_fingerprint"
    ) != input_fingerprint(context):
        raise ValueError(
            "saved Analyst context differs from selected semantic layer/role"
        )
    if analysis.get("published") is not False:
        raise ValueError("experimental Analyst draft must remain unpublished")
    draft = DraftV2.model_validate_json(analysis["analysis"]["response"])
    if draft.model_dump() != analysis["final_draft"]:
        raise ValueError("saved final draft differs from original Analyst response")
    if (
        analysis.get("gate_version") != "quality-gate/4"
        or analysis.get("prompt_version") != PROMPT_VERSION_V2
    ):
        raise ValueError("unsupported saved Analyst/Gate version")
    if analysis["analysis"]["request"] != analysis_request(
        "analysis",
        context,
        model=analysis["model"],
        generation_settings=analysis.get("generation_settings"),
    ):
        raise ValueError(
            "saved Analyst request differs from actual context/model/settings"
        )
    findings = verify(context, draft)
    if findings:
        checked_findings = [finding.model_dump() for finding in findings]
        if (
            analysis.get("deterministic_findings") != checked_findings
            or analysis.get("verification_status") != "revise"
            or analysis.get("critic") is not None
            or analysis.get("semantic_review") is not None
        ):
            raise ValueError(
                "saved blocked analysis does not match recomputed Gate outcome"
            )
        # Preserve failed real attempts for inspection; never surface their prose
        # as an accepted business draft or weaken the existing quality gate.
        return {
            "status": "blocked_by_gate",
            "published": False,
            "independent_human": False,
            "gate_version": analysis["gate_version"],
            "prompt_version": analysis["prompt_version"],
            "model": analysis["model"],
            "input_fingerprint": analysis["input_fingerprint"],
            "findings": checked_findings,
            "critic_dispatched": False,
            "explanation": "Модельный черновик не прошёл проверку. Его выводы не приняты; исходный ответ доступен только в полном trace.",
        }
    review = SemanticReview.model_validate_json(analysis["critic"]["response"])
    if review.model_dump() != analysis["semantic_review"]:
        raise ValueError("saved semantic review differs from original Critic response")
    if analysis["critic"]["request"] != analysis_request(
        "critic",
        context,
        draft,
        model=analysis["critic_model"],
        generation_settings=analysis.get("generation_settings"),
    ):
        raise ValueError(
            "saved Critic request differs from actual context/draft/model/settings"
        )
    if (
        findings
        or review.findings
        or review.decision != "accept_for_review"
        or analysis.get("verification_status") != "accept_for_review"
    ):
        raise ValueError("Analyst draft has not passed existing Gate/Critic for review")
    if draft.outcome != "substantive_analysis":
        raise ValueError("Analyst refusal is not a substantive business insight")
    return {
        "status": "model_draft_pending_human_review",
        "published": False,
        "independent_human": False,
        "gate_version": analysis["gate_version"],
        "prompt_version": analysis["prompt_version"],
        "model": analysis["model"],
        "input_fingerprint": analysis["input_fingerprint"],
        "draft": draft.model_dump(),
    }


def attach_analysis(run, *, pair_id, role, analysis, version="validated-v2"):
    """Attach an exact-context accepted draft OR blocked diagnostic to a new run."""
    if version == "raw":
        raise ValueError("raw decisions cannot have a supported business analysis")
    trace = run["reviews"][pair_id]
    selected = decision_layer(trace, version)
    if selected["error"] or not selected["result"]:
        raise ValueError("semantic verification unavailable")
    context = analyst_context(trace, selected["result"], role)
    _checked_analysis(analysis, context)
    result = copy.deepcopy(run)
    result.setdefault("business_analyses", {}).setdefault(version, {}).setdefault(
        pair_id, {}
    )[role] = copy.deepcopy(analysis)
    return result


def _diverse_order(cards):
    """Interleave categories without merging publications or hiding weak cases."""
    topics = defaultdict(deque)
    for card in sorted(
        cards, key=lambda c: (-c["role_reading_priority"], c["trace_pair_id"])
    ):
        topics[card["economic_category"]].append(card)
    ordered = []
    while topics:
        for topic in list(topics):
            ordered.append(topics[topic].popleft())
            if not topics[topic]:
                del topics[topic]
    return ordered


def compose_feed(run, *, role="cfo", version="validated-v2"):
    if role not in ROLES or version not in VERSIONS:
        raise ValueError("unknown role or decision version")
    tiers = {
        "supported_relevance": [],
        "for_investigation": [],
        "rejected_unavailable": [],
    }
    for pair in run["pairs"]:
        trace = run["reviews"].get(pair["pair_id"]) or {}
        layer = decision_layer(trace, version)
        context = trace.get("context") or {}
        if layer["result"] and (
            context.get("pair_id") != pair["pair_id"]
            or context.get("company_id") != pair["company_id"]
            or context.get("company_id") != run["company_id"]
            or context.get("news_id") != pair["news_id"]
            or context.get("event_type") != pair["event_type"]
        ):
            layer = {**layer, "result": None, "error": "saved_pair_assignment_mismatch"}
        result = layer["result"] or {}
        decision = result.get("decision", "verification_unavailable")
        supported = (
            decision in ("direct", "supported_conditional")
            and version != "raw"
            and not layer["error"]
        )
        tier = (
            "supported_relevance"
            if supported
            else "for_investigation"
            if decision
            in ("direct", "supported_conditional", "thematic_needs_evidence")
            else "rejected_unavailable"
        )
        context = trace.get("context") or {}
        evidence = {
            f["id"]: f
            for f in context.get("event_facts", []) + context.get("source_excerpts", [])
        }
        features = {f["id"]: f for f in context.get("company_features", [])}
        category = pair["event_type"]
        card = {
            "trace_pair_id": pair["pair_id"],
            "company_id": pair["company_id"],
            "news": copy.deepcopy(run["news"][pair["news_id"]]),
            "economic_category": category,
            "event_modality": result.get("event_modality"),
            "tier": tier,
            "decision": decision,
            "role": role,
            "role_reading_priority": int(
                any(t in category.lower() for t in ROLE_TOPICS[role])
            ),
            "role_priority_interpretation": "Editorial reading order only; not impact, confidence or applicability.",
            "provenance": layer["provenance"],
            "validation_overlay": layer["overlay"],
            "fact_evidence": [
                copy.deepcopy(evidence[k])
                for k in result.get("event_evidence_refs", [])
                if k in evidence
            ],
            "company_evidence": [
                copy.deepcopy(features[k])
                for k in result.get("company_feature_refs", [])
                if k in features
            ],
            "economic_bridge": result.get("economic_bridge", ""),
            "potential_influence": "Условная экономическая гипотеза: "
            + result["economic_bridge"]
            if supported
            else "Подтверждённое влияние на компанию не установлено.",
            "realization_conditions": result.get("realization_conditions", []),
            "missing_evidence": result.get("missing_evidence", []),
            "unsupported_premises": result.get("unsupported_premises", []),
            "management_questions": [ROLE_QUESTIONS[role]] if supported else [],
            "bank_position": {
                "status": "unavailable",
                "text": "Подтверждённая позиция Альфа-Банка отсутствует; мнение банка не генерировалось.",
                "sources": [],
            },
            "business_analysis": {"status": "not_generated", "published": False},
            "grouping": "Related economic category only; publications remain distinct.",
        }
        if supported:
            try:
                context_for_analysis = analyst_context(trace, result, role)
                card["analyst_context"] = context_for_analysis.model_dump()
                saved_analysis = (
                    run.get("business_analyses", {})
                    .get(version, {})
                    .get(pair["pair_id"], {})
                    .get(role)
                )
                if saved_analysis:
                    card["business_analysis"] = _checked_analysis(
                        saved_analysis, context_for_analysis
                    )
            except (ValueError, KeyError, TypeError):
                card["business_analysis"]["status"] = (
                    "unsupported_experimental_role"
                    if role == "operations"
                    else "context_unavailable"
                )
        tiers[tier].append(card)
    tiers = {key: _diverse_order(cards) for key, cards in tiers.items()}
    return {
        "schema_version": "personalized-experimental-feed/1",
        "run_id": run["run_id"],
        "company_id": run["company_id"],
        "role": role,
        "decision_version": version,
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
        "published": False,
        "inference_attempts": 0,
        "tiers": tiers,
        "counts": {key: len(cards) for key, cards in tiers.items()},
        "economic_topics": dict(
            Counter(c["economic_category"] for c in tiers["supported_relevance"])
        ),
        "applicability_fingerprint": fingerprint(
            [
                (c["trace_pair_id"], c["decision"], c["tier"])
                for key in sorted(tiers)
                for c in sorted(tiers[key], key=lambda c: c["trace_pair_id"])
            ]
        ),
        "empty_reason": None
        if tiers["supported_relevance"]
        else "Нет поддержанных проверкой связей в выбранном слое. Исследовательские пары доступны отдельно.",
    }
