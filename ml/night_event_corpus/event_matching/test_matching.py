from ml.night_event_corpus.event_matching.matching import make_report


def event(event_id, day="2026-11-23", rate="16", modality="occurred", subject="ЦБ РФ"):
    text = f"{subject} {day} повысил ключевую ставку с 15% до {rate}%."
    return {
        "event_id": event_id,
        "version": 1,
        "category": "monetary_policy",
        "subject": subject,
        "modality": modality,
        "event_date_text": day,
        "sources": [
            {
                "news_version_id": event_id,
                "published_at": "2026-11-23T12:00:00+00:00",
                "source_news_id": event_id,
                "evidence": [
                    {"quote": text, "field": "body", "start": 0, "end": len(text)}
                ],
            }
        ],
    }


def test_same_decision_groups_separately_from_forecast_and_other_decision():
    rows = [
        event("a"),
        event("b", subject="Банк России"),
        event("c", modality="forecast"),
        event("d", day="2026-11-24"),
        event("e", rate="17"),
    ]
    report = make_report(rows)
    assert report == make_report(list(reversed(rows)))
    assert [[m["event_id"] for m in g["members"]] for g in report["groups"]] == [
        ["a", "b"]
    ]
    decisions = {
        (p["left"]["event_id"], p["right"]["event_id"]): p["decision"]
        for p in report["decisions"]
    }
    assert decisions["a", "c"] == "different_event"
    assert decisions["a", "e"] == "possible_correction"


def test_ambiguous_values_cannot_form_transitive_group():
    a, b, c = event("a"), event("b"), event("c")
    b["sources"][0]["evidence"][0]["quote"] = (
        "ЦБ РФ 2026-11-23 повысил ключевую ставку до 16%."
    )
    c["sources"][0]["evidence"][0]["quote"] = (
        "ЦБ РФ 2026-11-23 повысил ключевую ставку с 14% до 16%."
    )
    report = make_report([a, b, c])
    assert len(report["groups"]) == 1
    assert len(report["groups"][0]["members"]) == 2


def test_incremental_reuses_earlier_versioned_decision():
    old = make_report([event("a"), event("b")])
    new = make_report([event("a"), event("b"), event("c")], previous=old)
    assert new["decisions"][:2][0] == old["decisions"][0]
    assert len(new["groups"][0]["members"]) == 3
