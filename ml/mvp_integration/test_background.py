"""Shared-stage persistence/negative caching checks; no provider requests."""

import json
import os
from copy import deepcopy
from threading import Event
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture
from ml.mvp_integration import background, bounded_inference
from ml.semantic_feed_v1.semantic import fingerprint


@pytest.fixture
def common_db(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required")
    schema = "common_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
            monkeypatch.setenv("DATABASE_URL", isolated)
            with psycopg.connect(isolated, row_factory=dict_row) as conn:
                conn.execute(
                    "CREATE TABLE news_input_versions(id bigserial PRIMARY KEY,source_news_id text,payload jsonb)"
                )
                conn.execute(
                    "CREATE TABLE recommendation_jobs(id bigserial PRIMARY KEY,status text,news_input_version_id bigint,company_id text,pipeline_version text,priority smallint NOT NULL DEFAULT 0)"
                )
                conn.execute(
                    "CREATE TABLE ml_feed_contexts(company_id text,role text,last_requested timestamptz DEFAULT now())"
                )
                conn.execute(
                    "CREATE VIEW current_news_inputs AS SELECT DISTINCT ON (source_news_id) * FROM news_input_versions ORDER BY source_news_id,id DESC"
                )
                background.ensure(conn)
                conn.commit()
                yield conn
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def test_common_stages_durable_shared_and_negative_cached(common_db, monkeypatch):
    """Legacy text-shortlist route, still selectable for rollback."""
    monkeypatch.setenv("ML_DISCOVERY_VERSION", background.VERSION)
    conn = common_db
    item = item_fixture.__wrapped__()
    item.pipeline_version = "fulltext-role-alfa/2"
    item.news.body *= 5
    profile = item.company_profile
    monkeypatch.setattr(background, "profiles", lambda: {item.company_id: profile})
    monkeypatch.setattr(background, "failed_sources", lambda: set())
    monkeypatch.setattr(background, "verify_receipts", lambda r: None)
    from ml.fulltext_recommendations import extract

    monkeypatch.setattr(
        background,
        "replay_events",
        lambda saved, news, inference: (
            extract(news, FakeInference(), prepared=True),
            [],
        ),
    )
    # Explicit synthetic model stub, never persisted outside this temp schema.
    calls = []

    class Stub(FakeInference):
        def __init__(self, *args, **kwargs):
            super().__init__(decision="no_match")
            self.receipts = []

        def complete(self, body):
            calls.append(body["response_format"]["json_schema"]["name"])
            return super().complete(body)

        def close(self):
            pass

    monkeypatch.setattr(bounded_inference, "BoundedInference", Stub)
    conn.execute(
        "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s)",
        (item.news.id, Jsonb(item.news.model_dump())),
    )
    assert background.register_news(conn) == 1
    assert background.register_news(conn) == 0
    assert (
        conn.execute("SELECT count(*) AS n FROM ml_common_pairs").fetchone()["n"] == 1
    )
    conn.commit()
    background.prepare_one(conn, Event())
    assert (
        conn.execute("SELECT status FROM ml_common_news").fetchone()["status"]
        == "ready"
    )
    background.prepare_one(conn, Event())
    assert (
        conn.execute("SELECT status FROM ml_common_pairs").fetchone()["status"]
        == "rejected"
    )
    background.prepare_one(conn, Event())
    assert calls == ["fulltext_event", "semantic_decision"]
    # Survives commit; no repeated negative decision on later ticks.
    row = conn.execute("SELECT artifact,artifact_hash FROM ml_common_pairs").fetchone()
    assert (
        background.unpack(row)["data"][0]["validation"]["result"]["decision"]
        == "no_match"
    )
    row["artifact"]["data"] = []
    with pytest.raises(ValueError, match="integrity"):
        background.unpack(row)


def test_reused_receipts_do_not_double_count_paid_usage():
    inference = type("I", (), {"receipts": []})()
    receipt = {
        "request_fingerprint": fingerprint("q"),
        "response_hash": fingerprint("a"),
        "cache_hit": False,
    }
    background.attach(inference, [receipt, receipt])
    background.attach(inference, [receipt])
    assert len(inference.receipts) == 1
    assert inference.receipts[0]["cache_hit"] is True
    assert receipt["cache_hit"] is False


def test_prepared_stages_replay_across_roles_with_verified_receipts(
    common_db, monkeypatch, tmp_path
):
    from ml.fulltext_recommendations import assess_event, extract, features
    from ml.fulltext_recommendations import inference as cache_module
    from ml.fulltext_recommendations.test_pipeline import Context

    monkeypatch.setenv("ML_DISCOVERY_VERSION", background.VERSION)
    conn = common_db
    item = item_fixture.__wrapped__()
    item.pipeline_version = "fulltext-role-alfa/2"
    item.news.body *= 5
    monkeypatch.setattr(
        background, "profiles", lambda: {item.company_id: item.company_profile}
    )
    monkeypatch.setattr(background, "failed_sources", lambda: set())
    monkeypatch.setattr(cache_module, "STORAGE", tmp_path)
    (tmp_path / "cache").mkdir()
    stub = FakeInference()

    class Recording(cache_module.Inference):
        def complete(self, body):
            raw = stub.complete(body)
            key = fingerprint(body)
            (tmp_path / "cache" / (key + ".json")).write_text(
                json.dumps(
                    {
                        "request": body,
                        "response": raw,
                        "response_hash": fingerprint(raw),
                    }
                )
            )
            self.receipts.append(
                {
                    "request_fingerprint": key,
                    "response_hash": fingerprint(raw),
                    "cache_hit": True,
                    "ledger_case_id": key,
                }
            )
            return raw

    recording = Recording(Context(), storage=tmp_path)
    events = extract(item.news, recording, prepared=True)
    extraction_artifact = background.pack(events, deepcopy(recording.receipts))
    recording.receipts = []
    validation, trace, errors = assess_event(
        item, events[0], features(item.company_profile), recording
    )
    semantic_artifact = background.pack(
        [{"validation": validation, "trace": trace, "errors": errors}],
        recording.receipts,
    )
    conn.execute(
        "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s)",
        (item.news.id, Jsonb(item.news.model_dump())),
    )
    background.register_news(conn)
    for table, artifact in (
        ("ml_common_news", extraction_artifact),
        ("ml_common_pairs", semantic_artifact),
    ):
        conn.execute(
            f"UPDATE {table} SET status='ready',artifact=%s,artifact_hash=%s",
            (Jsonb(artifact), fingerprint(artifact)),
        )
    conn.commit()

    class Consumer(background.PreparedMixin, cache_module.Inference):
        pass

    consumer = Consumer(Context(), storage=tmp_path)
    assert consumer.prepared_events(item.news) == events
    ceo = deepcopy(item)
    ceo.role = "ceo"
    prepared = consumer.prepared_assessment(
        ceo, events[0], features(item.company_profile)
    )
    assert prepared[0] == validation
    assert prepared[1]["cache_key"] == trace["cache_key"]
    from ml.semantic_feed_v1.personalized import analyst_context

    # Dict equality alone misses JSONB key reordering inside JSON prompt strings.
    expected_context = analyst_context(trace, validation["result"], "ceo")
    reused_context = analyst_context(prepared[1], prepared[0]["result"], "ceo")
    assert json.dumps(expected_context.model_dump(), ensure_ascii=False) == json.dumps(
        reused_context.model_dump(), ensure_ascii=False
    )
    restored_events, _ = background.replay_events(
        background.unpack(
            conn.execute("SELECT artifact,artifact_hash FROM ml_common_news").fetchone()
        ),
        item.news,
        consumer,
    )
    assert json.dumps(restored_events, ensure_ascii=False) == json.dumps(
        events, ensure_ascii=False
    )
    assert len(consumer.receipts) == 2 and all(
        r["cache_hit"] for r in consumer.receipts
    )
    assert len(stub.requests) == 2  # extraction + shared semantic, no third call


def test_malformed_input_is_quarantined_once(common_db, monkeypatch):
    news = item_fixture.__wrapped__().news.model_dump()
    monkeypatch.setattr(background, "profiles", lambda: {})
    monkeypatch.setattr(background, "failed_sources", lambda: set())
    for source, date in (
        ("one", news["published_at"]),
        ("bad", "invalid"),
        ("three", news["published_at"]),
    ):
        payload = {
            **news,
            "source_id": source,
            "id": source + "_0123456789ab",
            "published_at": date,
        }
        common_db.execute(
            "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s)",
            (payload["id"], Jsonb(payload)),
        )
    assert background.register_news(common_db) == 3
    rows = common_db.execute(
        "SELECT status,error FROM ml_common_news ORDER BY news_id"
    ).fetchall()
    assert rows[1]["status"] == "ineligible" and rows[1]["error"]
    assert rows[0]["error"] is None and rows[2]["error"] is None
    assert background.register_news(common_db) == 0
