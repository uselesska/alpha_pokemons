"""One small authorized CFO cohort, real worker, bounded paid misses."""

import json
import os
import subprocess
import sys

import psycopg
from psycopg.rows import dict_row

from ml.fulltext_recommendations.demo import DemoService
from ml.mvp_integration.intake import submit
from ml.mvp_integration.smoke import OUTPUT, ROOT


def main():
    service = DemoService()
    # Existing role-neutral validations can be reused; role analysis remains
    # distinct. The labour story has not been analyzed for this company.
    cases = [
        ("finmarket_c76d5f2efb80", 103, "fulltext-role/1"),
        ("lenta_economics_30a833718c65", 337, "fulltext-role-alfa/1"),
        ("lenta_economics_93515bdd98c1", 138, "fulltext-role/1"),
    ]
    results = []
    for news, version, pipeline in cases:
        item = service._item("U_19717", "cfo", news, version, pipeline)
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            job_id = submit(conn, item.news, item.company_profile, item.role, pipeline)
            existing = conn.execute(
                "SELECT status FROM recommendation_jobs WHERE id=%s", (job_id,)
            ).fetchone()
        if existing["status"] == "queued":
            env = dict(
                os.environ,
                ML_PROCESSOR="ml.mvp_integration.bounded_inference:process",
                ML_PIPELINE_VERSION=pipeline,
                WORKER_JOB_TIMEOUT_SECONDS="900",
                PYTHONPATH=os.pathsep.join(
                    (str(ROOT), str(ROOT / "services/py-ai/src"))
                ),
            )
            # No shell retries; worker max_attempts=1. Secrets remain in .env.
            with (OUTPUT / "pilot-worker.log").open("a") as log:
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "radar_ai.workers.recommendations",
                        "--once",
                    ],
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                    cwd=ROOT,
                )
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            result = conn.execute(
                "SELECT id,status,outcome,last_error FROM recommendation_jobs WHERE id=%s",
                (job_id,),
            ).fetchone()
        results.append(result)
        (OUTPUT / "pilot-results.json").write_text(json.dumps(results, indent=2))
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
