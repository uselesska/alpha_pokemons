"""Immutable input submission shared by HTTP intake and the small pilot."""

import json

from psycopg.types.json import Jsonb

from ml.mvp_integration.processor import frozen_profile
from ml.semantic_feed_v1.semantic import fingerprint


def explanation_for(conn, job_id):
    from ml.fulltext_recommendations.inference import STATE

    row = conn.execute(
        """SELECT j.company_id,j.role,j.pipeline_version,j.news_input_version_id,
        j.company_profile_version_id,p.schema_version AS profile_schema_version,
        n.payload AS news,p.payload AS company_profile FROM recommendation_jobs j
        JOIN news_input_versions n ON n.id=j.news_input_version_id
        JOIN company_profile_versions p ON p.id=j.company_profile_version_id WHERE j.id=%s""",
        (job_id,),
    ).fetchone()
    expected = fingerprint({"schema_version": "recommendation-input/1", **row})
    for path in (STATE / "mvp-integration/worker-traces").glob("*.json"):
        trace = json.loads(path.read_text())
        if trace.get("input_fingerprint") != expected:
            continue
        if fingerprint(trace) != path.stem:
            raise ValueError("worker_trace_integrity_error")
        for decision in reversed(trace["decisions"]):
            rationale = decision.get("result", {}).get("short_rationale", "")
            if rationale and len(rationale.encode()) <= 4000:
                return rationale
    return "Недостаточно подтверждённых данных для карточки."


def submit(conn, news, profile, role, pipeline="fulltext-role-alfa/2", *, priority=0):
    """Queue (or find) the job; priority>0 sends it to the urgent lane of the worker.

    An existing job that still waits in the main queue is moved to the urgent lane;
    one that is already running there is left to finish.
    """
    profile = frozen_profile(profile)
    news = news.model_dump() if hasattr(news, "model_dump") else news
    nid = conn.execute(
        "SELECT id FROM news_input_versions WHERE source_news_id=%s AND payload=%s ORDER BY id DESC LIMIT 1",
        (news["id"], Jsonb(news)),
    ).fetchone()
    if not nid:
        nid = conn.execute(
            """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
        VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (news["id"], news["schema_version"], fingerprint(news), Jsonb(news)),
        ).fetchone()
    if not nid:
        nid = conn.execute(
            "SELECT id FROM news_input_versions WHERE source_news_id=%s AND input_hash=%s",
            (news["id"], fingerprint(news)),
        ).fetchone()
    pid = conn.execute(
        """INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
        VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
        (
            profile["company_id"],
            profile["schema_version"],
            fingerprint(profile),
            Jsonb(profile),
        ),
    ).fetchone()
    if not pid:
        pid = conn.execute(
            "SELECT id FROM company_profile_versions WHERE company_id=%s AND input_hash=%s",
            (profile["company_id"], fingerprint(profile)),
        ).fetchone()
    params = (nid["id"], pid["id"], profile["company_id"], role, pipeline)
    job = conn.execute(
        """INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version,max_attempts,priority)
        VALUES(%s,%s,%s,%s,%s,1,%s) ON CONFLICT DO NOTHING RETURNING id""",
        (*params, priority),
    ).fetchone()
    if not job:
        job = conn.execute(
            """SELECT id FROM recommendation_jobs WHERE news_input_version_id=%s AND company_profile_version_id=%s
            AND company_id=%s AND role=%s AND pipeline_version=%s""",
            params,
        ).fetchone()
        if priority:
            conn.execute(
                """UPDATE recommendation_jobs SET priority=greatest(priority,%s)
                WHERE id=%s AND status='queued'""",
                (priority, job["id"]),
            )
    return job["id"]
