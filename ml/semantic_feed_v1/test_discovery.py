import json
from copy import deepcopy
from pathlib import Path

import pytest

from ml.company_event_matching_v1.matching import load_profiles, rank
from ml.news_events_v1.contracts import Extraction, Fact, NewsEvent, Processing
from ml.news_events_v1.pipeline import assemble, read_snapshot
from ml.semantic_feed_v1.discovery import VERSION, discover


@pytest.fixture(scope="module")
def data():
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    frozen = json.loads(
        Path("ml/company_event_matching_v1/ml042/fixtures.json").read_text(
            encoding="utf-8"
        )
    )
    return {p["company_id"]: p for p in profiles}, {n.id: n for n in news}, frozen


def test_frozen_positive_recovery_and_ambiguous_country(data):
    profiles, news, frozen = data
    events = [NewsEvent.model_validate(e) for e in frozen["events"]]
    positive = next(c for c in frozen["cases"] if c["expected_level"] == "conditional")
    cards = discover(profiles[positive["company_id"]], events, news)
    assert positive["news_id"] in {c["news_id"] for c in cards}
    profile = profiles["U_27148"]
    cards = discover(profile, events, news)
    diesel = next(c for c in cards if c["news_id"] == "lenta_economics_0e70e42511ad")
    assert "reported_trade_country" in diesel["reasons"]
    assert diesel["applicability"] == "research_candidate"
    assert any("FTS country" in m for m in diesel["missing_evidence"])
    assert diesel["pair_id"] == f"U_27148:{diesel['event_id']}"
    assert diesel["discovery_version"] == VERSION
    assert all(
        f["source_ref"].startswith("profile:U_27148:")
        for f in diesel["matched_features"]
    )
    assert discover(profile, events * 2, news) == discover(
        profile, list(reversed(events)), news
    )


def test_new_type_subject_recovery_and_unrelated_industry(data):
    profiles, news_by_id, _ = data
    profile = profiles["U_27148"]
    news = next(iter(news_by_id.values())).model_copy(
        update={"title": "Новые требования к продаже дизельного топлива", "lead": ""}
    )
    event = assemble(
        news,
        Extraction(
            status="ok",
            event_type="regulation",
            assertion_status="proposed",
            summary=news.title,
            facts=[Fact(quote=news.title, field="title", assertion_status="proposed")],
            information_gaps=[],
        ),
        Processing(model="saved", prompt_version="test", date_guessed=False),
    )
    assert rank(profile, [event], {news.id: news}) == []
    cards = discover(profile, [event], {news.id: news})
    assert cards and "subject_activity:fuel" in cards[0]["reasons"]
    assert cards[0]["assertion_status"] == "proposed"
    assert cards[0]["subject_matches"][0]["event_evidence_refs"] == [
        f"news:{news.id}:fact:0"
    ]
    assert "regulated activity" in cards[0]["missing_evidence"][0]
    other = deepcopy(profile)
    other["raw"]["MAINOKVED_NAME"] = "Строительство жилых зданий"
    assert discover(other, [event], {news.id: news}) == []


def test_source_and_profile_identity_validation(data):
    profiles, news, frozen = data
    profile = deepcopy(profiles["U_27148"])
    event = NewsEvent.model_validate(frozen["events"][0])
    profile["raw"]["SYNTHETIC_U"] = "U_1"
    with pytest.raises(ValueError, match="company identity"):
        discover(profile, [event], news)
    event.url = "https://wrong.example"
    with pytest.raises(ValueError, match="source mismatch"):
        discover(profiles["U_27148"], [event], news)


def test_frozen_unsupported_commodity_and_foreign_financing(data):
    profiles, news, frozen = data
    events = {e["news_id"]: NewsEvent.model_validate(e) for e in frozen["events"]}
    for name in ("gold_regulation_other_industry", "oil_without_observed_exposure"):
        case = next(c for c in frozen["cases"] if c["case"] == name)
        assert (
            discover(profiles[case["company_id"]], [events[case["news_id"]]], news)
            == []
        )
    case = next(c for c in frozen["cases"] if c["case"] == "turkish_rate_negative")
    card = discover(profiles[case["company_id"]], [events[case["news_id"]]], news)[0]
    assert card["verification_status"] == "review_required"
    assert any("foreign financing" in item for item in card["missing_evidence"])
