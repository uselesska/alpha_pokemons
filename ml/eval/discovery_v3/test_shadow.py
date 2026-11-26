import pytest

from ml.eval.discovery_v3 import shadow


def test_legacy_fanout_is_counted_by_event_and_reserve_is_auditable(monkeypatch):
    profile = {"company_id": "U_1"}
    news = {
        "id": 101,
        "payload": {},
        "artifact_status": "ready",
        "events": [
            {"event_id": "rate", "event_type": "key_rate"},
            {"event_id": "labour", "event_type": "labour_market"},
        ],
    }
    monkeypatch.setattr(shadow, "legacy_reasons", lambda _profile, _news: ["finance"])

    def score(_news, event, _profile):
        strong = event["event_id"] == "rate"
        return {
            "baseline_reasons": ["finance"] if strong else [],
            "route": "high" if strong else "reserve",
            "reasons": ["finance"] if strong else [],
        }

    monkeypatch.setattr(shadow, "score_event", score)
    sample = {
        "news": [news],
        "profiles": [profile],
        "pairs": [],
        "positives": [
            {
                "news_id": 101,
                "company_id": "U_1",
                "event_id": "labour",
                "profile_hash": shadow.fingerprint(profile),
                "event_fingerprint": shadow.fingerprint(news["events"][1]),
            }
        ],
    }
    summary, rows = shadow.compare(sample)
    assert summary["counts"] == {
        "A": 2,
        "B": 1,
        "C_high": 1,
        "C_review": 0,
        "C_reserve": 1,
    }
    assert summary["reduction_high"] == pytest.approx(0.5)
    assert summary["known_positives"]["C_high"] == 0
    assert summary["known_positives"]["C_all"] == 1
    assert [row["event_id"] for row in rows if row["legacy_removed_from_high"]] == [
        "labour"
    ]
