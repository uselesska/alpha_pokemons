from typing import Literal

from pydantic import Field

from ml.news_events_v1.contracts import Assertion, Strict, Text

Role = Literal["owner", "ceo", "cfo", "chief_accountant", "treasurer"]


class Evidence(Strict):
    id: Text
    kind: Literal["news", "company", "bank"]
    text: Text
    source: dict
    assertion_status: Assertion = "uncertain"


class Context(Strict):
    schema_version: Literal["evidence-context/1"] = "evidence-context/1"
    company_id: str
    news_id: str
    role: Role
    event_type: str
    facts: list[Evidence]
    company_features: list[Evidence]
    bank_position: list[Evidence]
    data_gaps: list[str]
    hypotheses: list[str]


class Claim(Strict):
    text: Text
    evidence_ids: list[Text] = Field(min_length=1)
    feature_ids: list[Text] = Field(default_factory=list)
    status: Literal["supported", "hypothesis", "question", "action"]
    assertion_status: Assertion = "uncertain"


class Draft(Strict):
    schema_version: Literal["analysis-draft/1"] = "analysis-draft/1"
    confirmed_facts: list[Claim]
    personalized_conclusions: list[Claim]
    mechanism: list[Claim]
    consequences: list[Claim]
    risks: list[Claim]
    opportunities: list[Claim]
    actions: list[Claim]
    bank_view: list[Claim]
    assumptions: list[str]
    data_gaps: list[str]


class Finding(Strict):
    code: Text
    path: Text
    detail: Text


class SemanticReview(Strict):
    findings: list[Finding]
    decision: Literal["accept_for_review", "revise", "insufficient_evidence"]


class Gap(Strict):
    id: Text
    explanation: Text


class ContextV2(Context):
    schema_version: Literal["evidence-context/2"] = "evidence-context/2"
    gaps: list[Gap]


class Refusal(Strict):
    reason: Text
    missing_evidence: list[Text] = Field(min_length=1)
    known_fact_ids: list[Text]
    personalization_limit: Text
    needed_data: list[Text] = Field(min_length=1)


class SourceNumber(Strict):
    kind: Literal["source_percentage", "source_date", "company_effect"]
    value: Text
    evidence_id: Text
    source_quote: Text
    mention: Text
    occurrence: int = Field(ge=0)


class ClaimV2(Claim):
    source_numbers: list[SourceNumber] = Field(default_factory=list)


class DraftV2(Draft):
    schema_version: Literal["analysis-draft/2"] = "analysis-draft/2"
    confirmed_facts: list[ClaimV2]
    personalized_conclusions: list[ClaimV2]
    mechanism: list[ClaimV2]
    consequences: list[ClaimV2]
    risks: list[ClaimV2]
    opportunities: list[ClaimV2]
    actions: list[ClaimV2]
    bank_view: list[ClaimV2]
    outcome: Literal["substantive_analysis", "insufficient_evidence"]
    acknowledged_gap_ids: list[Text]
    uncertainty: list[Text]
    refusal: Refusal | None


def parse_context(value):
    contract = (
        ContextV2 if value.get("schema_version") == "evidence-context/2" else Context
    )
    return contract.model_validate(value)
