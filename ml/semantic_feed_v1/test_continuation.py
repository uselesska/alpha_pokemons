import json

import pytest

from ml.semantic_feed_v1.semantic import fingerprint, request


def test_unlimited_output_is_omitted_and_reasoning_changes_request_identity():
    context = {"evidence": "real fixture"}
    low = request(context, reasoning_effort="low")
    high = request(context, reasoning_effort="high", max_tokens=None)
    assert "max_tokens" not in low and "max_tokens" not in high
    assert low["reasoning_effort"] == "low" and high["reasoning_effort"] == "high"
    assert fingerprint(low) != fingerprint(high)
    low.pop("reasoning_effort")
    high.pop("reasoning_effort")
    assert low == high
    assert json.loads(high["messages"][1]["content"]) == context


def test_experiment_freezes_before_dispatch_and_rejects_input_changes(
    tmp_path, monkeypatch
):
    from ml.semantic_feed_v1 import experiment

    monkeypatch.setattr(experiment, "STORAGE", tmp_path)
    bundle = experiment.prepare()
    assert len(bundle["development"]) == 24 and len(bundle["holdout"]) == 12
    assert experiment.prepare() == bundle
    path = tmp_path / "inputs.json"
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["development"][0]["context"]["event_modality"] = "occurred"
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="frozen inputs changed"):
        experiment.prepare()
