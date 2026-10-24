import os
from pathlib import Path
from uuid import uuid4

import pytest

from ml.company_event_matching_v1.matching import load_profiles
from ml.news_events_v1.pipeline import read_snapshot
from ml.runtime_v1.store import CANDIDATES_SQL, Store
from ml.runtime_v1.worker import process_one


def test_postgres_saved_event_roundtrip(tmp_path):
    """Explicit opt-in: isolated schema on a test PostgreSQL with pgvector installed."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL unavailable; SQLite smoke is separate")
    import json

    from psycopg import sql

    store = Store(url)
    schema = "p02_test_" + uuid4().hex
    name = sql.Identifier(schema)
    store.db.execute(sql.SQL("CREATE SCHEMA {}").format(name))
    try:
        store.db.execute(sql.SQL("SET search_path TO {}, public").format(name))
        assert store.execute(
            "SELECT 1 FROM pg_extension WHERE extname='vector'"
        ).fetchone(), "test DB needs pgvector"
        for migration in sorted(Path("services/go-api/migrations").glob("*.up.sql")):
            if migration.name.startswith("0001_"):
                continue
            store.db.execute(migration.read_text(encoding="utf-8"))
        store.execute(CANDIDATES_SQL)
        # Check reversible candidate schema without touching shared public tables.
        store.execute("DROP TABLE insight_candidates")
        store.execute(CANDIDATES_SQL)
        event = json.loads(
            Path("ml/integration_v1/fixtures/events.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()[1]
        )
        news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
        item = next(n for n in news if n.id == event["news_id"])
        store.execute(
            """INSERT INTO ingest_sources(id,name,publisher,kind,url)
            VALUES (?,?,?,?,?)""",
            (
                item.source_id,
                "P02 test",
                "P02 test",
                "regulator",
                "https://example.test",
            ),
        )
        cluster = store.execute(
            """INSERT INTO event_clusters(title,first_published_at,last_published_at)
            VALUES (?,?,?) RETURNING id""",
            (item.title, item.published_at, item.published_at),
        ).fetchone()["id"]
        store.execute(
            """INSERT INTO news(id,source_id,url,title,body,published_at,date_guessed,cluster_id,lang,categories,simhash,is_duplicate)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                item.id,
                item.source_id,
                item.url,
                item.title,
                item.lead,
                item.published_at,
                item.date_guessed,
                cluster,
                item.lang,
                item.categories,
                0,
                False,
            ),
        )
        store.execute("INSERT INTO enrichment_jobs(news_id) VALUES (?)", (item.id,))
        saved = tmp_path / "event.jsonl"
        saved.write_text(json.dumps(event), encoding="utf-8")
        profiles = [
            p
            for p in load_profiles(
                Path("ml/company_profiles_v1/results/company_profiles.jsonl")
            )
            if p["company_id"] == "U_102920"
        ]
        assert process_one(store, saved, profiles)["candidates"] == 1
        before = store.execute("SELECT * FROM insight_candidates").fetchone()
        assert before["payload"]["sources"][0]["url"] == item.url
        assert before["cluster_id"] == cluster
        store.execute(
            "UPDATE enrichment_jobs SET status='queued',finished_at=NULL WHERE news_id=?",
            (item.id,),
        )
        assert process_one(store, saved, profiles)["status"] == "done"
        assert (
            store.execute("SELECT count(*) AS n FROM insight_candidates").fetchone()[
                "n"
            ]
            == 1
        )
        assert (
            store.execute(
                "SELECT count(*) AS n FROM insights WHERE status='published'"
            ).fetchone()["n"]
            == 0
        )
    finally:
        store.db.execute("SET search_path TO public")
        store.db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(name))
        store.close()
