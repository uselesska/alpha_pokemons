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


def test_rate_groups_require_the_same_regulator_and_decision_date():
    first = event("ru")
    foreign = event("tr", subject="Центробанк Турции")
    assert make_report([first, foreign])["groups"] == []

    a, b = event("a", day="2026-11-24"), event("b", day="2026-11-24")
    for row, day in [(a, "20"), (b, "21")]:
        row["sources"][0]["evidence"][0]["quote"] = (
            f"Банк России {day} ноября 2026 года повысил ключевую ставку до 16%. "
            "Ставка действует с 2026-11-24."
        )
    assert make_report([a, b])["groups"] == []


def test_basis_points_and_percentage_points_are_compared():
    a, b = event("a"), event("b")
    for row, change in [(a, "100 б. п."), (b, "1 п. п.")]:
        row["sources"][0]["evidence"][0]["quote"] = (
            f"ЦБ РФ 2026-11-23 повысил ключевую ставку на {change} до 16%."
        )
    same = make_report([a, b])
    assert len(same["groups"]) == 1
    assert same["decisions"][0]["attributes"]["left"]["delta_bps"] == "100"
    b["sources"][0]["evidence"][0]["quote"] = b["sources"][0]["evidence"][0][
        "quote"
    ].replace("1 п.", "2 п.")
    assert make_report([a, b])["groups"] == []


def test_modified_report_is_rejected_before_it_can_contaminate_the_next_run():
    import pytest

    rows = [event("a"), event("b")]
    previous = make_report(rows)
    previous["decisions"][0]["decision"] = "different_event"
    with pytest.raises(ValueError, match="report fingerprint mismatch"):
        make_report(rows, previous=previous)


def test_only_disjoint_publications_reach_pair_comparison_and_model_review():
    first = event("a")
    same_publication = event("b")
    same_publication["sources"][0]["source_news_id"] = "a"
    another_publication = event("c")
    overlapping = event("d")
    overlapping["sources"].append(first["sources"][0])
    unknown = event("e")
    del unknown["sources"][0]["source_news_id"]
    rows = [first, same_publication, another_publication, overlapping, unknown]
    for row in rows:
        row["category"] = "corporate"
        row["sources"][0]["cluster_id"] = 7

    reviewed = []

    def review(left, right, reason):
        reviewed.append((left["event_id"], right["event_id"]))
        return {"decision": "uncertain", "reason": "test_review"}

    report = make_report(rows, review=review)
    assert reviewed == [("a", "c"), ("b", "c"), ("c", "d")]
    assert len(report["decisions"]) == 3
    assert report["groups"] == []


def test_shared_publication_prevents_an_otherwise_verified_rate_match():
    first, second = event("a"), event("b")
    second["sources"][0]["source_news_id"] = "a"
    report = make_report([first, second])
    assert report["decisions"] == []
    assert report["groups"] == []
