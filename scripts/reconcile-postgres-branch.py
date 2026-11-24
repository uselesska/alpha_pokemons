"""Reconcile only the known pre-merge postgres branch numbering, without deleting data.

Use the Python environment of services/py-ai (psycopg is a project dependency).
Default is check-only. --apply creates the missing feedback table and advances the
version marker only after verifying the exact legacy branch shape.
"""

import argparse
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import quote

import psycopg

ROOT = Path(__file__).resolve().parent.parent


def reconcile(conn, migrations: Path, *, apply=False):
    with conn.transaction():
        # Serialize the marker change with migration readers/writers. Stop application
        # migration jobs before using this one-time transition.
        conn.execute("LOCK TABLE schema_migrations IN ACCESS EXCLUSIVE MODE")
        rows = conn.execute("SELECT version,dirty FROM schema_migrations").fetchall()
        if len(rows) != 1 or rows[0][1]:
            raise ValueError("migration marker is missing, ambiguous or dirty")
        version = rows[0][0]
        has_feedback = conn.execute(
            "SELECT to_regclass('insight_feedback') IS NOT NULL"
        ).fetchone()[0]
        tables = conn.execute("""
            SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema()
            AND table_name IN ('news_input_versions','company_profile_versions','recommendation_jobs','insight_candidates')
        """).fetchone()[0]
        metadata = conn.execute("""
            SELECT count(*) FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='news'
            AND column_name IN ('resolved_url','text_origin','fetch_error','content_hash')
        """).fetchone()[0]
        candidate_v2 = conn.execute("""
            SELECT EXISTS(SELECT 1 FROM pg_constraint WHERE conrelid=to_regclass('insight_candidates')
                AND contype='c' AND pg_get_constraintdef(oid) LIKE '%insight-candidate/2%')
        """).fetchone()[0]
        if has_feedback:
            expected = {
                8: (0, 0, False),
                9: (4, 0, False),
                10: (4, 4, False),
                11: (4, 4, True),
                12: (4, 4, True),
                13: (4, 4, True),
            }
            if expected.get(version) != (tables, metadata, candidate_v2):
                raise ValueError("schema does not match the merged migration history")
            news_and_chat_objects = conn.execute("""
                SELECT count(*) FROM information_schema.tables WHERE table_schema=current_schema()
                AND ((table_type='BASE TABLE' AND table_name IN ('chat_turns','news_input_heads'))
                  OR (table_type='VIEW' AND table_name IN ('current_news_inputs','current_insights')))
            """).fetchone()[0]
            if news_and_chat_objects != (4 if version >= 12 else 0):
                raise ValueError(
                    "schema does not match the news and chat migration marker"
                )
            has_bank_sources = conn.execute("""
                SELECT EXISTS (SELECT 1 FROM information_schema.columns
                    WHERE table_schema=current_schema() AND table_name='research_documents' AND column_name='url'),
                    to_regprocedure(format('%I.card_with_bank_sources(jsonb)', current_schema())) IS NOT NULL
            """).fetchone()
            if has_bank_sources != (version >= 13, version >= 13):
                raise ValueError("schema does not match the bank sources migration marker")
            return {"state": "already_aligned", "version": version, "changed": False}
        expected_legacy = {8: (4, 0, False), 9: (4, 4, False), 10: (4, 4, True)}
        if expected_legacy.get(version) != (tables, metadata, candidate_v2):
            raise ValueError(
                "not a recognized legacy postgres branch database; no changes made"
            )
        # Feedback requires the local users table; never accidentally reference another schema.
        users = conn.execute("""
            SELECT EXISTS(SELECT 1 FROM information_schema.tables
                WHERE table_schema=current_schema() AND table_name='users')
        """).fetchone()[0]
        if not users:
            raise ValueError("local users table missing; no changes made")
        result = {
            "state": "legacy_branch",
            "version": version,
            "target_version": version + 1,
            "changed": False,
        }
        if apply:
            conn.execute(
                (migrations / "0008_feedback.up.sql").read_text(encoding="utf-8")
            )
            conn.execute(
                "UPDATE schema_migrations SET version=%s WHERE version=%s AND dirty=false",
                (version + 1, version),
            )
            result["changed"] = True
        return result


def local_dsn():
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    postgres = json.loads(result.stdout)["services"]["postgres"]
    env = postgres["environment"]
    port = next(p["published"] for p in postgres["ports"] if int(p["target"]) == 5432)
    return (
        "postgres://"
        + quote(env["POSTGRES_USER"], safe="")
        + ":"
        + quote(env["POSTGRES_PASSWORD"], safe="")
        + "@127.0.0.1:"
        + str(port)
        + "/"
        + quote(env["POSTGRES_DB"], safe="")
        + "?sslmode=disable"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--local-compose",
        action="store_true",
        help="read localhost DB settings from Compose",
    )
    args = parser.parse_args()
    try:
        dsn = local_dsn() if args.local_compose else os.environ["DATABASE_URL"]
        with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as conn:
            result = reconcile(
                conn, ROOT / "services/go-api/migrations", apply=args.apply
            )
        print(json.dumps(result))
    except (
        ValueError,
        psycopg.Error,
        KeyError,
        subprocess.SubprocessError,
        StopIteration,
    ):
        # Connection/driver exceptions can contain credentials; never print them.
        print(
            "Cannot reconcile: verify a clean legacy version 8/9/10 and the expected schema; no reset performed."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
