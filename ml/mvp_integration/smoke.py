"""Run a real PostgreSQL job through the production worker, without live inference.

DATABASE_URL must point to a disposable local database. Tables are isolated in
the mvp_smoke schema; source snapshots and paid ledgers are never edited.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ml.fulltext_recommendations.demo import DemoService
from ml.fulltext_recommendations.inference import STATE
from ml.semantic_feed_v1.semantic import fingerprint

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = STATE / "mvp-integration"
SCHEMA = os.environ.get("MVP_TEST_SCHEMA", "mvp_smoke")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", default="U_19717")
    parser.add_argument("--role", default="cfo")
    parser.add_argument("--news", default="cbr_press_42b35a14adfe")
    parser.add_argument("--version", type=int, default=3)
    parser.add_argument("--pipeline", default="fulltext-role-alfa/2")
    parser.add_argument(
        "--expect",
        choices=("candidate", "not_relevant", "insufficient_data"),
        default="candidate",
    )
    args = parser.parse_args()
    dsn = os.environ["DATABASE_URL"]
    if not re.fullmatch(r"mvp_smoke[a-z0-9_]{0,40}", SCHEMA):
        raise ValueError("invalid_test_schema")
    # This command must never bootstrap or mutate a remote application database.
    info = psycopg.conninfo.conninfo_to_dict(dsn)
    if info.get("host") not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("local_disposable_database_required")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    isolated = make_conninfo(dsn, options=f"-c search_path={SCHEMA},public")
    with psycopg.connect(isolated, autocommit=True) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS mvp_smoke_migrations(name text PRIMARY KEY)"
        )
        for path in sorted((ROOT / "services/go-api/migrations").glob("*.up.sql")):
            if conn.execute(
                "SELECT 1 FROM mvp_smoke_migrations WHERE name=%s", (path.name,)
            ).fetchone():
                continue
            conn.execute(path.read_text())
            conn.execute("INSERT INTO mvp_smoke_migrations VALUES(%s)", (path.name,))

    item = DemoService()._item(
        args.company, args.role, args.news, args.version, args.pipeline
    )
    ledger = ROOT / "ml/.scratch/ml-quality-research/ledger.sqlite3"
    ledger_before = hashlib.sha256(ledger.read_bytes()).hexdigest()
    with psycopg.connect(isolated, row_factory=dict_row) as conn:
        published_before = conn.execute(
            "SELECT count(*) AS n FROM insights WHERE status='published'"
        ).fetchone()["n"]
        news = item.news.model_dump()
        news_id = conn.execute(
            """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (news["id"], news["schema_version"], fingerprint(news), Jsonb(news)),
        ).fetchone()
        if news_id is None:
            news_id = conn.execute(
                "SELECT id FROM news_input_versions WHERE input_hash=%s",
                (fingerprint(news),),
            ).fetchone()
        profile = item.company_profile
        profile_id = conn.execute(
            """INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (
                item.company_id,
                item.profile_schema_version,
                fingerprint(profile),
                Jsonb(profile),
            ),
        ).fetchone()
        if profile_id is None:
            profile_id = conn.execute(
                "SELECT id FROM company_profile_versions WHERE input_hash=%s",
                (fingerprint(profile),),
            ).fetchone()
        identity = (
            news_id["id"],
            profile_id["id"],
            item.company_id,
            item.role,
            item.pipeline_version,
        )
        job = conn.execute(
            """INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            identity,
        ).fetchone()
        if job is None:
            job = conn.execute(
                """SELECT id FROM recommendation_jobs WHERE news_input_version_id=%s
                AND company_profile_version_id=%s AND company_id=%s AND role=%s AND pipeline_version=%s""",
                identity,
            ).fetchone()
    env = dict(
        os.environ,
        DATABASE_URL=isolated,
        ML_PROCESSOR="ml.mvp_integration.processor:process",
        ML_PIPELINE_VERSION=item.pipeline_version,
        ML_FULLTEXT_LIVE="0",
        WORKER_JOB_TIMEOUT_SECONDS="300",
        PYTHONPATH=os.pathsep.join((str(ROOT), str(ROOT / "services/py-ai/src"))),
    )
    env.pop("NEWS_EVENTS_API_KEY", None)
    for command in ("--check", "--once"):
        subprocess.run(
            [sys.executable, "-m", "radar_ai.workers.recommendations", command],
            cwd=ROOT,
            env=env,
            check=True,
        )
    with psycopg.connect(isolated, row_factory=dict_row) as conn:
        row = conn.execute(
            "SELECT id,status,outcome,attempts,last_error FROM recommendation_jobs WHERE id=%s",
            (job["id"],),
        ).fetchone()
        candidate = conn.execute(
            "SELECT id,payload,verification_status FROM insight_candidates WHERE job_id=%s",
            (job["id"],),
        ).fetchone()
        published = conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"]
    assert row["status"] == "completed" and row["outcome"] == args.expect, row
    if args.expect == "candidate":
        assert candidate and candidate["verification_status"] in {
            "review_required",
            "approved",
        }
    else:
        assert candidate is None
    assert published == published_before
    ledger_after = hashlib.sha256(ledger.read_bytes()).hexdigest()
    assert ledger_before == ledger_after
    database_item = item.model_copy(
        update={
            "news_input_version_id": news_id["id"],
            "company_profile_version_id": profile_id["id"],
        }
    )
    input_hash = fingerprint(database_item.model_dump(exclude={"job_id"}))
    matching_traces = [
        json.loads(path.read_text())
        for path in (OUTPUT / "worker-traces").glob("*.json")
        if json.loads(path.read_text()).get("input_fingerprint") == input_hash
    ]
    assert matching_traces
    receipts = matching_traces[0]["inference_receipts"]
    assert receipts and all(row["cache_hit"] for row in receipts)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    case_key = fingerprint(
        {
            "company_id": args.company,
            "role": args.role,
            "news_id": args.news,
            "source_version": args.version,
            "pipeline": args.pipeline,
        }
    )[:16]
    case_output = OUTPUT / "cases" / case_key
    case_output.mkdir(parents=True, exist_ok=True)
    if candidate:
        (case_output / "worker-candidate.private.json").write_text(
            json.dumps(candidate["payload"], ensure_ascii=False, indent=2)
        )
    summary = {
        "job": row,
        "candidate_id": candidate["id"] if candidate else None,
        "verification_status": candidate["verification_status"] if candidate else None,
        "published_insights": published,
        "sqlite_news_version_id": args.version,
        "postgres_news_version_id": news_id["id"],
        "news_hash": fingerprint(news),
        "profile_hash": fingerprint(profile),
        "live_enabled": False,
        "processor": env["ML_PROCESSOR"],
        "schema": SCHEMA,
        "cache_hits": len(receipts),
        "new_paid_calls": 0,
        "ledger_unchanged": True,
        "case_key": case_key,
        "company_id": args.company,
        "role": args.role,
        "news_id": args.news,
        "pipeline_version": args.pipeline,
    }
    (case_output / "worker-smoke.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
