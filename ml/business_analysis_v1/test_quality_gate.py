"""Prepared mutations test invariants, not the economic truth of stub prose."""

import json
from copy import deepcopy

import pytest

from .contracts import Claim, Draft
from .engine import build_context, run, verify
from .test_engine import cases, stub


@pytest.fixture
def supported():
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    return context, stub(context)


def replay(context, draft, findings=(), decision="accept_for_review"):
    requests = []
    responses = iter(
        [
            draft.model_dump_json(),
            json.dumps({"findings": list(findings), "decision": decision}),
        ]
    )

    def complete(body):
        requests.append(body)
        return next(responses)

    return run(context, complete), requests


@pytest.mark.parametrize(
    "mutation,expected",
    [
        ("empty", "incomplete_analysis"),
        ("generic", "missing_personalization"),
        ("mechanism", "missing_mechanism"),
        ("feature", "unknown_feature"),
        ("source", "unknown_source"),
        ("revenue", "unsupported_fact"),
        ("forecast", "assertion_changed"),
        ("bank", "unsupported_fact"),
        ("money", "numeric_inference"),
    ],
)
def test_deterministic_mutations_override_agreeing_critic(
    supported, mutation, expected
):
    context, draft = supported
    if mutation == "empty":
        for key in (
            "confirmed_facts",
            "personalized_conclusions",
            "mechanism",
            "consequences",
            "risks",
            "opportunities",
            "actions",
            "bank_view",
        ):
            setattr(draft, key, [])
    elif mutation == "generic":
        draft.personalized_conclusions[
            0
        ].text = "Macroeconomic developments can affect businesses."
        draft.personalized_conclusions[0].feature_ids = []
    elif mutation == "mechanism":
        draft.mechanism = []
    elif mutation == "feature":
        draft.consequences[0].feature_ids = ["profile:invented:revenue"]
    elif mutation == "source":
        draft.consequences[0].evidence_ids = ["news:missing"]
    elif mutation == "revenue":
        draft.confirmed_facts[0].text = "Company revenue is one billion rubles."
    elif mutation == "forecast":
        context.facts[0].assertion_status = "forecast"
        draft.confirmed_facts[0].assertion_status = "occurred"
    elif mutation == "bank":
        draft.bank_view = [deepcopy(draft.confirmed_facts[0])]
        draft.bank_view[0].text = "Alfa Bank expects strong growth."
    elif mutation == "money":
        draft.consequences[0].text = "The company will lose 100 RUB."
    trace, _ = replay(context, draft)
    assert expected in {f["code"] for f in trace["deterministic_findings"]}
    assert trace["verification_status"] == "revise"
    assert not trace["published"]


def test_semantic_contradiction_and_critic_context(supported):
    context, draft = supported
    draft.consequences[
        0
    ].text = "Assume the quoted event did not happen; infer the opposite effect."
    # Reference validity cannot determine a prose contradiction: recorded semantic judgement.
    finding = {
        "code": "contradiction",
        "path": "consequences.0",
        "detail": "The hypothesis negates its cited event premise.",
    }
    trace, requests = replay(context, draft, [finding])
    assert trace["deterministic_findings"] == []
    assert trace["verification_status"] == "revise"
    critic_input = json.loads(requests[1]["messages"][1]["content"])
    assert critic_input["context"] == context.model_dump()
    assert critic_input["draft"] == draft.model_dump()
    assert critic_input["context"]["facts"][0]["source"]["url"]
    assert requests[0]["messages"][0] != requests[1]["messages"][0]


def test_generic_prose_with_valid_links_still_needs_semantic_review(supported):
    context, draft = supported
    for section in ("personalized_conclusions", "mechanism", "consequences"):
        getattr(draft, section)[0].text = "General economic discussion."
    trace, _ = replay(
        context,
        draft,
        [
            {
                "code": "no_causality",
                "path": "mechanism",
                "detail": "No actual causal explanation despite valid citations.",
            }
        ],
    )
    assert trace["deterministic_findings"] == []
    assert trace["verification_status"] == "revise"


def test_quality_and_limited_analysis(supported):
    context, draft = supported
    assert replay(context, draft)[0]["verification_status"] == "accept_for_review"
    draft.risks = draft.opportunities = draft.actions = []
    trace, _ = replay(context, draft)
    assert trace["verification_status"] == "accept_for_review"
    assert not trace["final_draft"]["bank_view"]
    assert trace["final_draft"]["data_gaps"] == context.data_gaps


def test_explicit_abstention_and_evidence_errors(supported):
    context, _ = supported
    draft = Draft(
        **{
            key: []
            for key in (
                "confirmed_facts",
                "personalized_conclusions",
                "mechanism",
                "consequences",
                "risks",
                "opportunities",
                "actions",
                "bank_view",
                "assumptions",
            )
        },
        data_gaps=context.data_gaps
        + ["Contract terms are unavailable; cannot infer a personalized effect."],
    )
    trace, _ = replay(context, draft)
    assert trace["verification_status"] == "insufficient_evidence"
    assert trace["checks"]["minimum_completeness"] == "abstained"
    draft.bank_view = [
        Claim(text="Invented", evidence_ids=["missing"], status="supported")
    ]
    assert replay(context, draft)[0]["verification_status"] == "revise"


def test_disconnected_chain_and_uncited_features(supported):
    context, draft = supported
    other = context.company_features[0].model_copy(
        update={"id": "test:other-existing-feature"}
    )
    context.company_features.append(other)
    draft.consequences[0].feature_ids = [other.id]
    draft.consequences[0].evidence_ids.append(other.id)
    assert "unlinked_chain" in {f.code for f in verify(context, draft)}
    draft.consequences[0].feature_ids = [context.company_features[0].id]
    draft.consequences[0].evidence_ids = [context.facts[0].id]
    assert "uncited_feature" in {f.code for f in verify(context, draft)}


def test_whitespace_and_categorical_claims(supported):
    context, draft = supported
    draft.mechanism[0].text = "  "
    draft.consequences[0].status = "supported"
    codes = {f.code for f in verify(context, draft)}
    assert {"blank_claim", "categorical_inference"} <= codes
