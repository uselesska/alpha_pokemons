"""User-authorized live cohort: one writer, 72 distinct misses maximum.

The limit is cumulative in the existing ledger, including failed/uncertain
dispatches. Cache hits do not consume it. Never retry an uncertain request.
"""

import os
import time

import httpx

from ml.business_analysis_v1.live_smoke import api_key
from ml.event_corpus_v1.locking import writer_lock
from ml.fulltext_recommendations.inference import LEDGER, ROOT, Inference
from ml.semantic_feed_v1.runner import ControlledRunner
from ml.semantic_feed_v1.semantic import fingerprint

POLICY_VERSION = "autonomous-mvp-20261025"
DISPATCH = ROOT / ".scratch/mvp-integration" / POLICY_VERSION
# User approved raising the cumulative cap from 12 to 72 on 26 October.
# Keep the same run_id, so the earlier 9 requests remain counted.
MAX_REQUESTS = 72


class BoundedInference(Inference):
    def __init__(self, context, *, allowed=False, background=False):
        super().__init__(context, live=allowed)
        self.background = background

    def prepared_events(self, news):
        from ml.mvp_integration.background import PreparedMixin

        return PreparedMixin.prepared_events(self, news)

    def prepared_assessment(self, item, event, observed):
        if item.pipeline_version != "fulltext-role-alfa/2":
            return None
        from ml.mvp_integration.background import PreparedMixin

        return PreparedMixin.prepared_assessment(self, item, event, observed)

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
        if self.live and not cache.exists() and self.runner is None:
            # The original runner checks persisted run_id attempt counts while
            # holding its shared writer lock. The output name is never rotated.
            self.client = httpx.Client(timeout=30, follow_redirects=False)
            self.runner = ControlledRunner(
                client=self.client,
                key=api_key(),
                ledger=LEDGER,
                output=DISPATCH,
                live=True,
                max_attempts=MAX_REQUESTS,
                sequential_pilot=True,
            )
            self.runner.preflight(contract_probe=True, reasoning_effort="high")
            self.runner.supported_reasoning = ("high",)
        return super().complete(body)


def process(payload, context):
    import psycopg

    from ml.mvp_integration.processor import process_with

    background = False
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        if conn.execute("SELECT to_regclass('ml_feed_job_origins')").fetchone()[0]:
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
