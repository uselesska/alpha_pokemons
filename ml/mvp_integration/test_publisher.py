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
                    conn.execute(path.read_text())
                item = item_fixture.__wrapped__()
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
                conn.execute(
                    "INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload) VALUES(%s,%s,%s,%s)",
                    (
                        item.news.id,
                        item.news.schema_version,
                        fingerprint(item.news.model_dump()),
                        Jsonb(item.news.model_dump()),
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
