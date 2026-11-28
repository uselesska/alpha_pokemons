"""Worker lanes: the regular queue and the urgent lane for admin checks.

The main lane (common background stage plus the regular recommendation worker)
makes one model call at a time. The urgent lane claims only priority>0 jobs and
has its own dispatch guard, so an admin check runs in parallel with the main lane
instead of waiting behind it. ML_PRIORITY_LANE=0 restores the single shared lane.
"""

import os

from ml.fulltext_recommendations.inference import STATE

DISPATCH = STATE / "mvp-integration" / "dispatch"


def lane():
    value = os.environ.get("ML_LANE", "main")
    if value not in ("main", "priority"):
        raise ValueError("invalid_ML_LANE")
    return value


def priority_lane_enabled():
    return os.environ.get("ML_PRIORITY_LANE", "1") != "0"


def dispatch_guard():
    return DISPATCH / (
        "inference-priority.guard" if lane() == "priority" else "inference.guard"
    )


def main_queue_busy(conn):
    """Background steps pause while the regular queue has work; urgent jobs do not pause them."""
    own_lane = " AND priority=0" if priority_lane_enabled() else ""
    return (
        conn.execute(
            "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running')"
            + own_lane
            + " LIMIT 1"
        ).fetchone()
        is not None
    )
