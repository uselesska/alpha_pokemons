"""Explicit database selection for the independent corpus."""

import os


def target_database():
    name = os.environ.get("NIGHT_TARGET_DATABASE", "radar_ml_dev")
    if name not in {"radar_ml_dev", "radar"}:
        raise ValueError("invalid_night_target_database")
    return name
