"""Compact proposal format: the server owns quotes and chain connectivity.

V2 remains replayable unchanged. V3 removes fields the model otherwise has to
copy twice (source text, translated root labels, previous-hop labels).
"""

import re
from types import SimpleNamespace
from typing import Annotated, Literal

from pydantic import Field

from ..contracts import Condition, Strict
from .contracts import ShortText
from .grounding import (
    FEATURES,
    PROMPT,
    Direction,
    GroundingError,
    check_chain,
    check_trigger,
)

VERSION = "event-impact-light/3"
VALIDATION_VERSION = "light-grounding/3.1"
SYSTEM = (
    PROMPT.replace(
        "For EACH proposal select a minimal continuous source trigger_quote and its evidence_ref.\nIdentify the changed measure literally in that quote.",
        "For EACH proposal select trigger.evidence_ref from the supplied facts. Server owns the literal source text.",
    ).replace(
        "with quantities, direction,\npositive/negative/unknown relationship, economic rationale and condition codes.",
        "with quantities, direction,\npositive/negative/unknown relationship and economic rationale. Conditions apply to the whole mechanism.",
    )
    + """
Compact format/3: root JSON has exactly hypotheses, information_gaps, data_to_find.
Do not output quote, measure, from_quantity, from_direction or condition_codes.
trigger.evidence_ref selects an existing fact: server copies the original quote.
Each ordered step has only quantity, direction, relationship, rationale. The server
connects the root fact to step 1 and each step to the previous step. State conditions
once in applicability_conditions and realization_conditions, not as duplicate codes.
All quantities after the trigger are hypothetical economic consequences, not facts.
Use only enum values from the schema. Do not replace an absent exposure with a generic
bank product: RKO alone does not establish grain trading or a relationship with the
named failed institution. Use activity/payment sectors when relevant; specific trading
relationships, contracts and product exposures remain explicit data_to_find.
"""
)


class Trigger(Strict):
    evidence_ref: str
    direction: Literal["increase", "decrease", "unchanged", "restriction", "change"]
    kind: Literal["change", "announcement", "forecast_revision", "background"]
    modality: Literal[
        "occurred", "announced", "proposed", "forecast", "opinion", "uncertain"
    ]


class Step(Strict):
    quantity: Annotated[str, Field(min_length=1, max_length=400)]
    direction: Direction
    relationship: Literal["positive", "negative", "unknown"]
    rationale: Annotated[str, Field(min_length=1, max_length=400)]


class Proposal(Strict):
    channel: str = Field(pattern=r"^[a-z][a-z0-9_]{1,79}$")
    trigger: Trigger
    steps: list[Step] = Field(min_length=1, max_length=3)
    target_features: list[str] = Field(min_length=1, max_length=15)
    applicability_conditions: list[Condition] = Field(min_length=1, max_length=15)
    realization_conditions: list[Condition] = Field(min_length=1, max_length=15)
    possible_exclusions: list[ShortText] = Field(max_length=15)
    information_gaps: list[ShortText] = Field(max_length=15)
    data_to_find: list[ShortText] = Field(max_length=15)
    evidence_refs: list[str] = Field(min_length=1, max_length=20)


class Response(Strict):
    hypotheses: list[dict] = Field(max_length=3)
    information_gaps: list[ShortText] = Field(max_length=15)
    data_to_find: list[ShortText] = Field(max_length=15)


def checked(raw, catalog):
    proposal = Proposal.model_validate(raw)
    ref = catalog.get(proposal.trigger.evidence_ref)
    if ref is None:
        raise GroundingError("trigger_reference_missing")
    # Source text is copied in full from validated input, never regenerated.
    trigger = SimpleNamespace(
        **proposal.trigger.model_dump(), quote=ref.quote, measure="source:" + ref.ref_id
    )
    canonicalized_forecast = trigger.kind == "forecast_revision" and bool(
        re.search(
            r"прогноз\w*|forecast\w*|projected|ожидается", ref.quote, re.IGNORECASE
        )
    )
    modality_corrected = canonicalized_forecast and trigger.modality != "forecast"
    if canonicalized_forecast:
        trigger.modality = "forecast"
    check_trigger(trigger, catalog, proposal.evidence_refs, literal_measure=False)
    if not set(proposal.target_features) <= FEATURES.keys():
        raise GroundingError("unavailable_profile_feature")
    codes = [
        c.code
        for c in proposal.applicability_conditions + proposal.realization_conditions
    ]
    previous, direction, hops = trigger.measure, proposal.trigger.direction, []
    for step in proposal.steps:
        hops.append(
            SimpleNamespace(
                from_quantity=previous,
                from_direction=direction,
                to_quantity=step.quantity,
                to_direction=step.direction,
                relationship=step.relationship,
                rationale=step.rationale,
                condition_codes=codes,
            )
        )
        previous, direction = step.quantity, step.direction
    chain = check_chain(
        trigger.measure, trigger.direction, hops, set(codes), render_codes=False
    )
    data = proposal.model_dump(exclude={"trigger", "steps", "data_to_find"})
    data.update(
        trigger_direction=trigger.direction,
        causal_chain=chain,
        information_gaps=list(
            dict.fromkeys(
                proposal.information_gaps
                + proposal.data_to_find
                + (
                    [
                        "Модальность привязана к процитированному прогнозу; объявление пересмотра не подтверждает реализацию прогноза."
                    ]
                    if modality_corrected
                    else []
                )
            )
        ),
    )
    return data, trigger.modality


def response_format(request):
    if request["prompt_version"] != VERSION:
        return {"type": "json_object"}
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "impact_light_v3",
            "strict": True,
            "schema": request["response_schema"],
        },
    }
