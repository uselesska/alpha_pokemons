from datetime import date, datetime

from ml.eval.scripts.compare_product_feed import (
    blind_review,
    freshness,
    report,
    snapshot_rows,
)

AS_OF = date(2026, 11, 25)


def test_production_evaluation_uses_stored_rank_and_hides_order_from_reviewers():
    def item(card_id, day, rank):
        return {
            "insight": {
                "id": card_id,
                "company_id": "U_1",
                "role": "cfo",
                "status": "published",
                "event_published_at": f"2026-11-{day:02}T00:00:00Z",
                "rank_score": rank,
                "card": {
                    "headline": card_id,
                    "event": {},
                    "why_it_matters": [],
                    "sources": [],
                    "relevance": {"score": 1},
                    "ranking": {"score": rank},
                },
            }
        }

    feeds = snapshot_rows(
        {
            "schema_version": "demo-snapshot/1",
            "items": [
                item("strong", 1, 39),
                *(item(f"weak{i}", 21 + i, 26) for i in range(5)),
            ],
        }
    )
    blind = list(blind_review(feeds))
    assert all(
        row["grade"] is None and not {"ranking", "rank_score", "relevance"} & row.keys()
        for row in blind
    )
    assert report(feeds, {}, as_of=AS_OF)["rank"]["p_at_k"] is None
    grades = {
        "U_1:cfo": {
            row["review_id"]: 3 if row["headline"] == "strong" else 0 for row in blind
        }
    }
    result = report(feeds, grades, as_of=AS_OF)
    assert result["date"]["p_at_k"] == result["date"]["ndcg_at_k"] == 0
    assert result["rank"]["p_at_k"] == 0.2
    assert result["rank"]["ndcg_at_k"] == 1


def test_freshness_is_bounded_and_uses_utc_publication_day():
    assert freshness(datetime.fromisoformat("2026-11-26T01:00:00+03:00"), AS_OF) == 12
    assert freshness(datetime.fromisoformat("2026-11-14T00:00:00Z"), AS_OF) == 1
    assert freshness(datetime.fromisoformat("2026-11-13T00:00:00Z"), AS_OF) == 0
    assert freshness(datetime.fromisoformat("2026-11-01T00:00:00Z"), AS_OF) == 0
    assert freshness(datetime.fromisoformat("2026-11-26T00:00:00Z"), AS_OF) == 0


def test_candidate_replay_does_not_mix_with_published_cards():
    row = {
        "id": "example",
        "company_id": "U_1",
        "role": "cfo",
        "status": "candidate",
        "event_published_at": "2026-11-25T00:00:00Z",
        "rank_score": 26,
    }
    items = [{"insight": row}]
    assert not snapshot_rows({"schema_version": "demo-snapshot/1", "items": items})
    feeds = snapshot_rows(
        {"schema_version": "feed-ranking-candidates/1", "items": items}
    )
    comparison = report(feeds, {}, as_of=AS_OF)
    assert comparison["cards"] == 1
    assert comparison["feeds_with_at_least_five_cards"] == 0
    assert comparison["rank"]["ndcg_at_k"] is None
