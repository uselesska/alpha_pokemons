"""Request budget of the live runtime: user work keeps a reserve over background.

ML_MAX_LIVE_REQUESTS — cumulative paid requests for ML_RUN_ID (ledger).
ML_BACKGROUND_RESERVE — requests background preparation leaves for users.
ML_BACKGROUND=0 turns background preparation off; without LLM_* it is off too.
"""

import os

from ml.fulltext_recommendations.inference import LEDGER
from ml.mvp_integration.gateway import configured, max_requests, used_requests


def used_calls():
    return used_requests(LEDGER)


def reserve():
    try:
        return max(int(os.environ.get("ML_BACKGROUND_RESERVE") or 20), 0)
    except ValueError:
        raise ValueError("invalid_ML_BACKGROUND_RESERVE") from None


def effective_remaining(default_cap=None):
    cap = max_requests() if default_cap is None else min(default_cap, max_requests())
    return max(0, cap - used_calls()) if configured() else 0


def check_user_generation():
    if not configured():
        raise ValueError("gateway_not_configured")
    if used_calls() >= max_requests():
        raise ValueError("semantic_attempt_limit")


def background_open():
    if os.environ.get("ML_BACKGROUND", "1") == "0" or not configured():
        return False
    return used_calls() < max_requests() - reserve()
