"""Temporary PostgreSQL schemas only; never reset the application tables."""

import os
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.fixture
def worker_db():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL not configured")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "worker_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
        try:
            with psycopg.connect(isolated, autocommit=True) as conn:
                migrations = Path(__file__).resolve().parents[4] / "services/go-api/migrations"
                for name in (
                    "0004_analyses",
                    "0005_news",
                    "0006_agent",
                    "0009_recommendations",
                    "0011_fulltext_candidates",
                    "0017_recommendation_job_priority",
                ):
                    conn.execute((migrations / f"{name}.up.sql").read_text(encoding="utf-8"))
            yield isolated
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
