"""Stage 1 boundary: read existing corpus fields; never mutate or copy the corpus."""

import hashlib
import json
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_serializer,
    model_validator,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CorpusFields(BaseModel):
    # Optional additions to the producer payload do not alter the stable fields consumed here.
    model_config = ConfigDict(extra="ignore", strict=True)


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class Fact(Strict):
    field: Literal["title", "body"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def valid_range(self):
        if self.end - self.start != len(self.quote):
            raise ValueError("fact_range_length_mismatch")
        return self


class EventPayload(CorpusFields):
    category: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=300)
    modality: Literal[
        "occurred", "announced", "proposed", "forecast", "opinion", "uncertain"
    ]
    event_date_text: str | None
    facts: list[Fact] = Field(min_length=1, max_length=30)
    uncertainty: list[str] = Field(max_length=30)


class SourcePayload(CorpusFields):
    source_id: str = Field(min_length=1, max_length=100)
    url: str
    title: str
    body: str = Field(max_length=2000000)
    published_at: str
    date_guessed: bool

    @field_validator("published_at")
    @classmethod
    def aware_date(cls, value):
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("source_timezone_required")
        return value

    @field_validator("url")
    @classmethod
    def valid_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
        ):
            raise ValueError("invalid_source_url")
        return value


class SourceReference(Strict):
    news_version_id: int = Field(gt=0)
    input_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    evidence: list[Fact] = Field(min_length=1, max_length=30)
    source: SourcePayload


class CorpusEvent(Strict):
    event_id: str = Field(min_length=1, max_length=200)
    event_version: int = Field(gt=0)
    payload: EventPayload
    source_refs: list[SourceReference] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_evidence(self):
        keys = set()
        ids = set()
        for ref in self.source_refs:
            if ref.news_version_id in ids:
                raise ValueError("duplicate_source_version")
            ids.add(ref.news_version_id)
            for fact in ref.evidence:
                text = getattr(ref.source, fact.field)
                if text[fact.start : fact.end] != fact.quote:
                    raise ValueError("source_quote_mismatch")
                keys.add((fact.field, fact.start, fact.end, fact.quote))
        for fact in self.payload.facts:
            if (fact.field, fact.start, fact.end, fact.quote) not in keys:
                raise ValueError("event_fact_without_source")
        quotes = "\n".join(f.quote for f in self.payload.facts)
        if self.payload.subject.casefold() not in quotes.casefold():
            raise ValueError("subject_without_evidence")
        if self.payload.event_date_text and self.payload.event_date_text not in quotes:
            raise ValueError("event_date_without_evidence")
        return self

    def input_fingerprint(self):
        value = self.model_dump()
        value["source_refs"] = sorted(
            value["source_refs"], key=lambda x: x["news_version_id"]
        )
        for ref in value["source_refs"]:
            ref["evidence"] = sorted(
                ref["evidence"],
                key=lambda x: (x["field"], x["start"], x["end"], x["quote"]),
            )
        return fingerprint(value)


class EvidenceReference(Strict):
    ref_id: str
    news_version_id: int
    source_input_hash: str
    source_id: str
    url: str
    published_at: str
    date_guessed: bool
    field: Literal["title", "body"]
    start: int
    end: int
    quote: str


class Condition(Strict):
    code: str
    description: str


class AffectedSector(Strict):
    """An OKVED sector the mechanism acts on; companies are bound to it by code."""

    okved: str = Field(pattern=r"^\d{2}(\.\d{1,2}){0,2}$")
    effect_on: Literal[
        "demand", "prices", "costs", "revenue", "supply", "liquidity", "regulation"
    ]
    direction: Literal["increase", "decrease", "change", "restriction", "unknown"]
    basis: str = Field(min_length=1, max_length=400)

    @field_validator("okved")
    @classmethod
    def known_division(cls, value):
        from .exposure import valid_okved

        if not valid_okved(value):
            raise ValueError("unknown_okved_division")
        return value


class MechanismOrigin(Strict):
    kind: Literal["rule", "model"]
    algorithm_version: str
    rule_id: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    request_ref: str | None = None

    @model_validator(mode="after")
    def complete_origin(self):
        if self.kind == "rule" and not self.rule_id:
            raise ValueError("rule_origin_requires_rule_id")
        if self.kind == "model" and not all(
            (self.model, self.prompt_version, self.request_ref)
        ):
            raise ValueError("model_origin_requires_auditable_receipt")
        return self


class Hypothesis(Strict):
    schema_version: Literal["impact-hypothesis/1"] = "impact-hypothesis/1"
    hypothesis_id: str
    event_id: str
    event_version: int
    channel: str
    origin: Literal["rules", "light", "both"] = "rules"
    rule_id: str | None = None
    rule_version: str | None = None
    provenance: list[MechanismOrigin] = Field(min_length=1)
    mechanism_basis: Literal[
        "authored_rule_candidate", "model_candidate", "mixed_candidate"
    ] = "authored_rule_candidate"
    review_status: Literal["not_independently_reviewed"] = "not_independently_reviewed"
    event_modality: str
    trigger_direction: Literal[
        "increase", "decrease", "unchanged", "restriction", "change"
    ]
    causal_chain: list[str] = Field(min_length=2)
    target_features: list[str] = Field(min_length=1)
    applicability_conditions: list[Condition] = Field(min_length=1)
    realization_conditions: list[Condition] = Field(min_length=1)
    possible_exclusions: list[str]
    information_gaps: list[str]
    evidence: list[EvidenceReference] = Field(min_length=1)
    effect_established: Literal[False] = False
    effect_size: None = None
    bank_materials_used: Literal[False] = False
    # Optional since event-impact-light/4. Omitted from dumps when empty, so artifacts
    # and fingerprints of earlier versions stay byte-identical.
    affected_sectors: list[AffectedSector] = Field(default_factory=list, max_length=6)

    @model_serializer(mode="wrap")
    def omit_empty_sectors(self, handler):
        data = handler(self)
        if not data.get("affected_sectors"):
            data.pop("affected_sectors", None)
        return data

    @model_validator(mode="after")
    def consistent_provenance(self):
        kinds = {p.kind for p in self.provenance}
        expected = {"rules": {"rule"}, "light": {"model"}, "both": {"rule", "model"}}[
            self.origin
        ]
        if kinds != expected:
            raise ValueError("hypothesis_origin_mismatch")
        if self.origin == "rules" and (not self.rule_id or not self.rule_version):
            raise ValueError("rule_hypothesis_requires_rule_version")
        return self


class DiscoveryResult(Strict):
    schema_version: Literal["event-discovery/1"] = "event-discovery/1"
    artifact_id: str
    event_id: str
    event_version: int
    input_fingerprint: str
    rules_version: str
    rules_fingerprint: str
    status: Literal["hypotheses_ready", "no_rule_match", "needs_review"]
    reasons: list[str]
    hypotheses: list[Hypothesis]
