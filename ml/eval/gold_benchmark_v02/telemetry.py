"""Offline Gold telemetry and denominators, independent of production logs."""

from collections import Counter
from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[str, Field(min_length=1)]
StageName = Literal[
    "extraction", "discovery", "semantic", "analyst", "gate", "critic", "publication"
]
SemanticVerdict = Literal["positive", "negative", "abstained"]
ReviewLabel = Literal["yes", "no", "unknown"]
SemanticGrade = Literal[0, 1, 2, 3, "unknown"]
Route = Literal["high", "review", "reserve", "outside"]
ROUTES = ("high", "review", "reserve", "outside")
VERDICTS = ("positive", "negative", "abstained")
HTTP_OUTCOMES = ("ok", "http_error", "invalid", "timeout", "unknown")


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Stage(Record):
    stage_id: Identifier
    input_id: Identifier
    stage: StageName
    state: Literal["not_started", "started", "completed", "failed", "skipped"]
    reason: Identifier | None = None
    semantic_verdict: SemanticVerdict | None = None
    enqueued_at: AwareDatetime | None = None
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None
    local_latency_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    cache_lookup: Literal["hit", "miss", "error", "not_applicable"] | None = None

    @model_validator(mode="after")
    def check_verdict(self):
        times = [
            value
            for value in (self.enqueued_at, self.started_at, self.finished_at)
            if value is not None
        ]
        if times != sorted(times):
            raise ValueError("invalid stage timestamp order")
        if self.state in {"not_started", "failed", "skipped"} and not self.reason:
            raise ValueError("uncompleted stage requires a reason")
        if (self.stage == "semantic" and self.state == "completed") != (
            self.semantic_verdict is not None
        ):
            raise ValueError("only a completed Semantic stage carries a verdict")
        return self


class Attempt(Record):
    attempt_id: Identifier
    stage_id: Identifier
    dispatch: Literal["sent", "not_sent", "unknown"]
    http_outcome: Literal["ok", "http_error", "invalid", "timeout", "unknown"] | None
    schema_result: Literal["valid", "invalid"] | None = None
    latency_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    tokens: Annotated[int, Field(ge=0)] | None = None
    model: Identifier | None = None
    reasoning_effort: Identifier | None = None
    max_tokens: Annotated[int, Field(gt=0)] | None = None
    http_status: Annotated[int, Field(ge=100, le=599)] | None = None
    finish_reason: Identifier | None = None
    input_tokens: Annotated[int, Field(ge=0)] | None = None
    completion_tokens: Annotated[int, Field(ge=0)] | None = None
    reasoning_tokens_in_completion: Annotated[int, Field(ge=0)] | None = None
    dispatched_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_observations(self):
        if (
            self.dispatched_at
            and self.finished_at
            and self.finished_at < self.dispatched_at
        ):
            raise ValueError("invalid HTTP timestamp order")
        if self.reasoning_tokens_in_completion is not None and (
            self.completion_tokens is None
            or self.reasoning_tokens_in_completion > self.completion_tokens
        ):
            raise ValueError("reasoning tokens must be within measured completion")
        if (
            self.tokens is not None
            and self.input_tokens is not None
            and self.completion_tokens is not None
            and self.tokens != self.input_tokens + self.completion_tokens
        ):
            raise ValueError("total token count disagrees with input plus completion")
        if self.dispatch == "unknown" and self.http_outcome != "unknown":
            raise ValueError("uncertain dispatch requires unknown HTTP outcome")
        if (self.dispatch == "not_sent") != (self.http_outcome is None):
            raise ValueError(
                "HTTP outcome must be recorded only for sent or uncertain attempts"
            )
        if self.schema_result is not None and self.http_outcome != "ok":
            raise ValueError("schema result requires a gateway OK envelope")
        if self.dispatch != "sent" and (
            any(
                value is not None
                for value in (
                    self.latency_ms,
                    self.tokens,
                    self.http_status,
                    self.finish_reason,
                    self.input_tokens,
                    self.completion_tokens,
                    self.reasoning_tokens_in_completion,
                )
            )
        ):
            raise ValueError("measured HTTP usage requires a confirmed send")
        return self


class Job(Record):
    job_id: Identifier
    input_id: Identifier
    state: Literal["not_started", "queued", "running", "succeeded", "failed", "skipped"]
    reason: Identifier | None = None

    @model_validator(mode="after")
    def check_reason(self):
        if self.state in {"not_started", "failed", "skipped"} and not self.reason:
            raise ValueError("uncompleted job requires a reason")
        return self


class Card(Record):
    card_id: Identifier
    job_id: Identifier
    story_id: Identifier
    company_id: Identifier
    role: Identifier
    channel: Identifier
    material_revision: Identifier
    state: Literal["created", "published"]

    def opportunity(self):
        return (
            self.story_id,
            self.company_id,
            self.role,
            self.channel,
            self.material_revision,
        )


def index(records, key):
    ids = {getattr(record, key): record for record in records}
    if len(ids) != len(records):
        raise ValueError(f"duplicate {key}")
    return ids


def rate(numerator: int, denominator: int):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def observed_total(values):
    observed = [value for value in values if value is not None]
    return {
        "known_total": sum(observed) if observed else None,
        "observed": len(observed),
        "missing": len(values) - len(observed),
    }


class Telemetry(Record):
    """Observation ledger. Input lists include the full stage and job plan."""

    stages: list[Stage]
    attempts: list[Attempt]
    jobs: list[Job]
    cards: list[Card]

    @model_validator(mode="after")
    def check_references(self):
        stages = index(self.stages, "stage_id")
        jobs = index(self.jobs, "job_id")
        index(self.attempts, "attempt_id")
        index(self.cards, "card_id")
        for attempt in self.attempts:
            stage = stages.get(attempt.stage_id)
            if stage is None or (
                stage.state in {"not_started", "skipped"}
                and attempt.dispatch != "not_sent"
            ):
                raise ValueError("attempt must refer to a compatible planned stage")
        for card in self.cards:
            job = jobs.get(card.job_id)
            if job is None or job.state != "succeeded":
                raise ValueError("card must refer to a successful job")
        return self

    def summary(self):
        sent = [attempt for attempt in self.attempts if attempt.dispatch == "sent"]
        http = Counter(attempt.http_outcome for attempt in sent)
        schemas = Counter(attempt.schema_result for attempt in sent)
        semantic = [stage for stage in self.stages if stage.stage == "semantic"]
        stage_states = Counter(stage.state for stage in self.stages)
        job_states = Counter(job.state for job in self.jobs)
        lookups = Counter(stage.cache_lookup for stage in self.stages)
        return {
            "planned_stages": len(self.stages),
            "stage_states": dict(stage_states),
            "semantic_terminal_verdicts": rate(
                sum(stage.semantic_verdict is not None for stage in semantic),
                len(semantic),
            ),
            "semantic_verdict_counts": {
                verdict: sum(stage.semantic_verdict == verdict for stage in semantic)
                for verdict in VERDICTS
            },
            "physical_attempts_confirmed": len(sent),
            "dispatch_unknown": sum(
                attempt.dispatch == "unknown" for attempt in self.attempts
            ),
            "not_sent": sum(
                attempt.dispatch == "not_sent" for attempt in self.attempts
            ),
            "http_outcomes_confirmed_attempts": {
                state: http[state] for state in HTTP_OUTCOMES
            },
            "gateway_ok": rate(http["ok"], len(sent)),
            "schema_valid_on_confirmed_attempts": rate(schemas["valid"], len(sent)),
            "schema_valid_among_checked": rate(
                schemas["valid"], schemas["valid"] + schemas["invalid"]
            ),
            "schema_invalid": schemas["invalid"],
            "schema_not_checked": schemas[None],
            "latency_ms_confirmed_attempts": observed_total(
                [attempt.latency_ms for attempt in sent]
            ),
            "tokens_confirmed_attempts": observed_total(
                [
                    attempt.tokens
                    if attempt.tokens is not None
                    else attempt.input_tokens + attempt.completion_tokens
                    if attempt.input_tokens is not None
                    and attempt.completion_tokens is not None
                    else None
                    for attempt in sent
                ]
            ),
            "cache_hit_rate_recorded_lookups": rate(
                lookups["hit"], sum(lookups[s] for s in ("hit", "miss", "error"))
            ),
            "cache_lookup_unspecified": lookups[None],
            "local_gate_latency_ms": observed_total(
                [
                    stage.local_latency_ms
                    for stage in self.stages
                    if stage.stage == "gate"
                ]
            ),
            "finish_reasons": dict(
                Counter(
                    attempt.finish_reason
                    for attempt in sent
                    if attempt.finish_reason is not None
                )
            ),
            "planned_jobs": len(self.jobs),
            "job_states": dict(job_states),
            "successful_jobs": rate(job_states["succeeded"], len(self.jobs)),
            "cards": len(self.cards),
            "unique_card_opportunities": len(
                {card.opportunity() for card in self.cards}
            ),
            "published_cards": sum(card.state == "published" for card in self.cards),
            "unique_published_opportunities": len(
                {card.opportunity() for card in self.cards if card.state == "published"}
            ),
        }


def discovery_metrics(labels: Mapping[str, ReviewLabel], routes: Mapping[str, Route]):
    """Measure retained review-worthy pairs relative to independent Discovery gold."""
    if set(routes) - set(labels) or not set(routes.values()) <= set(ROUTES):
        raise ValueError("invalid Discovery prediction")
    if not set(labels.values()) <= {"yes", "no", "unknown"}:
        raise ValueError("invalid Discovery label")
    counts = Counter(labels.values())
    result = {}
    for name, selected_routes in (
        ("high", {"high"}),
        ("high_review", {"high", "review"}),
    ):
        selected = [
            labels[pair] for pair, route in routes.items() if route in selected_routes
        ]
        positive = selected.count("yes")
        result[name] = {
            "precision": rate(positive, len(selected) - selected.count("unknown")),
            "recall": rate(positive, counts["yes"]),
            "selected_unknown": selected.count("unknown"),
        }
    route_counts = Counter(routes.values())
    result["route_counts"] = {route: route_counts[route] for route in ROUTES}
    result["unknown_labels"] = rate(counts["unknown"], len(labels))
    result["missing_predictions"] = rate(len(labels) - len(routes), len(labels))
    return result


def semantic_metrics(
    labels: Mapping[str, SemanticGrade], verdicts: Mapping[str, SemanticVerdict]
):
    """Separate successful classifications, abstention and incomplete planned pairs."""
    if set(verdicts) - set(labels) or not set(verdicts.values()) <= set(VERDICTS):
        raise ValueError("invalid Semantic verdict")
    if any(
        label != "unknown" and (type(label) is not int or label not in range(4))
        for label in labels.values()
    ):
        raise ValueError("invalid Semantic grade")

    gold_positive = {pair for pair, grade in labels.items() if grade in {2, 3}}
    known = {pair for pair, grade in labels.items() if grade != "unknown"}
    positive = {pair for pair, verdict in verdicts.items() if verdict == "positive"}
    classified = {pair for pair, verdict in verdicts.items() if verdict != "abstained"}
    true_positive = len(positive & gold_positive)
    return {
        "precision": rate(true_positive, len(positive & known)),
        "recall_on_classified": rate(true_positive, len(classified & gold_positive)),
        "operational_recall": rate(true_positive, len(gold_positive)),
        "unknown_labels": rate(len(labels) - len(known), len(labels)),
        "positive_on_unknown_labels": len(positive - known),
        "abstentions": rate(len(verdicts) - len(classified), len(labels)),
        "missing_terminal_verdicts": rate(len(labels) - len(verdicts), len(labels)),
    }
