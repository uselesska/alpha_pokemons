"""Live inference for the runtime worker: exact cache first, then the env gateway.

The cap is cumulative per ML_RUN_ID in the ledger (ML_MAX_LIVE_REQUESTS),
including failed/uncertain dispatches. Cache hits do not consume it. Never retry
an uncertain request.
"""

import os
import time

import httpx

from ml.event_corpus_v1.locking import writer_lock
from ml.fulltext_recommendations.inference import LEDGER, STATE, Inference
from ml.mvp_integration.gateway import GatewayRunner, max_requests
from ml.semantic_feed_v1.semantic import fingerprint

DISPATCH = STATE / "mvp-integration" / "dispatch"


def __getattr__(name):
    # Read on use, so the cap follows the environment of the running process.
    if name == "MAX_REQUESTS":
        return max_requests()
    raise AttributeError(name)


class BoundedInference(Inference):
    def __init__(self, context, *, allowed=False, background=False):
        super().__init__(context, live=allowed)
        self.background = background

    def prepared_events(self, news):
        from ml.mvp_integration.background import PreparedMixin

        return PreparedMixin.prepared_events(self, news)

    def prepared_assessment(self, item, event, observed, match=None):
        if item.pipeline_version != "fulltext-role-alfa/2":
            return None
        from ml.mvp_integration.background import PreparedMixin

        return PreparedMixin.prepared_assessment(
            self, item, event, observed, match=match
        )

    def complete(self, body):
        # Finish an in-flight common call, then give the personal queue priority.
        while True:
            self.check()
            try:
                with writer_lock(DISPATCH / "inference.guard"):
                    return self._complete(body)
            except ValueError as error:
                if str(error) != "another_writer_is_active":
                    raise
                time.sleep(0.1)

    def _complete(self, body):
        if not self.live:
            return super().complete(body)
        key = fingerprint(body)
        cache = self.storage / "cache" / (key + ".json")
        if not self.background and not cache.exists():
            from ml.mvp_integration.live_policy import check_user_generation

            check_user_generation()
        if self.background and not cache.exists():
            from ml.mvp_integration.live_policy import background_open

            if not background_open():
                raise ValueError("background_generation_paused")
            if getattr(self, "common_stage", False):
                import psycopg

                with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                    if conn.execute(
                        "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
                    ).fetchone():
                        raise ValueError("background_yielded_to_user")
        if not cache.exists() and self.runner is None:
            self.client = httpx.Client(timeout=30, follow_redirects=False)
            self.runner = GatewayRunner(client=self.client, ledger=LEDGER)
        return super().complete(body)


def process(payload, context):
    import psycopg
    from radar_ai.workers.processing import ProcessingFailure

    from ml.mvp_integration.processor import process_with

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        current = conn.execute(
            """SELECT j.from_correction FROM recommendation_jobs j
            JOIN current_news_inputs n ON n.id=j.news_input_version_id WHERE j.id=%s""",
            (payload["job_id"],),
        ).fetchone()
        if current is None:
            raise ProcessingFailure("superseded_news_version", retryable=False)
        background = False
        # Corrections replace already requested results and use the regular inference budget.
        if (
            not current[0]
            and conn.execute("SELECT to_regclass('ml_feed_job_origins')").fetchone()[0]
        ):
            origin = conn.execute(
                "SELECT origin FROM ml_feed_job_origins WHERE job_id=%s",
                (payload["job_id"],),
            ).fetchone()
            background = origin is not None and origin[0] == "background"

    # A separate processor is selected explicitly; the historical offline
    # processor still cannot be switched live through inherited environment.
    return process_with(
        payload, context, BoundedInference(context, allowed=True, background=background)
    )
