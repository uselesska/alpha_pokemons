"""Real saved fish research misses; no fabricated acceptance labels."""

import pytest

from ml.company_event_matching_v1.evaluate_quality import load
from ml.semantic_feed_v1.discovery import discover


@pytest.fixture(scope="module")
def corpus():
    news, events, profiles = load()
    return news, events, {p["company_id"]: p for p in profiles}


def test_real_fish_miss_recovered_as_research_only(corpus):
    news, events, profiles = corpus
    profile = profiles["U_102920"]
    first = discover(profile, events, news)
    second = discover(profile, events, news, version="discovery/2")
    fish_id = "lenta_economics_44ad8aeab2bc"
    assert fish_id not in {p["event_id"] for p in first}
    fish = next(p for p in second if p["event_id"] == fish_id)
    assert fish["applicability"] == "research_candidate"
    assert fish["verification_status"] == "review_required"
    assert fish["discovery_version"] == "discovery/2"
    assert "subject_activity:fish" in fish["reasons"]
    assert fish["subject_matches"][0]["event_evidence_refs"]
    feature = next(f for f in fish["matched_features"] if f["path"] == "raw.MAINOKVED_NAME")
    assert "рыбу" in feature["value"]
    assert feature["evidence"] == profile["provenance"]["raw"]["MAINOKVED_NAME"]
    assert "Confirmed economic bridge" in fish["missing_evidence"][-1]


def test_construction_not_added_to_fish_and_country_not_currency(corpus):
    news, events, profiles = corpus
    construction = discover(profiles["U_111822"], events, news, version="discovery/2")
    assert "lenta_economics_44ad8aeab2bc" not in {p["event_id"] for p in construction}
    fx = discover(profiles["U_20244"], events, news, version="discovery/2")
    assert "prime_c296ae16c87e" not in {p["event_id"] for p in fx}


def test_frozen_default_count_and_v2_scope(corpus):
    news, events, profiles = corpus
    first = {p["pair_id"]: p for profile in profiles.values() for p in discover(profile, events, news)}
    second = {p["pair_id"]: p for profile in profiles.values() for p in discover(profile, events, news, version="discovery/2")}
    assert len(first) == 4443
    assert set(first) <= set(second)
    assert set(second) - set(first)
    assert all("subject_activity:fish" in second[k]["reasons"] for k in set(second) - set(first))
    for key, original in first.items():
        assert {**original, "discovery_version": "discovery/2"} == second[key]


def test_unknown_version_rejected(corpus):
    news, events, profiles = corpus
    with pytest.raises(ValueError, match="unsupported discovery version"):
        discover(profiles["U_102920"], events, news, version="discovery/unknown")
