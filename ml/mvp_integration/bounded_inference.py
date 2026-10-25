"""User-authorized small live pilot: one writer, 12 distinct misses maximum.

The limit is cumulative in the existing ledger, including failed/uncertain
dispatches. Cache hits do not consume it. Never retry an uncertain request.
"""

import httpx

from ml.business_analysis_v1.live_smoke import api_key
from ml.fulltext_recommendations.inference import LEDGER, ROOT, Inference
from ml.semantic_feed_v1.runner import ControlledRunner
from ml.semantic_feed_v1.semantic import fingerprint

POLICY_VERSION = "autonomous-mvp-20261025"
DISPATCH = ROOT / ".scratch/mvp-integration" / POLICY_VERSION
MAX_REQUESTS = 12


class BoundedInference(Inference):
    def __init__(self, context, *, allowed=False):
        super().__init__(context, live=allowed)

    def complete(self, body):
        key = fingerprint(body)
        cache = self.storage / "cache" / (key + ".json")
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
    from ml.mvp_integration.processor import process_with

    # A separate processor is selected explicitly; the historical offline
    # processor still cannot be switched live through inherited environment.
    return process_with(payload, context, BoundedInference(context, allowed=True))
