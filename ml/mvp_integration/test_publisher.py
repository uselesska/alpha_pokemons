"""Publication tests use synthetic test responses in temporary PostgreSQL schemas."""

import json
import os
from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ml.fulltext_recommendations import run
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture
from ml.mvp_integration.presentation import present
from ml.mvp_integration.publisher import publish
from ml.mvp_integration.smoke import ROOT
from ml.semantic_feed_v1.semantic import fingerprint


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is required")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb

    schema = "publisher_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
        try:
            with psycopg.connect(
                isolated, autocommit=True, row_factory=dict_row
            ) as conn:
                for path in sorted(
                    (ROOT / "services/go-api/migrations").glob("*.up.sql")
                ):
                    conn.execute(path.read_text(encoding="utf-8"))
                item = item_fixture.__wrapped__()
                item.news.body = "Ставка: 15%. " + item.news.body
                result, trace = run(item, FakeInference())
                candidate = result["candidate"]
                from ml.mvp_integration import trace_bridge

                trace["inference_receipts"] = [{"cache_hit": True, "test_only": True}]
                traces = tmp_path / "synthetic-test-traces"
                traces.mkdir()
                (traces / (fingerprint(trace) + ".json")).write_text(json.dumps(trace))
                monkeypatch.setattr(trace_bridge, "WORKER_TRACES", traces)
                monkeypatch.setattr(
                    trace_bridge, "verify_receipts", lambda receipts: None
                )
                # Go omits unset optional JSON properties when it stores a publication.
                news_payload = item.news.model_dump(exclude={"author", "fetch_error"})
                conn.execute(
                    "INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload) VALUES(%s,%s,%s,%s)",
                    (
                        item.news.id,
                        item.news.schema_version,
                        fingerprint(news_payload),
                        Jsonb(news_payload),
                    ),
                )
                conn.execute(
                    "INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload) VALUES(%s,%s,%s,%s)",
                    (
                        item.company_id,
                        item.profile_schema_version,
                        fingerprint(item.company_profile),
                        Jsonb(item.company_profile),
                    ),
                )
                conn.execute(
                    "INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version) VALUES(1,1,%s,%s,%s)",
                    (item.company_id, item.role, item.pipeline_version),
                )
                conn.execute(
                    "INSERT INTO insight_candidates(job_id,company_id,payload) VALUES(1,%s,%s)",
                    (item.company_id, Jsonb(candidate)),
                )
                conn.execute(
                    "INSERT INTO users(id,login,password_hash,access_role) VALUES('test_reviewer','test_reviewer','test-only-no-login','admin')"
                )
                ratings = {
                    "impact": {"direction": "mixed", "level": "low", "score": 0.0},
                    "relevance_score": 0.0,
                    "consequence_level": "low",
                    "confidence": "low",
                }
                card = present(candidate, item, ratings=ratings)
                review = {
                    "schema_version": "ml-human-review/1",
                    "candidate_id": 1,
                    "candidate_hash": fingerprint(candidate),
                    "card_hash": fingerprint(card),
                    "human_approved": True,
                    "reviewer": "test_reviewer",
                    "reviewed_at": datetime.now(UTC).isoformat(),
                    "ratings": ratings,
                }
                yield conn, card, review
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def test_card_claims_keep_the_verified_quote(prepared):
    _, card, _ = prepared
    fact = card["event"]["facts"][0]
    quote = {"source_id": fact["source_ids"][0], "quote": fact["text"]}
    assert fact["citations"] == [quote]
    assert card["why_it_matters"][0]["citations"] == [quote]
    assert "citations" not in card["actions"][0]


def test_publish_requires_explicit_review_and_writes_nothing(prepared):
    conn, card, review = prepared
    review["human_approved"] = False
    with pytest.raises(ValueError, match="explicit_human_review_required"):
        publish(conn, 1, card, review)
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0
    assert (
        conn.execute("SELECT verification_status FROM insight_candidates").fetchone()[
            "verification_status"
        ]
        == "review_required"
    )


def test_publish_is_atomic_idempotent_and_records_human_receipt(prepared):
    conn, card, review = prepared
    assert publish(conn, 1, card, review) == card["id"]
    assert publish(conn, 1, card, review) == card["id"]
    assert (
        conn.execute(
            "SELECT count(*) AS n FROM insights WHERE status='published'"
        ).fetchone()["n"]
        == 1
    )
    assert (
        conn.execute("SELECT count(*) AS n FROM ml_candidate_reviews").fetchone()["n"]
        == 1
    )
    assert (
        conn.execute("SELECT count(*) AS n FROM agent_trace_steps").fetchone()["n"] == 6
    )
    assert (
        conn.execute("SELECT verification_status FROM insight_candidates").fetchone()[
            "verification_status"
        ]
        == "approved"
    )
    assert (
        conn.execute(
            "SELECT payload->>'verification_status' AS original FROM insight_candidates"
        ).fetchone()["original"]
        == "review_required"
    )


def test_modified_claims_cannot_be_approved_by_rehashing(prepared):
    conn, card, review = prepared
    modified = deepcopy(card)
    modified["why_it_matters"][0]["text"] = "Unsupported replacement claim."
    review["card_hash"] = fingerprint(modified)
    with pytest.raises(ValueError, match="card_not_derived_from_validated_candidate"):
        publish(conn, 1, modified, review)
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0


def test_reviewer_must_be_active_admin(prepared):
    conn, card, review = prepared
    conn.execute("UPDATE users SET active=false WHERE id='test_reviewer'")
    with pytest.raises(ValueError, match="active_admin_reviewer_required"):
        publish(conn, 1, card, review)
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0


def test_repeated_collected_publication_reuses_version_and_job(prepared):
    from ml.mvp_integration.intake import submit

    conn, _, _ = prepared
    item = item_fixture.__wrapped__()
    raw = conn.execute("SELECT payload FROM current_news_inputs").fetchone()["payload"]
    for _ in range(2):
        assert (
            submit(conn, raw, item.company_profile, item.role, item.pipeline_version)
            == 1
        )

    assert (
        conn.execute("SELECT count(*) AS n FROM news_input_versions").fetchone()["n"]
        == 1
    )
    assert (
        conn.execute("SELECT count(*) AS n FROM recommendation_jobs").fetchone()["n"]
        == 1
    )


def test_reprint_and_correction_update_visible_evidence(prepared):
    from psycopg.types.json import Jsonb

    conn, card, review = prepared
    insight_id = publish(conn, 1, card, review)
    original = conn.execute(
        "SELECT payload FROM news_input_versions WHERE id=1"
    ).fetchone()["payload"]
    copy_id, copy_url = "copy_0123456789ab", "https://example.org/reprint"
    for source in (original["source_id"], "copy"):
        conn.execute(
            "INSERT INTO ingest_sources(id,name,publisher,kind,url) VALUES(%s,%s,%s,'media',%s)",
            (source, source, source, "https://example.org/feed"),
        )
    cluster = conn.execute(
        "INSERT INTO event_clusters(title,first_published_at,last_published_at) VALUES('test',now(),now()) RETURNING id"
    ).fetchone()["id"]
    for ident, source, url, duplicate in (
        (original["id"], original["source_id"], original["url"], False),
        (copy_id, "copy", copy_url, True),
    ):
        conn.execute(
            """INSERT INTO news(id,source_id,url,title,body,published_at,simhash,cluster_id,is_duplicate,dedup_distance)
            VALUES(%s,%s,%s,'test','body',now(),0,%s,%s,%s)""",
            (ident, source, url, cluster, duplicate, 0 if duplicate else None),
        )

    def store(payload):
        return conn.execute(
            """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
            VALUES(%s,%s,%s,%s) RETURNING id""",
            (
                payload["id"],
                payload["schema_version"],
                fingerprint(payload),
                Jsonb(payload),
            ),
        ).fetchone()["id"]

    store({**original, "id": copy_id, "source_id": "copy", "url": copy_url})
    assert (
        conn.execute("SELECT count(*) AS n FROM current_news_inputs").fetchone()["n"]
        == 1
    )
    visible = conn.execute(
        "SELECT card_with_reprints(card) AS card FROM current_insights WHERE id=%s",
        (insight_id,),
    ).fetchone()
    assert {original["url"], copy_url} <= {
        s.get("url") for s in visible["card"]["sources"]
    }
    assert any("15%" in fact["text"] for fact in visible["card"]["event"]["facts"])
    # A card from a legacy demo snapshot has no version foreign key.
    conn.execute("UPDATE insights SET news_version_id=NULL WHERE id=%s", (insight_id,))
    corrected_body = original["body"].replace("15%", "14%", 1)
    version = store({**original, "body": corrected_body})
    assert (
        conn.execute(
            "SELECT 1 FROM current_insights WHERE id=%s", (insight_id,)
        ).fetchone()
        is None
    )
    job = conn.execute(
        "SELECT id,status,from_correction,pipeline_version FROM recommendation_jobs WHERE news_input_version_id=%s",
        (version,),
    ).fetchone()
    assert job["status"] == "queued" and job["from_correction"]
    assert job["pipeline_version"] == "fulltext-role-alfa/2"

    from ml.mvp_integration import trace_bridge

    item = item_fixture.__wrapped__()
    item.job_id = job["id"]
    item.news_input_version_id = version
    item.pipeline_version = job["pipeline_version"]
    item.news.body = corrected_body
    result, trace = run(item, FakeInference())
    candidate = result["candidate"]
    trace["inference_receipts"] = [{"cache_hit": True, "test_only": True}]
    (trace_bridge.WORKER_TRACES / (fingerprint(trace) + ".json")).write_text(
        json.dumps(trace), encoding="utf-8"
    )
    corrected_id = conn.execute(
        "INSERT INTO insight_candidates(job_id,company_id,payload) VALUES(%s,%s,%s) RETURNING id",
        (job["id"], item.company_id, Jsonb(candidate)),
    ).fetchone()["id"]
    corrected_card = present(candidate, item, ratings=review["ratings"])
    corrected_review = dict(
        review,
        candidate_id=corrected_id,
        candidate_hash=fingerprint(candidate),
        card_hash=fingerprint(corrected_card),
    )
    assert (
        publish(conn, corrected_id, corrected_card, corrected_review)
        == corrected_card["id"]
    )
    cards = conn.execute(
        "SELECT card_with_reprints(card) AS card FROM current_insights WHERE status='published'"
    ).fetchall()
    assert [row["card"]["id"] for row in cards] == [corrected_card["id"]]
    assert any("14%" in fact["text"] for fact in cards[0]["card"]["event"]["facts"])
    assert copy_url in {source.get("url") for source in cards[0]["card"]["sources"]}
