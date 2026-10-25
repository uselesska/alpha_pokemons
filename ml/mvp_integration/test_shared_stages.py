"""Checks for the role-independent shared semantic stage."""

from copy import deepcopy

from ml.fulltext_recommendations import assess_event, extract, features
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture
from ml.semantic_feed_v1.semantic import fingerprint


def test_semantic_stage_request_and_key_are_shared_across_roles():
    cfo = item_fixture.__wrapped__()
    ceo = deepcopy(cfo)
    ceo.role = "ceo"
    events = extract(cfo.news, FakeInference())
    event = next(event for event in events if event["status"] != "insufficient_data")
    cfo_inference, ceo_inference = FakeInference(), FakeInference()

    cfo_validation, cfo_trace, cfo_errors = assess_event(
        cfo, event, features(cfo.company_profile), cfo_inference
    )
    ceo_validation, ceo_trace, ceo_errors = assess_event(
        ceo, event, features(ceo.company_profile), ceo_inference
    )

    assert cfo_validation == ceo_validation
    assert not cfo_errors and not ceo_errors
    assert cfo_trace["cache_key"] == ceo_trace["cache_key"]
    request = cfo_trace["identity"]["request"]
    assert request["temperature"] == 0
    assert request["reasoning_effort"] == "high"
    assert request["max_tokens"] == 6000
    assert "Fulltext semantic prompt/1" in request["messages"][0]["content"]
    assert cfo_inference.requests == [request]
    assert ceo_inference.requests == [request]
    assert cfo_trace["fingerprints"]["request"] == fingerprint(request)
    assert cfo_trace["cache_key"] == fingerprint(cfo_trace["identity"])
