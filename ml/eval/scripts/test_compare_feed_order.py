from datetime import date

import pytest

from ml.eval.scripts.compare_feed_order import compare


def card(card_id, date, relevance, *, role="cfo", status="published", impact=0):
    return {
        "insight": {
            "id": card_id,
            "company_id": "company",
            "role": role,
            "status": status,
            "event_published_at": date,
            "impact_score": impact,
            "card": {"relevance": {"score": relevance}} if relevance is not None else {},
        }
    }


def test_relevance_changes_order_and_top_membership_with_frozen_feed():
    snapshot = {
        "schema_version": "demo-snapshot/1",
        "items": [
            card("b", "2026-11-23T03:00:00+03:00", 0.4),
            card("a", "2026-11-23T00:00:00Z", 0.4),
            card("older", "2026-11-22T00:00:00Z", 1.0),
            card("legacy", "2026-11-21T00:00:00Z", None, impact=0.9),
            card("hidden", "2026-11-24T00:00:00Z", 1.0, status="hidden"),
            card("owner", "2026-11-24T00:00:00Z", 1.0, role="owner"),
        ],
    }
    grades = {"a": 1, "b": 0, "older": 3, "legacy": 0, "owner": 3}
    report = compare(snapshot, k=2, grades=grades)
    cfo, owner = report["per_feed"]
    assert cfo["current_top"] == ["legacy", "a"]
    assert cfo["relevance_first_top"] == ["older", "a"]
    assert cfo["ndcg_at_k"]["current"] < cfo["ndcg_at_k"]["relevance_first"] == 1
    assert cfo["missing_relevance"] == 1
    assert owner["current_top"] == owner["relevance_first_top"] == ["owner"]
    assert report["feeds_with_changed_top_membership"] == 1
    assert report["ndcg_comparable_feeds"] == 1
    del grades["older"]
    assert compare(snapshot, k=2, grades=grades)["mean_ndcg_at_k"] is None


def test_evidence_breaks_relevance_ties_without_promoting_forecast_or_expired_deadline():
    snapshot = {
        "schema_version": "demo-snapshot/1",
        "items": [
            card("stronger", "2026-11-08T00:00:00Z", 1.0),
            card("forecast", "2026-11-25T00:00:00Z", 0.8),
            card("missing", "2026-11-24T00:00:00Z", 0.8),
            card("expired", "2026-11-23T00:00:00Z", 0.8),
            card("far", "2026-11-22T00:00:00Z", 0.8),
            card("urgent", "2026-11-20T00:00:00Z", 0.8),
        ],
    }
    signals = {
        "forecast": {"modality": "forecast", "evidence_ref": "forecast:0", "action_due_on": "2026-11-26"},
        "expired": {"modality": "occurred", "evidence_ref": "expired:0", "action_due_on": "2026-11-24"},
        "far": {"modality": "occurred", "evidence_ref": "far:0", "action_due_on": "2026-12-10"},
        "urgent": {"modality": "announced", "evidence_ref": "urgent:0", "action_due_on": "2026-12-09"},
    }
    grades = {"stronger": 3, "forecast": 0, "missing": 0, "expired": 1, "far": 1, "urgent": 3}
    report = compare(snapshot, k=5, grades=grades, signals=signals, as_of=date(2026, 11, 25))
    feed = report["per_feed"][0]
    assert feed["relevance_first_top"] == ["stronger", "forecast", "missing", "expired", "far"]
    assert feed["modality_tiebreak_top"] == ["stronger", "expired", "far", "urgent", "forecast"]
    assert feed["evidence_tiebreak_top"] == ["stronger", "urgent", "expired", "far", "forecast"]
    assert feed["ndcg_at_k"]["evidence_tiebreak"] > feed["ndcg_at_k"]["relevance_first"]
    assert report["feeds_with_evidence_tiebreak_membership_change"] == 1
    assert report["cards_with_evidence_signals"] == 4
    reversed_snapshot = {**snapshot, "items": list(reversed(snapshot["items"]))}
    assert report == compare(reversed_snapshot, k=5, grades=grades, signals=signals, as_of=date(2026, 11, 25))
    assert report["cards_with_urgent_deadlines"] == 1
    assert report["paired_ndcg_at_k"]["evidence_tiebreak_vs_modality_tiebreak"] == {
        "improved": 1,
        "worsened": 0,
        "tied": 0,
    }

    no_evidence = compare(snapshot, signals={}, as_of=date(2026, 11, 25))["per_feed"][0]
    assert no_evidence["evidence_tiebreak_top"] == no_evidence["relevance_first_top"]


def test_deadline_orders_closer_dates_first_and_keeps_unscored_cards_in_chronological_order():
    snapshot = {
        "schema_version": "demo-snapshot/1",
        "items": [
            card("tomorrow", "2026-11-25T00:00:00Z", 0.8),
            card("today", "2026-11-24T00:00:00Z", 0.8),
            card("unscored-new", "2026-11-23T00:00:00Z", None),
            card("unscored-older", "2026-11-22T00:00:00Z", None),
        ],
    }
    signals = {
        "tomorrow": {"modality": "occurred", "evidence_ref": "a:0", "action_due_on": "2026-11-26"},
        "today": {"modality": "announced", "evidence_ref": "b:0", "action_due_on": "2026-11-25"},
        "unscored-older": {"modality": "occurred", "evidence_ref": "d:0", "action_due_on": "2026-11-25"},
    }
    grades = {"tomorrow": 3, "today": 0, "unscored-new": 0, "unscored-older": 0}
    report = compare(snapshot, grades=grades, signals=signals, as_of=date(2026, 11, 25))
    feed = report["per_feed"][0]
    assert feed["modality_tiebreak_top"] == ["tomorrow", "today", "unscored-new", "unscored-older"]
    assert feed["evidence_tiebreak_top"] == ["today", "tomorrow", "unscored-new", "unscored-older"]
    assert report["paired_ndcg_at_k"]["evidence_tiebreak_vs_modality_tiebreak"]["worsened"] == 1


@pytest.mark.parametrize(
    ("row", "options", "error"),
    [
        (
            card("one", "2026-11-26T00:00:00Z", 0.8),
            {"signals": {}, "as_of": date(2026, 11, 25)},
            "after the evaluation date",
        ),
        (card("one", "2026-11-25T00:00:00", 0.8), {}, "requires a timezone"),
        (card("one", "2026-11-25T00:00:00Z", float("nan")), {}, "invalid score"),
        (card("one", "2026-11-25T00:00:00Z", 0.8), {"grades": {"one": True}}, "grades must map"),
        (card("one", "2026-11-25T00:00:00Z", 0.8), {"signals": {}}, "as_of date"),
        (
            card("one", "2026-11-25T00:00:00Z", 0.8),
            {"signals": {"other": {}}, "as_of": date(2026, 11, 25)},
            "signals must map published card IDs",
        ),
        (
            card("one", "2026-11-25T00:00:00Z", 0.8),
            {"signals": {"one": {"modality": "occurred", "evidence_ref": " "}}, "as_of": date(2026, 11, 25)},
            "missing evidence reference",
        ),
        (
            card("one", "2026-11-25T00:00:00Z", 0.8),
            {
                "signals": {"one": {"modality": "occurred", "evidence_ref": "a:0", "action_due_on": "2026-W48-3"}},
                "as_of": date(2026, 11, 25),
            },
            "action_due_on must be YYYY-MM-DD",
        ),
    ],
)
def test_comparison_rejects_ambiguous_inputs(row, options, error):
    with pytest.raises(ValueError, match=error):
        compare({"schema_version": "demo-snapshot/1", "items": [row]}, **options)
