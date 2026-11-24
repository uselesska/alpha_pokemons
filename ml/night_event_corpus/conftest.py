"""PostgreSQL test setup shared by the worker and event-matching tests.

The worker tests drop the corpus schema and truncate input tables. They therefore run
only against a database that someone explicitly marked as disposable. The name
`radar_ml_dev` alone is not enough: the real development corpus uses the same name.
"""

import os
from pathlib import Path

import pytest

DISPOSABLE_MARKER = "public.night_test_disposable"

# Minimal shapes of the main tables the corpus reads. They are created only when the
# table is missing, so the same tests run on an empty database and on one migrated
# with services/go-api/migrations.
INPUT_STUBS = """
CREATE TABLE IF NOT EXISTS public.ingest_sources (
    id text PRIMARY KEY, name text NOT NULL, publisher text NOT NULL,
    kind text NOT NULL, url text NOT NULL);
CREATE TABLE IF NOT EXISTS public.news (
    id text PRIMARY KEY, source_id text, cluster_id bigint);
CREATE TABLE IF NOT EXISTS public.news_input_versions (
    id bigserial PRIMARY KEY, news_id text, source_news_id text NOT NULL,
    schema_version text NOT NULL, input_hash text NOT NULL, payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_news_id, schema_version, input_hash));
"""

CORPUS_MIGRATION = Path(__file__).with_name("migrations") / "001.up.sql"


def disposable_dsn(variable):
    dsn = os.environ.get(variable)
    if not dsn:
        pytest.skip(f"set {variable} to a disposable PostgreSQL database")
    import psycopg

    with psycopg.connect(dsn) as conn:
        marked = conn.execute(
            "SELECT to_regclass(%s) IS NOT NULL", (DISPOSABLE_MARKER,)
        ).fetchone()[0]
    if not marked:
        pytest.fail(
            f"{variable} has no {DISPOSABLE_MARKER}. These tests drop and truncate "
            "data. Run them only in a throwaway database after "
            f"CREATE TABLE {DISPOSABLE_MARKER}();",
            pytrace=False,
        )
    return dsn


def prepare_inputs(conn):
    conn.execute(INPUT_STUBS)


def reset_corpus(conn):
    """Start from an empty corpus and input table in the marked database."""
    prepare_inputs(conn)
    conn.execute("DROP SCHEMA IF EXISTS night_event_corpus CASCADE")
    # CASCADE also clears main tables that reference the inputs (heads, jobs, cards).
    conn.execute("TRUNCATE public.news_input_versions RESTART IDENTITY CASCADE")


def ensure_corpus_schema(conn):
    prepare_inputs(conn)
    conn.execute(CORPUS_MIGRATION.read_text(encoding="utf-8"))
