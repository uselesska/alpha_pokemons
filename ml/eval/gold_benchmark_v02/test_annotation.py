import copy

import pytest

from ml.eval.gold_benchmark_v02.annotation import article_inputs, build_matrix, sha256


def test_blinded_pack_uses_exact_approved_source_and_omits_prior_labels():
    key = "radar_ml_dev:7"
    payload = {
        "id": "test_0123456789ab",
        "title": "Заголовок",
        "body": "Ставка сохранена.",
        "published_at": "2026-11-25T00:00:00Z",
        "source_id": "test",
        "url": "https://example.invalid",
        "author": "private",
    }
    frozen = {
        "news": [
            {
                "id": 7,
                "input_hash": "version-hash",
                "payload": payload,
                "events": [{"hidden": True}],
                "artifact_status": "ready",
            }
        ]
    }
    item = {"news_key": key, "input_hash": "version-hash"}
    inventory = {
        **item,
        "source_news_id": payload["id"],
        "body_sha256": sha256(payload["body"]),
        "title_sha256": sha256(payload["title"]),
    }
    approval = {**item, "basis": "fixture approval"}
    articles = article_inputs(
        frozen, [{**item, "route": "high"}], [inventory], [approval]
    )
    assert articles[0]["body"] == payload["body"]
    assert set(articles[0]) == {
        "news_key",
        "input_hash",
        "body_sha256",
        "source_news_id",
        "title",
        "body",
        "published_at",
        "source_id",
        "url",
    }
    frozen["news"][0]["payload"]["body"] += " changed"
    with pytest.raises(ValueError, match="source version mismatch"):
        article_inputs(frozen, [item], [inventory], [approval])


def test_two_completed_reviews_and_adjudication_define_matrix_including_zero_articles():
    a = {
        "news_key": "art-1",
        "input_hash": "news-a",
        "title": "ставка",
        "body": "Ставка сохранена.",
    }
    b = {
        "news_key": "art-2",
        "input_hash": "news-b",
        "title": "нет",
        "body": "Нет значимых событий.",
    }
    event = {
        "local_event_id": "e1",
        "actor": "ЦБ",
        "action": "сохранил",
        "object": "ставку",
        "time": None,
        "scope": None,
        "event_type": "key_rate",
        "modality": "occurred",
        "significance_reason": "Решение по ставке.",
        "evidence": [{"field": "body", "start": 0, "end": 16}],
    }
    portfolio = [
        {"company_id": f"U_{i}", "profile_fingerprint": str(i)} for i in range(8)
    ]

    def review(identity):
        return [
            {
                "news_key": a["news_key"],
                "input_hash": a["input_hash"],
                "reviewer_id": identity,
                "review_status": "complete",
                "events": [copy.deepcopy(event)],
            },
            {
                "news_key": b["news_key"],
                "input_hash": b["input_hash"],
                "reviewer_id": identity,
                "review_status": "zero_confirmed",
                "zero_event_reason": "Прочитана вся статья.",
                "events": [],
            },
        ]

    results = build_matrix(
        [a, b],
        portfolio,
        review("reviewer_a"),
        review("reviewer_b"),
        review("adjudicator"),
    )
    assert len(results) == 8
    assert {row["event_key"] for row in results} == {"art-1:e1"}
    assert all(
        row["status"] == "not_started" and row["semantic_label"] is None
        for row in results
    )
    bad = review("reviewer_b")
    bad[0]["events"][0]["evidence"][0]["end"] = 100
    with pytest.raises(ValueError, match="invalid evidence range"):
        build_matrix(
            [a, b], portfolio, review("reviewer_a"), bad, review("adjudicator")
        )
    with pytest.raises(ValueError, match="duplicate company_id"):
        build_matrix(
            [a, b],
            portfolio + [portfolio[0]],
            review("reviewer_a"),
            review("reviewer_b"),
            review("adjudicator"),
        )
