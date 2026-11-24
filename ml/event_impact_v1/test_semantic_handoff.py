import copy
import json

import pytest

from ml.eval.scripts.semantic_light_ab import (
    bind_missing_identity,
    paired_outcomes,
    paired_requests,
)
from ml.event_impact_v1.light.engine import evidence_catalog
from ml.event_impact_v1.semantic_handoff import attach
from ml.event_impact_v1.test_light_guided import check, compact
from ml.fulltext_recommendations import assessment_request


def setup():
    event, p = compact()
    h = check(event, [p]).hypotheses[0]
    ref = next(iter(evidence_catalog(event).values()))
    context = {
        "event_id": event.event_id,
        "source": {
            "url": ref.url,
            "published_at": ref.published_at,
            "date_guessed": ref.date_guessed,
        },
        "event_facts": [
            {
                "id": "fact:1",
                "field": ref.field,
                "start": ref.start,
                "end": ref.end,
                "quote": ref.quote,
            }
        ],
        "company_features": [],
        "profile_fingerprint": "frozen-profile",
    }
    return context, h, ref


def test_handoff_keeps_sources_and_profiles_unchanged_and_candidates_untrusted():
    context, h, ref = setup()
    before = copy.deepcopy(context)
    augmented = attach(
        context,
        [h],
        news_version_id=ref.news_version_id,
        source_hash=ref.source_input_hash,
    )
    assert context == before
    assert augmented["company_features"] == context["company_features"]
    hypothesis = augmented["impact_research"][0]
    assert hypothesis["source_fact_ids"] == ["fact:1"]
    assert hypothesis["status"] == "untrusted_research_candidate"
    assert hypothesis["effect_established"] is False


@pytest.mark.parametrize("kind", ["event", "version", "hash", "quote", "date", "url"])
def test_wrong_binding_is_rejected_before_inference(kind):
    context, h, ref = setup()
    if kind == "event":
        context["event_id"] = "other"
    if kind == "quote":
        context["event_facts"][0]["quote"] = "not the source"
    if kind == "date":
        context["source"]["published_at"] = "2026-11-25T00:00:00+03:00"
    if kind == "url":
        context["source"]["url"] = "https://example.org/other"
    with pytest.raises(ValueError):
        attach(
            context,
            [h],
            news_version_id=ref.news_version_id,
            source_hash="wrong" if kind == "hash" else ref.source_input_hash,
            event_version=2 if kind == "version" else 1,
        )


def test_ab_has_same_prompt_and_data_except_for_research_candidates():
    context, h, ref = setup()
    augmented = attach(
        context,
        [h],
        news_version_id=ref.news_version_id,
        source_hash=ref.source_input_hash,
    )
    a, b = paired_requests(context, augmented)
    assert a["model"] == b["model"] and a["messages"][0] == b["messages"][0]
    x, y = [json.loads(r["messages"][1]["content"]) for r in (a, b)]
    assert x.pop("impact_research") == []
    assert y.pop("impact_research")
    assert x == y
    # Legacy request remains unchanged when the new input is absent.
    assert (
        "Impact research extension"
        not in assessment_request(context)["messages"][0]["content"]
    )


def test_failed_or_missing_arm_is_unknown_not_an_addition():
    cases = [{"case_id": "p", "baseline_shortlist_reasons": []}]
    rows = [{"case_id": "p", "arm": "with_light", "decision": "supported_conditional"}]
    metrics = paired_outcomes(cases, rows)
    assert (
        metrics["comparable_pairs"] == 0
        and metrics["semantic_additions_in_test_pool"] == 0
    )
    assert metrics["pairs"][0]["semantic_addition"] is None
    rows.append({"case_id": "p", "arm": "baseline", "decision": "no_match"})
    assert paired_outcomes(cases, rows)["semantic_additions_in_test_pool"] == 1


def test_diagnostic_identity_binding_cannot_rewrite_semantics_or_wrong_ids():
    ctx = {
        "pair_id": "company:event",
        "event_id": "event",
        "company_id": "company",
        "event_modality": "forecast",
    }
    raw = {k: ctx[k] for k in ("pair_id", "event_id", "event_modality")}
    raw.update(
        decision="thematic_needs_evidence",
        economic_bridge="Unproven channel",
        unsupported_premises=["Unknown exposure"],
        company_feature_refs=[],
    )
    normalized, patch = bind_missing_identity(json.dumps(raw), ctx)
    result = json.loads(normalized)
    assert patch == {"company_id": "company", "independent_human": False}
    assert {k: v for k, v in result.items() if k not in patch} == raw
    for field, value in [
        ("company_id", "other"),
        ("pair_id", "other:event"),
        ("independent_human", True),
    ]:
        with pytest.raises(ValueError):
            bind_missing_identity(json.dumps({**raw, field: value}), ctx)
