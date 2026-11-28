"""MVP v2: corpus events feed the v1 background; v1 remains the default and fallback."""

import json
import os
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
from ml.mvp_integration import background, bounded_inference, corpus_events


def news_item():
    item = item_fixture.__wrapped__()
    item.pipeline_version = "fulltext-role-alfa/2"
    item.news.body *= 5
    return item


def corpus_payload(news, *, quote=None, category="monetary_policy"):
    quote = quote or news.body.split(".")[0] + "."
    start = news.body.index(quote)
    return {
        "category": category,
        "subject": quote.split()[0],
        "modality": "occurred",
        "event_date_text": None,
        "facts": [
            {"field": "body", "start": start, "end": start + len(quote), "quote": quote}
        ],
        "uncertainty": ["Размер эффекта не указан."],
    }


def test_build_verifies_quotes_maps_types_and_survives_jsonb_reordering():
    news = news_item().news
    payload = corpus_payload(news)
    event = corpus_events.build(payload, news, "corpus-key")
    assert event["event_type"] == "key_rate"
    assert event["facts"][0]["quote"] == payload["facts"][0]["quote"]
    assert event["event_id"].startswith(news.id + ":")
    # JSONB returns keys in another order; canonical() restores and re-verifies.
    shuffled = json.loads(json.dumps(event, sort_keys=True))
    assert corpus_events.canonical([shuffled], news) == [event]
    tampered = dict(shuffled, facts=[dict(shuffled["facts"][0], start=1)])
    with pytest.raises(ValueError, match="integrity"):
        corpus_events.canonical([tampered], news)
    wrong = dict(payload, facts=[dict(payload["facts"][0], quote="нет такого текста")])
    assert corpus_events.build(wrong, news, "k") is None
    prices = corpus_payload(news, category="prices")
    assert corpus_events.event_type(prices) in {"inflation", "commodity_prices"}


@pytest.fixture
def db(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required")
    schema = "corpus_v2_" + uuid4().hex[:12]
    corpus = schema + "_nec"
    with psycopg.connect(dsn, autocommit=True) as admin:
        for name in (schema, corpus):
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        try:
            isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
            monkeypatch.setenv("DATABASE_URL", isolated)
            monkeypatch.setenv("ML_CORPUS_SCHEMA", corpus)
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
                # Shapes of night_event_corpus migration 001 used by the reader.
                for statement in (
                    "CREATE TABLE {s}.jobs(id bigserial PRIMARY KEY, news_version_id bigint, status text, finished_at timestamptz)",
                    "CREATE TABLE {s}.events(id text PRIMARY KEY)",
                    "CREATE TABLE {s}.event_versions(event_id text, version int, payload jsonb, PRIMARY KEY(event_id,version))",
                    "CREATE TABLE {s}.source_refs(event_id text, event_version int, news_version_id bigint, job_id bigint)",
                ):
                    conn.execute(sql.SQL(statement).format(s=sql.Identifier(corpus)))
                background.ensure(conn)
                conn.commit()
                yield conn, corpus
        finally:
            for name in (schema, corpus):
                admin.execute(
                    sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name))
                )


def setup_pipeline(conn, monkeypatch):
    # Corpus sourcing is independent of the Discovery route; pin the legacy
    # route so these checks keep counting only extraction and Semantic calls.
    monkeypatch.setenv("ML_DISCOVERY_VERSION", background.VERSION)
    item = news_item()
    monkeypatch.setattr(
        background, "profiles", lambda: {item.company_id: item.company_profile}
    )
    monkeypatch.setattr(background, "failed_sources", lambda: set())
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
    version = conn.execute(
        "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
        (item.news.id, Jsonb(item.news.model_dump())),
    ).fetchone()["id"]
    background.register_news(conn)
    conn.commit()
    return item, version, calls


def add_corpus(conn, corpus, version, payload, status="completed"):
    q = lambda text: sql.SQL(text).format(s=sql.Identifier(corpus))
    job = conn.execute(
        q(
            "INSERT INTO {s}.jobs(news_version_id,status,finished_at) VALUES(%s,%s,now()) RETURNING id"
        ),
        (version, status),
    ).fetchone()["id"]
    if payload is not None:
        key = uuid4().hex
        conn.execute(q("INSERT INTO {s}.events(id) VALUES(%s)"), (key,))
        conn.execute(
            q(
                "INSERT INTO {s}.event_versions(event_id,version,payload) VALUES(%s,1,%s)"
            ),
            (key, Jsonb(payload)),
        )
        conn.execute(
            q(
                "INSERT INTO {s}.source_refs(event_id,event_version,news_version_id,job_id) VALUES(%s,1,%s,%s)"
            ),
            (key, version, job),
        )
    conn.commit()


def run_stages(conn, monkeypatch, stages=2):
    # prepare_one alternates stages by clock parity; pin it to deterministic order.
    # The v1 pair stage replays the extraction cache, which this test does not
    # build, so v1 paths stop after the news stage.
    monkeypatch.setattr(background.time, "monotonic", lambda: 0)
    for _ in range(stages):
        background.prepare_one(conn, Event())


def statuses(conn):
    news = conn.execute("SELECT status,artifact FROM ml_common_news").fetchone()
    pair = conn.execute("SELECT status FROM ml_common_pairs").fetchone()
    return news, pair["status"] if pair else None


def test_default_mode_is_v1_and_ignores_corpus(db, monkeypatch):
    conn, corpus = db
    monkeypatch.delenv("ML_EVENT_SOURCE", raising=False)
    item, version, calls = setup_pipeline(conn, monkeypatch)
    add_corpus(conn, corpus, version, corpus_payload(item.news))
    run_stages(conn, monkeypatch, stages=1)
    news, _ = statuses(conn)
    assert calls == ["fulltext_event"]  # v1 paid extraction, as before
    assert "source" not in news["artifact"]


def test_corpus_first_uses_corpus_events_without_extraction(db, monkeypatch):
    conn, corpus = db
    monkeypatch.setenv("ML_EVENT_SOURCE", "corpus_first")
    item, version, calls = setup_pipeline(conn, monkeypatch)
    add_corpus(conn, corpus, version, corpus_payload(item.news))
    run_stages(conn, monkeypatch)
    news, pair = statuses(conn)
    assert news["status"] == "ready"
    assert news["artifact"]["source"] == corpus_events.SOURCE
    assert news["artifact"]["receipts"] == []
    assert "fulltext_event" not in calls  # no new paid extraction
    assert calls == ["semantic_decision"]  # existing Semantic on the corpus event
    assert pair == "rejected"
    saved = background.unpack(
        conn.execute("SELECT artifact,artifact_hash FROM ml_common_news").fetchone()
    )
    events, receipts = background.replay_events(saved, item.news, None)
    assert receipts == [] and events[0]["event_source"] == corpus_events.SOURCE


@pytest.mark.parametrize(
    "status,payload", [("failed", None), ("completed", None), ("insufficient", None)]
)
def test_corpus_without_usable_events_falls_back_to_v1(
    db, monkeypatch, status, payload
):
    conn, corpus = db
    monkeypatch.setenv("ML_EVENT_SOURCE", "corpus_first")
    _item, version, calls = setup_pipeline(conn, monkeypatch)
    add_corpus(conn, corpus, version, payload, status=status)
    run_stages(conn, monkeypatch, stages=1)
    assert calls == ["fulltext_event"]
    assert "source" not in statuses(conn)[0]["artifact"]


def test_pending_corpus_job_waits_only_within_limit(db, monkeypatch):
    conn, corpus = db
    monkeypatch.setenv("ML_EVENT_SOURCE", "corpus_first")
    monkeypatch.setenv("ML_CORPUS_WAIT_MINUTES", str(10 * 365 * 24 * 60))
    _item, version, calls = setup_pipeline(conn, monkeypatch)
    add_corpus(conn, corpus, version, None, status="pending")
    monkeypatch.setattr(background.time, "monotonic", lambda: 0)
    background.prepare_one(conn, Event())
    row = conn.execute("SELECT status,error FROM ml_common_news").fetchone()
    assert (row["status"], row["error"]) == (
        "waiting_budget",
        "waiting_for_event_corpus",
    )
    assert calls == []
    monkeypatch.setenv("ML_CORPUS_WAIT_MINUTES", "0")
    conn.execute("UPDATE ml_common_news SET next_attempt=now()")
    conn.commit()
    background.prepare_one(conn, Event())
    assert calls == ["fulltext_event"]


def test_shadow_report_counts_sources_without_writing(db, monkeypatch):
    from ml.mvp_integration.corpus_shadow import report

    conn, corpus = db
    monkeypatch.setenv("ML_EVENT_SOURCE", "corpus_first")
    item, version, _ = setup_pipeline(conn, monkeypatch)
    add_corpus(conn, corpus, version, corpus_payload(item.news))
    run_stages(conn, monkeypatch)
    result = report(conn, 10)
    assert result["news_by_source_and_status"] == {f"{corpus_events.SOURCE}:ready": 1}
    assert result["pairs_by_source_and_status"] == {
        f"{corpus_events.SOURCE}:rejected": 1
    }
    assert result["accepted_pair_rate_by_source"][corpus_events.SOURCE] == 0


@pytest.fixture
def two_dbs(monkeypatch):
    """Product schema and a separate corpus 'database' (own news_input_versions)."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required")
    product, corpus = ("prod_" + uuid4().hex[:10], "dev_" + uuid4().hex[:10])
    with psycopg.connect(dsn, autocommit=True) as admin:
        for name in (product, corpus):
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(name)))
        try:
            for name in (product, corpus):
                with psycopg.connect(
                    make_conninfo(dsn, options=f"-c search_path={name}")
                ) as c:
                    c.execute(
                        """CREATE TABLE news_input_versions(id bigserial PRIMARY KEY,
                        source_news_id text, schema_version text, input_hash text,
                        payload jsonb, created_at timestamptz DEFAULT now())"""
                    )
            with psycopg.connect(
                make_conninfo(dsn, options=f"-c search_path={corpus}")
            ) as c:
                for statement in (
                    "CREATE TABLE {s}.jobs(id bigserial PRIMARY KEY, news_version_id bigint, status text, finished_at timestamptz)",
                    "CREATE TABLE {s}.event_versions(event_id text, version int, payload jsonb)",
                    "CREATE TABLE {s}.source_refs(event_id text, event_version int, news_version_id bigint, job_id bigint)",
                ):
                    c.execute(sql.SQL(statement).format(s=sql.Identifier(corpus)))
            monkeypatch.setenv("ML_CORPUS_SCHEMA", corpus)
            monkeypatch.setenv(
                "ML_CORPUS_DATABASE_URL",
                make_conninfo(dsn, options=f"-c search_path={corpus}"),
            )
            monkeypatch.setattr(corpus_events, "_corpus_conn", None)
            with psycopg.connect(
                make_conninfo(dsn, options=f"-c search_path={product}"),
                row_factory=dict_row,
            ) as conn:
                yield (
                    conn,
                    make_conninfo(dsn, options=f"-c search_path={corpus}"),
                    corpus,
                )
        finally:
            if corpus_events._corpus_conn is not None:
                corpus_events._corpus_conn.close()
            for name in (product, corpus):
                admin.execute(
                    sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name))
                )


def corpus_side(dsn, schema, news, payload, *, source_news_id=None):
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        version = c.execute(
            """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
            VALUES(%s,'news-fulltext/1','h1',%s) RETURNING id""",
            (source_news_id or news.id, Jsonb(news.model_dump())),
        ).fetchone()["id"]
        q = lambda text: sql.SQL(text).format(s=sql.Identifier(schema))
        job = c.execute(
            q(
                "INSERT INTO {s}.jobs(news_version_id,status,finished_at) VALUES(%s,'completed',now()) RETURNING id"
            ),
            (version,),
        ).fetchone()["id"]
        c.execute(
            q("INSERT INTO {s}.event_versions VALUES('k1',1,%s)"), (Jsonb(payload),)
        )
        c.execute(q("INSERT INTO {s}.source_refs VALUES('k1',1,%s,%s)"), (version, job))


def test_product_reads_events_from_separate_corpus_database(two_dbs):
    conn, dsn, schema = two_dbs
    news = news_item().news
    corpus_side(dsn, schema, news, corpus_payload(news))
    own = conn.execute(
        """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
        VALUES(%s,'news-fulltext/1','h1',%s) RETURNING id""",
        (news.id, Jsonb(news.model_dump())),
    ).fetchone()["id"]
    outcome, events = corpus_events.lookup(conn, own, news)
    assert outcome == "events" and events[0]["event_source"] == corpus_events.SOURCE
    conn.execute(
        "UPDATE news_input_versions SET input_hash='other' WHERE id=%s", (own,)
    )
    assert corpus_events.lookup(conn, own, news) == (
        "fallback",
        "corpus_has_no_such_version",
    )


def test_import_brings_only_new_articles_with_ready_events(two_dbs):
    conn, dsn, schema = two_dbs
    news = news_item().news
    corpus_side(dsn, schema, news, corpus_payload(news))
    assert corpus_events.import_news(conn) == 1
    row = conn.execute(
        "SELECT source_news_id,input_hash FROM news_input_versions"
    ).fetchone()
    assert (row["source_news_id"], row["input_hash"]) == (news.id, "h1")
    assert (
        corpus_events.import_news(conn) == 0
    )  # already present: never a second version
