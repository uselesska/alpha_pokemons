"""Authored regression cases; no inference or independent quality labels."""

import copy
import json
import subprocess
import sys

import pytest

from ml.event_impact_v1.contracts import CorpusEvent
from ml.event_impact_v1.light.engine import (
    evidence_catalog,
    request_for,
    validate_response,
)
from ml.event_impact_v1.light.grounding import FEATURES, VERSION
from ml.event_impact_v1.light.runner import Receipt, analyze
from ml.event_impact_v1.test_discovery import example


def sample(text="Цены на газ выросли.", subject="Цены на газ"):
    event = CorpusEvent.model_validate(example(text, subject=subject))
    ref = next(iter(evidence_catalog(event)))
    proposal = {
        "channel": "counterparty_energy_costs",
        "trigger": {
            "evidence_ref": ref,
            "quote": text,
            "measure": subject,
            "direction": "increase",
            "kind": "change",
            "modality": "occurred",
        },
        "hops": [
            {
                "from_quantity": subject,
                "from_direction": "increase",
                "to_quantity": "издержки газоёмкого контрагента",
                "to_direction": "increase",
                "relationship": "positive",
                "rationale": "Условный перенос цены ресурса в затраты",
                "condition_codes": ["gas_use", "repricing"],
            }
        ],
        "target_features": ["derived.payments"],
        "applicability_conditions": [
            {
                "code": "gas_use",
                "description": "Подтвердить потребление газа конкретным контрагентом",
            }
        ],
        "realization_conditions": [
            {"code": "repricing", "description": "Подтвердить переоценку условий"}
        ],
        "possible_exclusions": ["Фиксированная цена"],
        "information_gaps": [],
        "data_to_find": ["Ресурсная структура затрат и договор контрагента"],
        "evidence_refs": [ref],
    }
    return event, proposal


def validate(event, proposals):
    request = request_for(event, prompt_version=VERSION)
    return validate_response(
        event,
        request,
        {"hypotheses": proposals, "information_gaps": []},
        receipt_ref="fixture_replay:" + request["request_key"],
    )


def test_valid_indirect_candidate_preserves_explicit_missing_premises():
    event, proposal = sample()
    result = validate(event, [proposal])
    assert result.status == "complete"
    h = result.hypotheses[0]
    assert h.target_features == ["derived.payments"]
    assert proposal["data_to_find"][0] in h.information_gaps
    assert not h.effect_established and h.review_status == "not_independently_reviewed"
    assert h.provenance[0].algorithm_version == VERSION


@pytest.mark.parametrize(
    "change,reason",
    [
        (
            lambda p: p["trigger"].update(direction="decrease"),
            "trigger_direction_conflicts_with_quote",
        ),
        (
            lambda p: p["trigger"].update(quote="Придуманная цитата"),
            "trigger_without_literal_support",
        ),
        (
            lambda p: p.update(target_features=["interbank_lending_spreads"]),
            "unavailable_profile_feature",
        ),
        (
            lambda p: p["hops"][0].update(to_direction="decrease"),
            "inconsistent_causal_sign",
        ),
        (
            lambda p: p["hops"][0].update(from_quantity="иной объект"),
            "disconnected_causal_chain",
        ),
        (
            lambda p: p["hops"][0].update(condition_codes=["made_up"]),
            "unknown_causal_condition",
        ),
        (
            lambda p: p["hops"][0].update(relationship="unknown"),
            "unknown_relationship_with_asserted_direction",
        ),
        (
            lambda p: p["trigger"].update(kind="background"),
            "background_is_not_a_change",
        ),
    ],
)
def test_bad_neighbor_is_rejected_without_losing_good_candidate(change, reason):
    event, good = sample()
    bad = copy.deepcopy(good)
    change(bad)
    result = validate(event, [good, bad])
    assert result.status == "partial" and len(result.hypotheses) == 1
    assert result.rejected == [{"proposal": 1, "reason": reason}]


def test_forecast_in_occurred_article_stays_a_forecast():
    event, p = sample("Банк России повысил прогноз ставки.", subject="прогноз ставки")
    p["trigger"].update(kind="forecast_revision", modality="forecast")
    result = validate(event, [p])
    assert event.payload.modality == "occurred"
    assert result.hypotheses[0].event_modality == "forecast"
    p["trigger"]["modality"] = "occurred"
    assert (
        validate(event, [p]).rejected[0]["reason"]
        == "forecast_treated_as_observed_change"
    )


def test_supply_price_sign_regression():
    event, p = sample("Предложение зерна снизилось.", subject="Предложение зерна")
    p["trigger"]["direction"] = "decrease"
    p["hops"][0].update(
        from_direction="decrease",
        to_quantity="рыночная цена зерна",
        relationship="negative",
        to_direction="decrease",
    )
    assert validate(event, [p]).rejected[0]["reason"] == "inconsistent_causal_sign"
    p["hops"][0]["to_direction"] = "increase"
    assert validate(event, [p]).status == "complete"


def test_v2_is_connected_to_existing_runner_and_has_distinct_cache_identity():
    event, p = sample()
    old = request_for(event)
    new = request_for(event, prompt_version=VERSION)
    assert old["request_key"] != new["request_key"]
    assert new["input"]["profile_capabilities"] == FEATURES
    assert "profile_capabilities" not in old["input"]

    def infer(request):
        assert request["prompt_version"] == VERSION
        return Receipt(
            {"hypotheses": [p], "information_gaps": []},
            "fixture_replay:" + request["request_key"],
        )

    rules, light, combined = analyze(event, infer=infer, prompt_version=VERSION)
    assert light.status == "complete" and light.hypotheses[0] in combined.hypotheses
    assert rules.hypotheses


def test_negation_is_not_a_realized_increase():
    event, p = sample("Цены на газ не выросли.", subject="Цены на газ")
    assert (
        validate(event, [p]).rejected[0]["reason"]
        == "negated_or_withdrawn_trigger_requires_review"
    )


def test_word_containing_direction_verb_is_not_a_direction_signal():
    event, p = sample("Завод закупал газ.", subject="газ")
    # This tests only the lexical guard: закупал must not match упал.
    # An unmentioned increase must not be invented either.
    assert (
        validate(event, [p]).rejected[0]["reason"] == "trigger_direction_not_explicit"
    )


def test_v2_cli_replay_emits_metrics_without_live_requests(tmp_path):
    event, p = sample()
    request = request_for(event, prompt_version=VERSION)
    inputs, responses, output = (
        tmp_path / n for n in ("inputs.json", "responses.json", "out.json")
    )
    inputs.write_text(json.dumps({"records": [event.model_dump()]}))
    responses.write_text(
        json.dumps(
            {
                "schema_version": "impact-light-replay/1",
                "execution_mode": "fixture_replay",
                "responses": [
                    {
                        "request_key": request["request_key"],
                        "response": {"hypotheses": [p], "information_gaps": []},
                    }
                ],
            }
        )
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ml.event_impact_v1.light",
            "file",
            "--input",
            str(inputs),
            "--responses",
            str(responses),
            "--output",
            str(output),
            "--prompt-version",
            VERSION,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    report = json.loads(output.read_text())
    assert report["llm_requests"] == 0
    assert report["metrics"]["structurally_accepted_proposals"] == 1
    assert report["metrics"]["accepted_on_review"]["value"] is None
