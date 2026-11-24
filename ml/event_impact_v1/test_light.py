"""Stage 2 accepts authored replays only here; no real model-quality claim."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ml.event_impact_v1.contracts import CorpusEvent
from ml.event_impact_v1.discovery import discover
from ml.event_impact_v1.light.engine import (
    evidence_catalog,
    request_for,
    validate_response,
)
from ml.event_impact_v1.light.gateway import LiveGateway, Receipt
from ml.event_impact_v1.light.merge import combine
from ml.event_impact_v1.light.runner import Replay, analyze, process_records
from ml.event_impact_v1.test_discovery import example


def gas_event():
    return CorpusEvent.model_validate(
        example("Цены на газ выросли на 8%.", subject="Цены на газ", category="prices")
    )


def proposal(event):
    return {
        "channel": "supplier_production_conditions",
        "trigger_direction": "increase",
        "causal_chain": [
            "Рост цены газа",
            "Возможное изменение условий производства у потребляющих газ контрагентов",
        ],
        "target_features": ["derived.payments.outgoing.sector_exposures"],
        "applicability_conditions": [
            {
                "code": "supplier_resource_use",
                "description": "Подтвердить использование газа конкретным контрагентом.",
            }
        ],
        "realization_conditions": [
            {
                "code": "pass_through",
                "description": "Проверить перенос изменения цены на затронутую операцию.",
            }
        ],
        "possible_exclusions": [
            "Фиксированная цена или отсутствие нужной зависимости."
        ],
        "information_gaps": ["Зависимость конкретной компании ещё не установлена."],
        "evidence_refs": list(evidence_catalog(event))[:1],
    }


def replay_for(event, raw):
    request = request_for(event)
    return Replay([{"request_key": request["request_key"], "response": raw}])


def test_independent_light_adds_to_nonempty_rule_discovery():
    event = gas_event()
    calls = []

    def infer(request):
        calls.append(request)
        return Receipt(
            {"hypotheses": [proposal(event)], "information_gaps": []},
            "fixture_replay:" + request["request_key"],
        )

    rules, light, combined = analyze(event, infer=infer)
    assert rules.hypotheses and light.hypotheses
    assert len(combined.hypotheses) == len(rules.hypotheses) + 1
    assert (
        combined.coverage == "rules_and_light"
        and combined.execution_mode == "fixture_replay"
    )
    assert "authored_replay_not_live_model_quality" in combined.warnings
    assert "company_id" not in json.dumps(calls[0]["input"])
    assert (
        "hypotheses" not in calls[0]["input"]
        and "rules_artifact_id" not in calls[0]["input"]
    )
    assert all(
        not h.effect_established and h.effect_size is None for h in combined.hypotheses
    )


def test_light_can_rescue_event_with_no_rule_match():
    event = CorpusEvent.model_validate(
        example("Засуха повредила посевы зерна.", subject="Засуха", category="other")
    )
    item = proposal(event)
    item["channel"] = "crop_supply_conditions"
    item["causal_chain"] = [
        "Повреждение посевов",
        "Возможное изменение доступности зернового сырья",
    ]
    rules, light, combined = analyze(
        event, infer=replay_for(event, {"hypotheses": [item], "information_gaps": []})
    )
    assert rules.status == "no_rule_match" and light.status == "complete"
    assert len(combined.hypotheses) == 1


def test_exact_same_mechanism_merges_provenance_without_mutating_stage1():
    event = gas_event()
    original = discover(event)
    before = original.model_dump()
    h = original.hypotheses[0]
    data = h.model_dump(
        include={
            "channel",
            "trigger_direction",
            "causal_chain",
            "target_features",
            "applicability_conditions",
            "realization_conditions",
            "possible_exclusions",
            "information_gaps",
        }
    )
    data["evidence_refs"] = list(evidence_catalog(event))[:1]
    request = request_for(event)
    light = validate_response(
        event,
        request,
        {"hypotheses": [data, data], "information_gaps": []},
        receipt_ref="fixture_replay:" + request["request_key"],
    )
    result = combine(original, light)
    assert original.model_dump() == before
    assert len(result.hypotheses) == len(original.hypotheses)
    assert result.duplicate_proposals_removed == 2
    both = result.hypotheses[0]
    assert both.origin == "both" and both.mechanism_basis == "mixed_candidate"
    assert {x.kind for x in both.provenance} == {"rule", "model"}
    assert both.hypothesis_id == h.hypothesis_id


def test_same_channel_different_conditions_stays_separate():
    event = gas_event()
    first = proposal(event)
    second = copy.deepcopy(first)
    second["applicability_conditions"][0]["description"] = (
        "Подтвердить иной рынок и отдельный товар."
    )
    _, _, result = analyze(
        event,
        infer=replay_for(
            event, {"hypotheses": [first, second], "information_gaps": []}
        ),
    )
    assert sum(h.channel == first["channel"] for h in result.hypotheses) == 2
    assert result.duplicate_proposals_removed == 0


@pytest.mark.parametrize(
    "raw",
    [
        "not JSON",
        {"hypotheses": [], "extra": True},
        {"hypotheses": [{"company_id": "invented"}], "information_gaps": []},
    ],
)
def test_bad_model_response_does_not_erase_rules(raw):
    event = gas_event()
    rules, light, combined = analyze(event, infer=replay_for(event, raw))
    assert light.status == "failed" and combined.coverage == "rules_only"
    assert [h.model_dump() for h in combined.hypotheses] == [
        h.model_dump()
        for h in sorted(
            rules.hypotheses,
            key=lambda h: __import__(
                "ml.event_impact_v1.light.merge", fromlist=["mechanism_key"]
            ).mechanism_key(h),
        )
    ]


def test_invalid_citation_rejected_valid_neighbor_survives():
    event = gas_event()
    valid = proposal(event)
    bad = copy.deepcopy(valid)
    bad["evidence_refs"] = ["made-up-ref"]
    _, light, combined = analyze(
        event,
        infer=replay_for(event, {"hypotheses": [bad, valid], "information_gaps": []}),
    )
    assert (
        light.status == "partial"
        and len(light.hypotheses) == 1
        and len(light.rejected) == 1
    )
    assert combined.coverage == "rules_and_partial_light"
    assert all(
        e.ref_id in evidence_catalog(event)
        for h in light.hypotheses
        for e in h.evidence
    )


def test_empty_success_is_distinct_from_failed_or_disabled():
    event = gas_event()
    _, light, combined = analyze(
        event, infer=replay_for(event, {"hypotheses": [], "information_gaps": []})
    )
    assert light.status == "complete" and combined.hypotheses
    _, disabled, fallback = analyze(event)
    assert disabled.status == "disabled" and fallback.coverage == "rules_only"


def test_source_date_model_and_generation_change_request_key():
    event = gas_event()
    first = request_for(event)
    for field, value in [
        ("published_at", "2026-11-23T00:00:00+03:00"),
        ("source_id", "different"),
    ]:
        raw = event.model_dump()
        raw["source_refs"][0]["source"][field] = value
        assert (
            request_for(CorpusEvent.model_validate(raw))["request_key"]
            != first["request_key"]
        )
    assert (
        request_for(event, model="different-model")["request_key"]
        != first["request_key"]
    )
    assert request_for(event, max_tokens=2048)["request_key"] != first["request_key"]
    assert request_for(event, mode="live")["request_key"] != first["request_key"]


def test_unused_reprint_does_not_repeat_paid_input_but_changes_result_binding():
    event = gas_event()
    request = request_for(event)
    raw = event.model_dump()
    extra = copy.deepcopy(raw["source_refs"][0])
    extra["news_version_id"] = 2
    extra["source"]["url"] = "https://example.org/reprint"
    raw["source_refs"].append(extra)
    updated = CorpusEvent.model_validate(raw)
    new = request_for(updated)
    assert new["input_fingerprint"] != request["input_fingerprint"]
    assert new["request_key"] == request["request_key"]
    light = validate_response(
        updated,
        new,
        {"hypotheses": [proposal(event)], "information_gaps": []},
        receipt_ref="fixture_replay:" + new["request_key"],
    )
    assert light.input_fingerprint == updated.input_fingerprint()
    with pytest.raises(ValueError, match="input_mismatch"):
        validate_response(
            updated,
            request,
            {"hypotheses": [], "information_gaps": []},
            receipt_ref="fixture_replay:" + request["request_key"],
        )


def test_forged_request_or_cross_event_merge_is_rejected():
    event = gas_event()
    request = request_for(event)
    forged = copy.deepcopy(request)
    forged["system"] = "different prompt"
    with pytest.raises(ValueError, match="integrity"):
        validate_response(
            event, forged, {}, receipt_ref="fixture_replay:" + request["request_key"]
        )
    rules, light, _ = analyze(event)
    different = light.model_copy(update={"event_version": 2})
    with pytest.raises(ValueError, match="inputs"):
        combine(rules, different)


def test_proposal_status_cannot_be_overwritten_by_model():
    event = CorpusEvent.model_validate(
        example(
            "Правительство предлагает повысить импортную пошлину.",
            subject="Правительство",
            modality="proposed",
            category="trade",
        )
    )
    item = proposal(event)
    _, light, _ = analyze(
        event, infer=replay_for(event, {"hypotheses": [item], "information_gaps": []})
    )
    assert light.hypotheses[0].event_modality == "proposed"
    invalid = {**item, "event_modality": "occurred"}
    _, light, _ = analyze(
        event,
        infer=replay_for(event, {"hypotheses": [invalid], "information_gaps": []}),
    )
    assert light.status == "failed"


def test_disabled_gateway_does_not_read_key_or_touch_database():
    gateway = LiveGateway(
        None, base_url="https://example.org/v1", key_file=None, policy=None
    )
    event = gas_event()
    _, light, combined = analyze(
        event, infer=gateway, mode="live", provider_id="https://example.org/v1"
    )
    assert light.status == "disabled" and combined.coverage == "rules_only"


def test_missing_replay_or_technical_failure_keeps_first_stage_working():
    event = gas_event()
    _, light, result = analyze(event, infer=Replay([]))
    assert light.status == "pending" and result.hypotheses

    def broken(_):
        raise TimeoutError("not printed")

    _, light, result = analyze(event, infer=broken)
    assert (
        light.status == "failed"
        and result.coverage == "rules_only"
        and result.hypotheses
    )


def test_bad_record_does_not_stop_combined_batch():
    event = gas_event()
    raw = event.model_dump()
    bad = copy.deepcopy(raw)
    bad["payload"]["facts"] = []
    report = process_records([raw, bad, raw])
    assert report["counts"]["disabled"] == 2 and report["counts"]["invalid"] == 1
    assert report["llm_requests"] == 0


def test_stage2_cli_default_is_off_and_stage1_cli_is_unchanged(tmp_path):
    path = tmp_path / "events.json"
    path.write_text(json.dumps([gas_event().model_dump()]))
    command = [
        sys.executable,
        "-m",
        "ml.event_impact_v1.light",
        "file",
        "--input",
        str(path),
    ]
    report = json.loads(subprocess.check_output(command))
    assert report["execution_mode"] == "disabled" and report["counts"]["disabled"] == 1
    assert report["llm_requests"] == 0 and report["model_quality_verified"] is False
    old = json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "ml.event_impact_v1", "file", "--input", str(path)]
        )
    )
    assert old["schema_version"] == "event-discovery-report/1"


def test_receipt_is_bound_to_exact_request_and_hypothesis_to_event():
    event = gas_event()
    request = request_for(event)
    with pytest.raises(ValueError, match="receipt_execution_mode"):
        validate_response(
            event,
            request,
            {"hypotheses": [], "information_gaps": []},
            receipt_ref="fixture_replay:another-request",
        )
    rules, light, _ = analyze(
        event,
        infer=replay_for(
            event, {"hypotheses": [proposal(event)], "information_gaps": []}
        ),
    )
    bad = light.model_copy(deep=True)
    bad.hypotheses[0].event_id = "another-event"
    with pytest.raises(ValueError, match="hypothesis_event"):
        combine(rules, bad)


def test_committed_replay_examples_are_explicit_and_reproducible():
    root = Path(__file__).with_name("fixtures")
    command = [
        sys.executable,
        "-m",
        "ml.event_impact_v1.light",
        "file",
        "--input",
        str(root / "light_examples.json"),
        "--responses",
        str(root / "light_replay.json"),
    ]
    first = subprocess.check_output(command)
    assert first == subprocess.check_output(command)
    report = json.loads(first)
    assert report["counts"]["complete"] == 2 and report["counts"]["failed"] == 1
    assert report["llm_requests"] == 0 and report["model_quality_verified"] is False
    assert any(
        h["origin"] == "both" for h in report["records"][0]["combined"]["hypotheses"]
    )


def test_upstream_integrity_review_is_not_silently_overridden_by_light():
    event = CorpusEvent.model_validate(
        example("Банк России отменил повышение ключевой ставки.")
    )
    calls = []

    def infer(request):
        calls.append(request)
        raise AssertionError("must not dispatch")

    rules, light, combined = analyze(event, infer=infer)
    assert rules.status == "needs_review" and light.status == "needs_review"
    assert not calls and not combined.hypotheses and combined.coverage == "rules_only"


def test_merge_preserves_case_sensitive_units_and_feature_identifiers():
    event = gas_event()
    first = proposal(event)
    second = copy.deepcopy(first)
    first["realization_conditions"][0]["description"] = (
        "Подтвердить зависимость мощностью 1 МВт."
    )
    second["realization_conditions"][0]["description"] = (
        "Подтвердить зависимость мощностью 1 мВт."
    )
    _, _, combined = analyze(
        event,
        infer=replay_for(
            event, {"hypotheses": [first, second], "information_gaps": []}
        ),
    )
    assert sum(h.channel == first["channel"] for h in combined.hypotheses) == 2
