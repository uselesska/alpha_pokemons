"""Opt-in evidence overlay; Gate4 and immutable Analyst responses stay unchanged.

Only observed worker *ranges* are added. Calculations and financial effects still
fail closed. This is a provenance check, never a replacement for Critic7.
"""

import json
import re
from typing import Literal

from pydantic import Field

from ml.news_events_v1.contracts import Strict, Text
from ml.semantic_feed_v1.semantic import fingerprint

from .contracts import Finding
from .engine import input_fingerprint, numeric_inference, verify

GATE_VERSION = "quality-gate/5"
WORKER_COLUMNS = {
    "AMOUNT_WORKERS_FNS_GRADATION",
    "AMOUNT_WORKERS_SPARK_GRADATION",
}
WORKER_MENTION = re.compile(
    r"(?:численностью(?: в диапазоне)?|со штатом в градации|"
    r"(?:со )?штат(?:ом)? в диапазоне|работодатель в градации) "
    r"(?P<range>\d+[–-]\d+) (?:работников|человек)"
)
# Reviewed source-modality cautions only; new wording requires explicit review.
BACKGROUND_RISKS = {
    "Риск планирования на основе прогноза, который может не быть реализован в заявленном виде, уровне или сроки: событие является прогнозом официального лица, а не принятой нормой.": "forecast",
    "Риск неопределённости: событие пока существует только как объявление о сроках без указанного источника и подтверждённых дат, поэтому планирование на его основе может оказаться преждевременным.": "announced",
    "Риск планирования на основе объявления: мера ещё не является вступившим в силу законом, сроки и итоговые параметры могут измениться, поэтому опора на событие в текущей модальности может привести к преждевременным решениям.": "announced",
}


class CompanyRange(Strict):
    path: Text
    evidence_id: Text
    mention: Text
    occurrence: int = Field(ge=0)
    unit: Literal["observed_worker_count_range"] = "observed_worker_count_range"


class BackgroundScope(Strict):
    path: Text
    reviewed_text: Text
    display_label: Literal["Общий фон — не персональный риск компании"] = (
        "Общий фон — не персональный риск компании"
    )


class EvidenceOverlay(Strict):
    schema_version: Literal["analysis-evidence-overlay/1"] = (
        "analysis-evidence-overlay/1"
    )
    context_fingerprint: Text
    draft_fingerprint: Text
    company_ranges: list[CompanyRange] = Field(default_factory=list)
    background: list[BackgroundScope] = Field(default_factory=list)
    reviewer_status: Literal["ai_assisted_pending_review"] = (
        "ai_assisted_pending_review"
    )
    independent_human: Literal[False] = False


def build_saved_overlay(context, draft):
    """Annotate reviewed saved patterns, without rewriting any Analyst text."""
    ranges = []
    background = []
    for section in ("personalized_conclusions", "mechanism", "consequences", "risks", "opportunities", "actions"):
        for index, claim in enumerate(getattr(draft, section)):
            path = f"{section}.{index}"
            for match in WORKER_MENTION.finditer(claim.text):
                for feature in context.company_features:
                    try:
                        field = json.loads(feature.text)
                    except ValueError:
                        continue
                    if (
                        field.get("path", "").removeprefix("raw.") in WORKER_COLUMNS
                        and field.get("value") == match["range"].replace("–", "-")
                        and feature.id in claim.feature_ids
                    ):
                        mention = match.group()
                        occurrences = list(re.finditer(re.escape(mention), claim.text))
                        occurrence = next(i for i, found in enumerate(occurrences) if found.start() == match.start())
                        ranges.append(CompanyRange(path=path, evidence_id=feature.id, mention=mention, occurrence=occurrence))
            if section == "risks" and claim.text in BACKGROUND_RISKS:
                background.append(BackgroundScope(path=path, reviewed_text=claim.text))
    return EvidenceOverlay(
        context_fingerprint=input_fingerprint(context),
        draft_fingerprint=fingerprint(draft.model_dump()),
        company_ranges=ranges, background=background,
    )


def _claim(draft, path):
    section, index = path.split(".")
    if section not in (
        "personalized_conclusions", "mechanism", "consequences", "risks",
        "opportunities", "actions",
    ) or not index.isdigit():
        raise ValueError("invalid_claim_path")
    return getattr(draft, section)[int(index)]


def _range_verified(context, claim, citation, profile):
    features = {f.id: f for f in context.company_features}
    feature = features.get(citation.evidence_id)
    if (
        profile.get("company_id") != context.company_id
        or feature is None
        or feature.kind != "company"
        or citation.evidence_id not in claim.evidence_ids
        or citation.evidence_id not in claim.feature_ids
    ):
        return False
    try:
        field = json.loads(feature.text)
        column = field["path"].removeprefix("raw.")
        value = field["value"]
        source = feature.source
        if (
            column not in WORKER_COLUMNS
            or field["path"] != "raw." + column
            or feature.id != f"profile:{context.company_id}:raw.{column}"
            or source != profile["provenance"]["raw"][column]
            or source.get("kind") != "raw"
            or source.get("column") != column
            or not re.fullmatch(r"[0-9a-f]{64}", source.get("sha256", ""))
            or not isinstance(source.get("source_row"), int)
            or source["source_row"] < 2
            or source.get("file") != "df_Uid_data_hack.csv"
            or profile["raw"][column] != value
            or not isinstance(value, str)
        ):
            return False
        match = WORKER_MENTION.fullmatch(citation.mention)
        if not match or match["range"].replace("–", "-") != value:
            return False
        low, high = map(int, value.split("-"))
        if not 0 < low <= high:
            return False
        occurrences = list(re.finditer(re.escape(citation.mention), claim.text))
        return citation.occurrence < len(occurrences)
    except (KeyError, TypeError, ValueError):
        return False


def _principal_verified(context, semantic_trace):
    if not semantic_trace:
        return False
    from ml.semantic_feed_v1.personalized import analyst_context
    from ml.semantic_feed_v1.semantic_validation_v2 import revalidate_trace

    try:
        validated = revalidate_trace(semantic_trace)
        result = validated["result"]
        return bool(
            not validated["error"]
            and validated["principal_exposure"]
            and result["decision"] == "supported_conditional"
            and analyst_context(semantic_trace, result, context.role) == context
        )
    except (KeyError, TypeError, ValueError):
        return False


def verify_v5(context, draft, *, profile, overlay, semantic_trace=None):
    """Return findings after narrowly checking versioned, per-mention evidence.

    The supplied profile is a trusted canonical snapshot, not model output. Its
    declared CSV provenance is matched exactly; raw CSV bytes are not reverified.
    Background scope is an explicit reviewed annotation and MUST be rendered
    with its display_label; it cannot justify a principal economic bridge.
    """
    original = verify(context, draft)
    if (
        overlay.context_fingerprint != input_fingerprint(context)
        or overlay.draft_fingerprint != fingerprint(draft.model_dump())
    ):
        return original + [Finding(
            code="overlay_identity_mismatch", path="overlay",
            detail="Overlay must bind the exact context and unchanged draft",
        )]
    findings = []
    masked = {}
    for number in overlay.company_ranges:
        try:
            claim = _claim(draft, number.path)
            valid = _range_verified(context, claim, number, profile)
        except (ValueError, IndexError):
            valid = False
        if not valid:
            findings.append(Finding(
                code="invalid_company_numeric_provenance", path=number.path,
                detail="Exact cited snapshot range, worker unit and attribution required",
            ))
            continue
        if number.path not in masked:
            masked[number.path] = claim.model_copy(deep=True)
        # Mask the precise occurrence only. Other numbers/effects remain checked.
        matches = list(re.finditer(re.escape(number.mention), claim.text))
        span = matches[number.occurrence].span()
        text = masked[number.path].text
        masked[number.path].text = text[:span[0]] + " " * (span[1]-span[0]) + text[span[1]:]
    accepted_background = set()
    for scope in overlay.background:
        try:
            claim = _claim(draft, scope.path)
            valid = (
                scope.path.startswith("risks.")
                and scope.reviewed_text == claim.text
                and not claim.feature_ids
                and claim.status == "hypothesis"
                and claim.text in BACKGROUND_RISKS
                and any(
                    fact.id in claim.evidence_ids
                    and fact.assertion_status == BACKGROUND_RISKS[claim.text]
                    for fact in context.facts
                )
                and _principal_verified(context, semantic_trace)
            )
        except (ValueError, IndexError):
            valid = False
        if valid:
            accepted_background.add(scope.path)
        else:
            findings.append(Finding(
                code="unverified_background_scope", path=scope.path,
                detail="Explicit general background needs an independently verified principal bridge",
            ))
    for finding in original:
        if finding.code == "numeric_inference" and finding.path in masked:
            if not numeric_inference(context, masked[finding.path]):
                continue
        if finding.code == "missing_personalization" and finding.path in accepted_background:
            continue
        findings.append(finding)
    return findings
