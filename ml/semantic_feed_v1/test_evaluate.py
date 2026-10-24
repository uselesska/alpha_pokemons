from ml.semantic_feed_v1.evaluate import compare


def test_technical_failure_is_not_economic_rejection():
    rows = [
        {
            "case_id": "positive",
            "event_id": "e1",
            "company_id": "c",
            "decision": "supported_conditional",
        },
        {
            "case_id": "negative",
            "event_id": "e2",
            "company_id": "c",
            "decision": "no_match",
        },
        {
            "case_id": "technical",
            "event_id": "e3",
            "company_id": "c",
            "decision": "supported_conditional",
        },
        {
            "case_id": "missing",
            "event_id": "e4",
            "company_id": "c",
            "decision": "supported_conditional",
        },
    ]
    result = compare(
        rows,
        {
            ("e1", "c"): "no_match",
            ("e2", "c"): "direct",
            ("e3", "c"): "verification_unavailable",
        },
    )
    assert result["counts"] == {
        "assessed": 2,
        "accepted": 1,
        "false_rejection_proxy": 1,
        "false_acceptance_proxy": 1,
        "unassessed": 2,
    }
    assert result["independent_human"] is False


def test_frozen_diagnostics_and_holdout_preserve_evidence_and_partition():
    import json

    from ml.semantic_feed_v1.evaluate import REPORTS

    diagnostic = json.loads(
        (REPORTS / "review-diagnostics.json").read_text(encoding="utf-8")
    )
    holdout = json.loads((REPORTS / "frozen-holdout.json").read_text(encoding="utf-8"))
    assert len(diagnostic["pairs"]) == 57
    packet_ids = {p["news_id"] for p in diagnostic["pairs"]}
    for row in diagnostic["pairs"]:
        assert row["independent_human"] is False
        assert row["event_evidence"] and row["short_rationale"]
        assert all(
            f["source_ref"] == f"profile:{row['company_id']}:{f['path']}"
            for f in row["company_evidence"]
        )
    assert len(holdout["pairs"]) == 12
    assert len(holdout["topic_clusters"]) == 6
    for group in holdout["topic_clusters"]:
        assert not packet_ids.intersection(group["members"])
    for row in holdout["pairs"]:
        assert row["pair_id"] == f"{row['company_id']}:{row['event_id']}"
        assert row["human_decision"] is None and row["semantic_decision"] is None
