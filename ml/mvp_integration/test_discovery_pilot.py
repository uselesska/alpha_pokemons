from types import SimpleNamespace

import pytest

from ml.mvp_integration.background import PILOT_VERSION, discovery_mode, pilot_events
from ml.semantic_feed_v1.semantic import fingerprint


def test_pilot_fails_closed_outside_its_database(monkeypatch):
    monkeypatch.setenv("ML_DISCOVERY_VERSION", PILOT_VERSION)
    prod = SimpleNamespace(info=SimpleNamespace(dbname="radar"))
    with pytest.raises(ValueError, match="discovery_v3_requires_pilot_database"):
        discovery_mode(prod)

    pilot = SimpleNamespace(info=SimpleNamespace(dbname="radar_discovery_v3"))
    monkeypatch.setenv("ML_EVENT_SOURCE", "corpus_first")
    monkeypatch.setenv("ML_DISCOVERY_ROUTES", "high,review")
    monkeypatch.delenv("ML_CORPUS_DATABASE_URL", raising=False)
    assert discovery_mode(pilot) == (True, {"high", "review"})
    monkeypatch.setenv("ML_CORPUS_DATABASE_URL", "postgresql:///radar")
    with pytest.raises(ValueError, match="discovery_v3_requires_local_corpus"):
        discovery_mode(pilot)


def test_pilot_semantic_respects_exact_event_identity_and_selected_routes():
    selected = {"event_id": "matched", "fact": "verified"}
    sibling = {"event_id": "unselected"}
    evidence = [
        {
            "event_id": "matched",
            "event_fingerprint": fingerprint(selected),
            "route": "review",
            "discovery_version": PILOT_VERSION,
        }
    ]
    assert pilot_events([selected, sibling], evidence, {"high", "review"}) == [selected]
    assert pilot_events([selected], evidence, {"high"}) == []
    assert pilot_events([{**selected, "fact": "changed"}], evidence, {"review"}) == []
