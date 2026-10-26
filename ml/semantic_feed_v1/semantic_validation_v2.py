"""Offline, conservative semantic-validation/2 overlays; semantic/1 stays frozen.

This is a reviewed, narrow employer/minimum-wage recovery rule, not a general
natural-language entailment engine. Unrecognized recovery premises/channels fail closed; frozen v1 successes remain unchanged.
"""

import copy
import hashlib
import json
import re
from pathlib import Path

from .semantic import Decision, fingerprint, validate_result

VALIDATION_VERSION = "semantic-validation/2"
RULE_VERSION = "ru-employer-mrot/1"
REGISTRY_PATH = Path(__file__).with_name("validation-v2-premises.json")
REGISTRY = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
VALIDATOR_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _principal_exposure(result, context):
    """Prove only a planning channel, never actual low wages or payroll impact."""
    cited_facts = [
        f for f in context["event_facts"] if f["id"] in result["event_evidence_refs"]
    ]
    event_refs = []
    for fact in cited_facts:
        quote = fact["quote"].casefold()
        # Russian scope and minimum-wage level must be in the same cited fact.
        # Merely mentioning a document or discussing a rate is insufficient.
        if (
            "мрот" in quote
            and "росси" in quote
            and re.search(r"повышени|достигнет|составит|увеличени", quote)
            and not re.search(
                r"отмен|опроверг|отрица|\bне\b|\bнет\b|без повышени", quote
            )
        ):
            event_refs.append(fact["id"])
    cited = [
        f
        for f in context["company_features"]
        if f["id"] in result["company_feature_refs"]
    ]
    # These are observed dataset gradations with strictly positive lower bounds.
    # 'Менее 15' includes zero and is deliberately NOT positive evidence.
    workforce = [
        f["id"]
        for f in cited
        if f["path"]
        in ("raw.AMOUNT_WORKERS_FNS_GRADATION", "raw.AMOUNT_WORKERS_SPARK_GRADATION")
        and f["value"].strip() in ("16-100", "101-250", "Более 251")
    ]
    # Explicit reviewed dataset jurisdiction values; a generic/nonempty REGION
    # or a Cyrillic city name is not sufficient proof of Russian jurisdiction.
    jurisdiction = [
        f["id"]
        for f in cited
        if f["path"] == "raw.REGION"
        and f["value"].strip() in ("Москва", "Санкт-Петербург")
    ]
    if not event_refs or not workforce or not jurisdiction:
        raise ValueError("principal_exposure_not_verified")
    return {
        "rule_version": RULE_VERSION,
        "subject": "Russian minimum-wage planning for an observed employer",
        "event_evidence_refs": event_refs,
        "company_feature_refs": workforce + jurisdiction,
        "effect_established": False,
        "limitations": [
            "Registered jurisdiction is observed; operating geography is unknown.",
            "Positive workforce gradation is historical, not current headcount.",
            "Low-paid employees, enacted measure and actual payroll effect are unknown.",
        ],
    }


def validate_result_v2(raw, context):
    """Return a separate versioned overlay; never overwrite the saved decision.

    Exact previously reviewed premise wordings are classified by an auditable
    registry. A new wording requires review; substring guesses cannot silently
    convert an invented principal exposure into an ordinary condition.
    """
    original = Decision.model_validate_json(raw).model_dump()
    result = copy.deepcopy(original)
    principal = None
    classifications = []
    changes = []
    try:
        validate_result(raw, context)
        needs_recovery = False
    except ValueError:
        needs_recovery = True
    if needs_recovery and original["decision"] in ("direct", "supported_conditional"):
        # Validate identities, refs, active flags, modality and event status with
        # the frozen guard first. Only its blanket premise rejection is removed
        # in this temporary copy; all other checks remain mandatory.
        probe = copy.deepcopy(original)
        probe["unsupported_premises"] = []
        validate_result(json.dumps(probe, ensure_ascii=False), context)
        principal = _principal_exposure(original, context)
        # This rule never proves direct effects, even for an announced measure.
        if original["decision"] != "supported_conditional":
            raise ValueError("minimum_wage_effect_requires_conditions")
        for premise in original["unsupported_premises"]:
            category = REGISTRY["premises"].get(premise)
            if category is None:
                raise ValueError("unreviewed_principal_or_realization_premise")
            classifications.append(
                {
                    "premise": premise,
                    "classification": "realization_condition",
                    "category": category,
                }
            )
        for premise in original["unsupported_premises"]:
            if premise not in result["realization_conditions"]:
                result["realization_conditions"].append(premise)
            if premise not in result["missing_evidence"]:
                result["missing_evidence"].append(premise)
        result["unsupported_premises"] = []
        # Do not forward invented sector wage bands/labour intensity/materiality
        # from the raw model narrative. Build only the proven minimal channel.
        result["economic_bridge"] = (
            "В источнике сообщается о будущем уровне МРОТ в России; исходная "
            f"модальность события: {context['event_modality']}. В профиле компании "
            "подтверждены положительный диапазон числа работников и российский "
            "регион регистрации. Это основание для условного планирования: если "
            "мера вступит в силу, будет применима к работодателю и затронет оплату "
            "его работников, могут измениться расходы на оплату труда. Наличие "
            "низких зарплат, действующий размер фонда оплаты труда, финансовый "
            "эффект и его величина не установлены."
        )
        result["short_rationale"] = (
            "Подтверждена связь темы МРОТ с наблюдаемым работодателем; применение "
            "меры и фактический эффект остаются неизвестными условиями."
        )
        result["company_feature_refs"] = principal["company_feature_refs"]
        result["event_evidence_refs"] = principal["event_evidence_refs"]
        required_conditions = [
            "Необходимо подтвердить принятие меры, сроки и применимость к компании.",
            "Необходимо подтвердить актуальную численность и распределение зарплат работников.",
            "Фактический эффект и его величина требуют данных компании; они не установлены.",
        ]
        result["realization_conditions"] += required_conditions
        result["missing_evidence"] += required_conditions
        changes = [
            "Classified only explicitly reviewed ordinary unknowns as realization conditions.",
            "Preserved all raw unknowns in conditions and missing evidence.",
            "Replaced model narrative with a minimal grounded conditional planning channel.",
            "Excluded unsupported sector wage assumptions and quantitative impact claims.",
        ]
    validate_result(json.dumps(result, ensure_ascii=False), context)
    return {
        "validation_version": VALIDATION_VERSION,
        "result": result,
        "error": None,
        "raw_decision": original["decision"],
        "principal_exposure": principal,
        "premise_classification": classifications,
        "changes": changes,
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
        "provenance": {
            "raw_fingerprint": fingerprint(raw),
            "context_fingerprint": fingerprint(context),
            "premise_registry_fingerprint": fingerprint(REGISTRY),
            "rule_version": RULE_VERSION,
            "validator_code_sha256": VALIDATOR_SHA256,
        },
    }


def revalidate_trace(trace):
    """Replay an immutable cache trace, verifying its request/context identity."""
    context = trace["identity"]["context"]
    if (
        fingerprint(trace["identity"]) != trace["cache_key"]
        or trace.get("context", context) != context
        or fingerprint(trace["raw_response"]) != trace["raw_fingerprint"]
    ):
        raise ValueError("semantic_trace_integrity_mismatch")
    try:
        old_result = validate_result(trace["raw_response"], context)
    except ValueError:
        old_result = None
    if old_result != trace["result"] or bool(trace["error"]) != (old_result is None):
        raise ValueError("frozen_validation_result_mismatch")
    try:
        overlay = validate_result_v2(trace["raw_response"], context)
    except ValueError as exc:
        overlay = {
            "validation_version": VALIDATION_VERSION,
            "result": None,
            "error": str(exc) if type(exc) is ValueError else "decision_schema_invalid",
            "principal_exposure": None,
            "premise_classification": [],
            "changes": [],
            "reviewer_status": "ai_assisted_pending_review",
            "independent_human": False,
            "provenance": {
                "raw_fingerprint": trace["raw_fingerprint"],
                "context_fingerprint": fingerprint(context),
                "premise_registry_fingerprint": fingerprint(REGISTRY),
                "rule_version": RULE_VERSION,
                "validator_code_sha256": VALIDATOR_SHA256,
            },
        }
    overlay["provenance"].update(
        cache_key=trace["cache_key"],
        frozen_result_fingerprint=fingerprint(trace["result"]),
    )
    overlay["frozen_result"] = copy.deepcopy(trace["result"])
    overlay["frozen_error"] = trace["error"]
    return overlay
