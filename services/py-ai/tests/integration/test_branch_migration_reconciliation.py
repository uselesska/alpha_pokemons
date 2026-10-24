import importlib.util
from pathlib import Path

import pytest
from fakes.recommendations import input_payload
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[4]
SPEC = importlib.util.spec_from_file_location("branch_reconcile", ROOT / "scripts/reconcile-postgres-branch.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_legacy_transition_keeps_existing_inputs_and_is_idempotent(worker_db):
    import psycopg

    with psycopg.connect(worker_db, autocommit=True) as conn:
        migrations = ROOT / "services/go-api/migrations"
        conn.execute((migrations / "0003_auth.up.sql").read_text())
        conn.execute((migrations / "0010_parser_metadata.up.sql").read_text())
        conn.execute("CREATE TABLE schema_migrations(version bigint PRIMARY KEY,dirty boolean NOT NULL)")
        conn.execute("INSERT INTO schema_migrations VALUES(10,false)")
        news = input_payload()["news"]
        conn.execute(
            "INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload) VALUES(%s,%s,%s,%s)",
            (news["id"], "news-fulltext/1", "a" * 64, Jsonb(news)),
        )
        before = conn.execute("SELECT count(*) FROM news_input_versions").fetchone()[0]
        checked = MODULE.reconcile(conn, migrations)
        assert checked["state"] == "legacy_branch" and not checked["changed"]
        assert conn.execute("SELECT to_regclass('insight_feedback')").fetchone()[0] is None
        applied = MODULE.reconcile(conn, migrations, apply=True)
        assert applied["changed"] and applied["target_version"] == 11
        assert conn.execute("SELECT count(*) FROM news_input_versions").fetchone()[0] == before
        assert MODULE.reconcile(conn, migrations, apply=True)["state"] == "already_aligned"


def test_unknown_or_dirty_marker_is_refused(worker_db):
    import psycopg

    with psycopg.connect(worker_db, autocommit=True) as conn:
        conn.execute("CREATE TABLE schema_migrations(version bigint PRIMARY KEY,dirty boolean NOT NULL)")
        conn.execute("INSERT INTO schema_migrations VALUES(99,false)")
        with pytest.raises(ValueError):
            MODULE.reconcile(conn, ROOT / "services/go-api/migrations", apply=True)
        assert conn.execute("SELECT version FROM schema_migrations").fetchone()[0] == 99
        conn.execute("UPDATE schema_migrations SET version=10,dirty=true")
        with pytest.raises(ValueError):
            MODULE.reconcile(conn, ROOT / "services/go-api/migrations", apply=True)
