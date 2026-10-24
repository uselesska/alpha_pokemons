"""Real saved decisions and adversarial mutations; no provider or paid calls."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from .semantic import fingerprint, validate_result
from .semantic_validation_v2 import revalidate_trace, validate_result_v2

FIXTURE = Path(__file__).with_name("validation-v2-fixtures.json")
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
POSITIVE = [c for c in CASES if c["case_id"] != "P08"]


@pytest.mark.parametrize(
    "case", CASES, ids=lambda c: c["case_id"] + "-" + c["reasoning_effort"]
)
def test_real_saved_false_blocks_and_economic_rejection(case):
    raw, context = case["raw_response"], case["context"]
    assert fingerprint(raw) == case["raw_fingerprint"]
    assert fingerprint(context) == case["context_fingerprint"]
    with pytest.raises(ValueError, match="unsupported semantic bridge"):
        validate_result(raw, context)
    if case["case_id"] == "P08":
        with pytest.raises(ValueError, match="principal_exposure_not_verified"):
            validate_result_v2(raw, context)
        return
    overlay = validate_result_v2(raw, context)
    assert overlay["result"]["decision"] == "supported_conditional"
    assert overlay["validation_version"] == "semantic-validation/2"
    result = overlay["result"]
    original = json.loads(raw)
    assert result["event_modality"] == original["event_modality"]
    assert not result["unsupported_premises"]
    assert set(original["unsupported_premises"]) <= set(
        result["realization_conditions"]
    )
    assert set(original["unsupported_premises"]) <= set(result["missing_evidence"])
    assert "labor-intensive" not in result["economic_bridge"]
    assert "35,000" not in result["economic_bridge"]
    assert "не установлены" in result["economic_bridge"]
    assert all("MAINOKVED" not in ref for ref in result["company_feature_refs"])
    assert validate_result(json.dumps(result), context) == result


@pytest.mark.parametrize(
    "mutation",
    [
        "zero_inclusive_workforce",
        "no_workforce_reference",
        "foreign_region",
        "no_region_reference",
        "unknown_premise",
        "missing_conditions",
        "wrong_modality",
        "wrong_company",
        "unknown_fact",
        "inactive_product",
        "direct",
        "insufficient_event",
        "unrelated_fact",
        "negated_measure",
    ],
)
def test_principal_exposure_and_contract_remain_closed(mutation):
    case = POSITIVE[0]
    context = copy.deepcopy(case["context"])
    result = json.loads(case["raw_response"])
    if mutation == "zero_inclusive_workforce":
        for f in context["company_features"]:
            if "WORKERS" in f["path"]:
                f["value"] = "Менее 15"
    elif mutation == "no_workforce_reference":
        result["company_feature_refs"] = [
            r for r in result["company_feature_refs"] if "WORKERS" not in r
        ]
    elif mutation == "foreign_region":
        for f in context["company_features"]:
            if f["path"] == "raw.REGION":
                f["value"] = "Турция"
    elif mutation == "no_region_reference":
        result["company_feature_refs"] = [
            r for r in result["company_feature_refs"] if "REGION" not in r
        ]
    elif mutation == "unknown_premise":
        result["unsupported_premises"].append(
            "Company has an unobserved oil supply contract"
        )
    elif mutation == "missing_conditions":
        result["realization_conditions"] = []
    elif mutation == "wrong_modality":
        result["event_modality"] = "opinion"
    elif mutation == "wrong_company":
        result["company_id"] = "U_fake"
    elif mutation == "unknown_fact":
        result["event_evidence_refs"].append("news:fake:fact:0")
    elif mutation == "inactive_product":
        f = next(
            f for f in context["company_features"] if f["observed_active"] is False
        )
        result["company_feature_refs"].append(f["id"])
    elif mutation == "direct":
        result.update(
            decision="direct",
            realization_conditions=[],
            missing_evidence=[],
            unsupported_premises=[],
        )
    elif mutation == "insufficient_event":
        context["event_status"] = "insufficient_data"
    else:
        quote = (
            "Банк России публикует Резюме обсуждения ключевой ставки"
            if mutation == "unrelated_fact"
            else "МРОТ в России не достигнет 35 000 рублей"
        )
        for fact in context["event_facts"]:
            fact["quote"] = quote
    with pytest.raises(ValueError):
        validate_result_v2(json.dumps(result, ensure_ascii=False), context)


def make_trace():
    case = POSITIVE[0]
    identity = {
        "context": case["context"],
        "fixture": True,
        "request": {"reasoning_effort": "high"},
    }
    return {
        "identity": identity,
        "context": case["context"],
        "cache_key": fingerprint(identity),
        "raw_response": case["raw_response"],
        "raw_fingerprint": case["raw_fingerprint"],
        "result": None,
        "error": "verification_unavailable",
    }


def test_trace_integrity_and_no_mutation():
    trace = make_trace()
    original = copy.deepcopy(trace)
    overlay = revalidate_trace(trace)
    assert overlay["result"] and trace == original
    assert overlay["frozen_error"] == "verification_unavailable"
    for key in ("cache_key", "raw_response", "raw_fingerprint"):
        corrupted = copy.deepcopy(trace)
        corrupted[key] += "tampered"
        with pytest.raises(ValueError, match="integrity"):
            revalidate_trace(corrupted)
    corrupt = copy.deepcopy(trace)
    corrupt["result"] = overlay["result"]
    with pytest.raises(ValueError, match="frozen_validation_result_mismatch"):
        revalidate_trace(corrupt)


def test_fixture_provenance_is_complete():
    for case in CASES:
        assert len(case["cache_key"]) == 64
        assert len(case["source_file_sha256"]) == 64
        assert len(case["identity_fingerprint"]) == 64
        assert case["context_fingerprint"] == fingerprint(case["context"])
        assert (
            hashlib.sha256(case["raw_response"].encode()).hexdigest()
            == case["raw_utf8_sha256"]
        )


def test_v1_successful_unrelated_channel_is_preserved():
    case = POSITIVE[0]
    context = copy.deepcopy(case["context"])
    result = json.loads(case["raw_response"])
    result["unsupported_premises"] = []
    result["economic_bridge"] = (
        "Existing conditional channel, outside the new recovery scope."
    )
    for fact in context["event_facts"]:
        fact["quote"] = "Unrelated event already accepted under frozen v1 rules"
    raw = json.dumps(result)
    assert validate_result(raw, context) == result
    overlay = validate_result_v2(raw, context)
    assert overlay["result"] == result
    assert overlay["principal_exposure"] is None
    assert overlay["changes"] == []


@pytest.mark.parametrize(
    "quote",
    [
        "В России не будет повышения МРОТ",
        "Правительство России отменяет повышение МРОТ",
        "В России опровергли повышение МРОТ",
        "МРОТ в России не достигнет 35 000 рублей",
    ],
)
def test_material_negations_are_not_future_wage_measures(quote):
    case = POSITIVE[0]
    context = copy.deepcopy(case["context"])
    for fact in context["event_facts"]:
        fact["quote"] = quote
    with pytest.raises(ValueError, match="principal_exposure_not_verified"):
        validate_result_v2(case["raw_response"], context)


def test_offline_comparison_reproducible_and_preserves_input(tmp_path):
    from .replay_validation_v2 import compare_saved

    trace = make_trace()
    path = tmp_path / "fixture-trace.json"
    path.write_text(json.dumps(trace, ensure_ascii=False), encoding="utf-8")
    original = path.read_bytes()
    pair_id = trace["context"]["pair_id"]
    report = compare_saved(tmp_path, {pair_id: "P04"}, development_pairs={pair_id})
    assert report == compare_saved(
        tmp_path, {pair_id: "P04"}, development_pairs={pair_id}
    )
    assert path.read_bytes() == original
    row = report["rows"][0]
    assert row["changed"]
    assert row["frozen_decision"] is None
    assert row["v2_decision"] == "supported_conditional"
    assert row["source_file_sha256"] == hashlib.sha256(original).hexdigest()
