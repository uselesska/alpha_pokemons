"""Untrusted model proposals and grounded stage-2 results."""

from typing import Annotated, Literal

from pydantic import Field

from ..contracts import Condition, Hypothesis, Strict

ShortText = Annotated[str, Field(min_length=1, max_length=1200)]


class Proposal(Strict):
    channel: str = Field(pattern=r"^[a-z][a-z0-9_]{1,79}$")
    trigger_direction: Literal[
        "increase", "decrease", "unchanged", "restriction", "change"
    ]
    causal_chain: list[ShortText] = Field(min_length=2, max_length=5)
    target_features: list[ShortText] = Field(min_length=1, max_length=15)
    applicability_conditions: list[Condition] = Field(min_length=1, max_length=15)
    realization_conditions: list[Condition] = Field(min_length=1, max_length=15)
    possible_exclusions: list[ShortText] = Field(max_length=15)
    information_gaps: list[ShortText] = Field(max_length=15)
    evidence_refs: list[str] = Field(min_length=1, max_length=20)


class Response(Strict):
    # Validate proposals independently: a malformed neighbor cannot erase valid ones.
    hypotheses: list[dict] = Field(max_length=20)
    information_gaps: list[ShortText] = Field(max_length=15)


class LightResult(Strict):
    schema_version: Literal["impact-light-result/1"] = "impact-light-result/1"
    artifact_id: str
    event_id: str
    event_version: int
    input_fingerprint: str
    request_key: str
    model: str
    prompt_version: str
    execution_mode: Literal["disabled", "fixture_replay", "live"]
    status: Literal[
        "disabled", "pending", "complete", "partial", "failed", "needs_review"
    ]
    reason: str | None
    hypotheses: list[Hypothesis]
    rejected: list[dict]
    information_gaps: list[str]


class CombinedResult(Strict):
    schema_version: Literal["impact-discovery-combined/1"] = (
        "impact-discovery-combined/1"
    )
    artifact_id: str
    event_id: str
    event_version: int
    input_fingerprint: str
    rules_artifact_id: str
    light_artifact_id: str
    light_status: str
    execution_mode: str
    coverage: Literal["rules_only", "rules_and_light", "rules_and_partial_light"]
    merge_policy: Literal["exact-mechanism-conditions/1"] = (
        "exact-mechanism-conditions/1"
    )
    hypotheses: list[Hypothesis]
    duplicate_proposals_removed: int
    warnings: list[str]
