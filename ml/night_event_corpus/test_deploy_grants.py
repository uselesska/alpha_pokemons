"""deploy/grants.sql must let the restricted roles do their job on the main schema.

Replays, as radar_night_collector, the writes of the unchanged main Go parser
(services/go-api/internal/storage/parser.go), including a revised article that fires
the migration 0012 triggers. Everything runs in a rolled-back transaction.
"""

import json
from pathlib import Path

import pytest

from .conftest import disposable_dsn, ensure_corpus_schema

GRANTS = Path(__file__).with_name("deploy") / "grants.sql"
ROLES = ("radar_night_worker", "radar_night_collector")


@pytest.fixture
def conn():
    import psycopg

    dsn = disposable_dsn("NIGHT_TEST_DSN")
    with psycopg.connect(dsn, autocommit=False) as value:
        can_create = value.execute(
            "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname=current_user"
        ).fetchone()[0]
        if not can_create:
            pytest.skip("the test login needs CREATEROLE to set up the night roles")
        if (
            value.execute("SELECT to_regclass('public.enrichment_jobs')").fetchone()[0]
            is None
        ):
            pytest.skip("needs a database migrated with services/go-api/migrations")
        with value.transaction(force_rollback=True):
            ensure_corpus_schema(value)
            for role in ROLES:
                value.execute(
                    f"""DO $$ BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                        CREATE ROLE {role} NOLOGIN;
                    END IF; END $$"""
                )
                value.execute(f"GRANT {role} TO current_user")
            value.execute(GRANTS.read_text(encoding="utf-8"))
            yield value


def payload(article_id, body):
    return json.dumps(
        {
            "schema_version": "news-fulltext/1",
            "id": article_id,
            "title": "Title",
            "body": body,
        }
    )


def test_collector_can_store_revised_article_on_current_main_schema(conn):
    if (
        conn.execute("SELECT to_regclass('public.news_input_heads')").fetchone()[0]
        is None
    ):
        pytest.skip("database is not migrated to main 0012 or later")
    article = "night_test_0000000000ef"
    conn.execute("SET ROLE radar_night_collector")
    conn.execute(
        """INSERT INTO ingest_sources(id,name,publisher,kind,url)
        VALUES('night_test_src','n','p','media','https://example.org')
        ON CONFLICT (id) DO UPDATE SET name=excluded.name"""
    )
    cluster = conn.execute(
        """INSERT INTO event_clusters(title,first_published_at,last_published_at)
        VALUES('t',now(),now()) RETURNING id"""
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO news(id,source_id,url,title,body,published_at,simhash,cluster_id,
        is_duplicate) VALUES(%s,'night_test_src','https://example.org/night-test','t','b',
        now(),0,%s,false)""",
        (article, cluster),
    )
    for version, body in enumerate(("first text", "corrected text")):
        conn.execute(
            """INSERT INTO news_input_versions(news_id,source_news_id,schema_version,
            input_hash,payload) VALUES(%s,%s,'news-fulltext/1',%s,%s)
            ON CONFLICT(source_news_id,schema_version,input_hash) DO NOTHING""",
            (article, article, f"{version:064x}", payload(article, body)),
        )
    # Parser path for a correction back to an earlier text and for a revised reprint.
    conn.execute(
        """UPDATE news_input_heads h SET version_id=v.id FROM news_input_versions v
        WHERE v.source_news_id=%s AND v.input_hash=%s AND h.source_news_id=%s
        AND h.version_id<>v.id""",
        (article, f"{0:064x}", article),
    )
    conn.execute(
        """INSERT INTO recommendation_jobs
        (news_input_version_id,company_profile_version_id,company_id,role,
         pipeline_version,max_attempts,from_correction)
        SELECT DISTINCT ON (j.company_id,j.role)
            h.version_id,j.company_profile_version_id,j.company_id,j.role,
            'fulltext-role-alfa/2',j.max_attempts,true
        FROM recommendation_jobs j JOIN news_input_versions v ON v.id=j.news_input_version_id
        JOIN news n ON n.id=v.source_news_id AND n.cluster_id=%s
        JOIN news_input_heads h ON h.source_news_id=%s
        ORDER BY j.company_id,j.role,j.company_profile_version_id DESC,j.id DESC
        ON CONFLICT DO NOTHING""",
        (cluster, article),
    )
    conn.execute("UPDATE news SET title='t2' WHERE id=%s", (article,))
    conn.execute("RESET ROLE")
    heads = conn.execute(
        "SELECT count(*) FROM news_input_heads WHERE source_news_id=%s", (article,)
    ).fetchone()[0]
    assert heads == 1


def test_worker_reads_inputs_and_writes_only_extraction_tables(conn):
    conn.execute("SET ROLE radar_night_worker")
    conn.execute("SELECT id,input_hash,payload FROM public.news_input_versions LIMIT 1")
    conn.execute("SELECT id,cluster_id FROM public.news LIMIT 1")
    conn.execute(
        """INSERT INTO night_event_corpus.heartbeat(worker_id,pipeline,status,deadline)
        VALUES('test','test','idle',now()+interval '1 minute')
        ON CONFLICT DO NOTHING"""
    )
    import psycopg

    with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
        conn.execute("SELECT title FROM public.news LIMIT 1")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
        conn.execute("DELETE FROM night_event_corpus.events")
    conn.execute("RESET ROLE")
