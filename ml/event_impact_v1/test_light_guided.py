"""Compact model output uses server-owned source quotes and chain edges."""

import copy

from ml.event_impact_v1.contracts import CorpusEvent
from ml.event_impact_v1.light.engine import (
    evidence_catalog,
    request_for,
    validate_response,
)
from ml.event_impact_v1.light.guided import VERSION, response_format
from ml.event_impact_v1.light.runner import Receipt, analyze, process_records
from ml.event_impact_v1.test_discovery import example
from ml.event_impact_v1.test_light_v2 import sample


def compact():
    event, p = sample()
    p["trigger"].pop("quote")
    p["trigger"].pop("measure")
    hop = p.pop("hops")[0]
    p["steps"] = [
        {
            "quantity": hop["to_quantity"],
            "direction": hop["to_direction"],
            "relationship": hop["relationship"],
            "rationale": hop["rationale"],
        }
    ]
    return event, p


def check(event, proposals, **extra):
    r = request_for(event, prompt_version=VERSION)
    return validate_response(
        event,
        r,
        {"hypotheses": proposals, "information_gaps": [], "data_to_find": [], **extra},
        receipt_ref="fixture_replay:" + r["request_key"],
    )


def test_source_copied_on_server_and_chain_connected_without_model_copies():
    event, p = compact()
    light = check(event, [p])
    assert light.status == "complete"
    h = light.hypotheses[0]
    ref = next(iter(evidence_catalog(event).values()))
    assert h.evidence[0].quote == ref.quote
    assert h.causal_chain[0].startswith("source:" + ref.ref_id)
    assert not h.effect_established


def test_empty_result_with_explicit_missing_data_is_valid():
    event, _ = compact()
    light = check(event, [], data_to_find=["Наблюдаемая связь с названной НКО"])
    assert light.status == "complete" and not light.hypotheses
    assert light.information_gaps == ["Наблюдаемая связь с названной НКО"]


def test_forecast_binding_uses_actual_source_not_announced_label():
    event, p = compact()
    event = CorpusEvent.model_validate(
        example("Банк России повысил прогноз ставки.", subject="Банк России")
    )
    ref = next(iter(evidence_catalog(event)))
    p["trigger"].update(
        evidence_ref=ref, kind="forecast_revision", modality="announced"
    )
    p["evidence_refs"] = [ref]
    result = check(event, [p])
    assert result.status == "complete"
    assert result.hypotheses[0].event_modality == "forecast"
    assert any("Модальность" in gap for gap in result.hypotheses[0].information_gaps)
    ordinary, p = compact()
    p["trigger"].update(kind="forecast_revision", modality="announced")
    assert check(ordinary, [p]).status == "failed"


def test_long_canonical_fact_not_silently_truncated_or_rejected():
    event, p = compact()
    text = "Цены на газ выросли. " + "Дополнительный контекст. " * 70
    event = CorpusEvent.model_validate(example(text, subject="Цены на газ"))
    ref = next(iter(evidence_catalog(event)))
    p["trigger"]["evidence_ref"] = ref
    p["evidence_refs"] = [ref]
    light = check(event, [p])
    assert light.status == "complete"
    assert light.hypotheses[0].evidence[0].quote == text


def test_compact_format_does_not_weaken_sign_or_profile_checks():
    event, p = compact()
    wrong_sign = copy.deepcopy(p)
    wrong_sign["steps"][0]["direction"] = "decrease"
    wrong_feature = copy.deepcopy(p)
    wrong_feature["target_features"] = ["interbank_spreads"]
    result = check(event, [p, wrong_sign, wrong_feature])
    assert result.status == "partial" and len(result.hypotheses) == 1
    assert {r["reason"] for r in result.rejected} == {
        "inconsistent_causal_sign",
        "unavailable_profile_feature",
    }


def test_native_schema_and_request_identity_and_runner():
    event, p = compact()
    request = request_for(event, prompt_version=VERSION)
    assert response_format(request) == request["response_format"]
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_schema"]["$defs"]["Proposal"]["properties"][
        "target_features"
    ]["items"]["enum"]
    assert (
        request["request_key"]
        != request_for(event, prompt_version="event-impact-light/2")["request_key"]
    )

    def infer(r):
        return Receipt(
            {"hypotheses": [p], "information_gaps": [], "data_to_find": []},
            "fixture_replay:" + r["request_key"],
        )

    _, light, combined = analyze(event, prompt_version=VERSION, infer=infer)
    assert light.status == "complete"
    assert light.hypotheses[0] in combined.hypotheses


def test_review_labels_are_measured_but_never_enter_model_input():
    event, p = compact()
    expected = check(event, [p]).hypotheses[0]
    calls = []

    def infer(request):
        calls.append(request)
        return Receipt(
            {"hypotheses": [p], "information_gaps": [], "data_to_find": []},
            "fixture_replay:" + request["request_key"],
        )

    report = process_records(
        [event.model_dump()],
        infer=infer,
        prompt_version=VERSION,
        judgments=[
            {
                "hypothesis_id": expected.hypothesis_id,
                "verdict": "rejected",
                "errors": ["LABEL_CANARY"],
                "adds_to_baseline": True,
            }
        ],
    )
    assert "LABEL_CANARY" not in str(calls)
    assert report["metrics"]["review_coverage"]["value"] == 1
    assert report["metrics"]["accepted_on_review"]["value"] == 0
    assert report["metrics"]["accepted_additions_to_baseline"] == 0
