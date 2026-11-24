import json

import pytest

from ml.fulltext_recommendations import (
    assess_event,
    extract,
    features,
    semantic_context,
)
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture
from ml.semantic_feed_v1.context_binding import validate_bound_result
from ml.semantic_feed_v1.semantic import fingerprint, request
from ml.semantic_feed_v1.semantic_validation_v2 import validate_result_v2


def sample():
    item = item_fixture.__wrapped__()
    event = extract(item.news, FakeInference())[0]
    context = semantic_context(item, event, features(item.company_profile))
    raw = FakeInference().complete(request(context))
    return item, event, context, raw


def test_complete_legacy_validation_is_identical():
    _, _, context, raw = sample()
    assert validate_bound_result(raw, context) == validate_result_v2(raw, context)


def test_missing_envelope_fields_bound_without_changing_decision():
    _, _, context, raw = sample()
    original = json.loads(raw)
    incomplete = {
        k: v for k, v in original.items() if k not in {"company_id", "schema_version"}
    }
    raw = json.dumps(incomplete)
    result = validate_bound_result(raw, context)
    assert result["result"] == original
    assert result["provenance"]["raw_fingerprint"] == fingerprint(raw)
    assert set(result["identity_binding"]["added_fields"]) == {
        "company_id",
        "schema_version",
    }


@pytest.mark.parametrize(
    "key,value",
    [
        ("pair_id", "wrong"),
        ("event_id", "wrong"),
        ("event_modality", "forecast"),
        ("company_id", "U_999999"),
        ("schema_version", "semantic-decision/99"),
        ("independent_human", True),
        ("reviewer_status", "human_reviewed"),
    ],
)
def test_conflicting_identity_or_review_status_never_repaired(key, value):
    _, _, context, raw = sample()
    data = json.loads(raw)
    data.pop("schema_version")
    data[key] = value
    with pytest.raises(ValueError):
        validate_bound_result(json.dumps(data), context)


@pytest.mark.parametrize("mutation", ["unsupported", "unknown_ref", "missing_decision"])
def test_economic_and_evidence_failures_are_not_repaired(mutation):
    _, _, context, raw = sample()
    data = json.loads(raw)
    data.pop("company_id")
    if mutation == "unsupported":
        data["unsupported_premises"] = ["Unverified company debt"]
    elif mutation == "unknown_ref":
        data["company_feature_refs"] = ["not-in-profile"]
    else:
        data.pop("decision")
    with pytest.raises(ValueError):
        validate_bound_result(json.dumps(data), context)


def test_assessment_uses_one_cached_response_and_preserves_raw_trace():
    item, event, _, _ = sample()

    class Missing(FakeInference):
        def complete(self, body):
            data = json.loads(super().complete(body))
            data.pop("company_id")
            data.pop("schema_version")
            return json.dumps(data)

    inference = Missing()
    validation, trace, errors = assess_event(
        item, event, features(item.company_profile), inference
    )
    assert len(inference.requests) == 1 and errors == []
    assert validation["result"]["decision"] == "supported_conditional"
    assert "company_id" not in json.loads(trace["raw_response"])
    assert trace["raw_fingerprint"] == fingerprint(trace["raw_response"])
