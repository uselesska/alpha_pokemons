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
    status: Literal["supported", "hypothesis", "question"]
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
