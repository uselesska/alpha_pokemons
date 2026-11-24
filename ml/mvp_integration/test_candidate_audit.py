from ml.mvp_integration.candidate_audit import summarize


def test_fanout_deduplicates_profile_versions_but_counts_stale_queue_rows():
    rows = [
        {
            "news_id": 1,
            "company_id": "a",
            "profile_hash": "old",
            "reasons": ["financing_research"],
            "priority": 1,
            "status": "pending",
        },
        {
            "news_id": 1,
            "company_id": "a",
            "profile_hash": "current",
            "reasons": ["financing_research"],
            "priority": 1,
            "status": "pending",
            "active_recent": True,
        },
        {
            "news_id": 1,
            "company_id": "b",
            "profile_hash": "b1",
            "reasons": ["financing_research", "trade_country_research"],
            "priority": 0,
            "status": "failed",
        },
    ]
    report = summarize(rows, {"a": "current", "b": "b1"})
    assert report["total_pair_rows"] == 3
    assert report["max_companies_per_news"] == 2
    assert report["cohort_counts"]["stale_or_unknown_profile"] == 1
    assert report["cohort_counts"]["active_last_7d"] == 1
    assert report["sole_reason_pair_counts"] == {"financing_research": 2}
    assert report["reasons_pair_counts_nonexclusive"]["financing_research"] == 3
    assert report["highest_fanout_news"][0]["current_companies"] == 2


def test_empty_audit_is_valid():
    report = summarize([], {})
    assert report["mean_companies_per_news_with_pairs"] == 0
    assert report["max_companies_per_news"] == 0
