"""Offline bridge for JSONB snapshots and the frozen full-text ML pipeline.

The historical prompts contain nested JSON serialized in insertion order.
JSONB loses that order. Restore it only from an exactly equal frozen profile;
never substitute a different profile or use approximate cache matching.
"""

import json
from pathlib import Path

from pydantic import ValidationError

from ml.fulltext_recommendations import run
from ml.fulltext_recommendations.contracts import Input
from ml.fulltext_recommendations.inference import ROOT, STATE, Inference
from ml.semantic_feed_v1.semantic import fingerprint, write_new


def frozen_profile(profile, *, path=None):
    path = path or ROOT / "company_profiles_v1/results/company_profiles.jsonl"
    matches = [
        row
        for row in map(json.loads, Path(path).read_text(encoding="utf-8").splitlines())
        if row["company_id"] == profile["company_id"]
    ]
    if len(matches) != 1 or fingerprint(matches[0]) != fingerprint(profile):
        raise ValueError("frozen_profile_mismatch")
    return matches[0]


def process(payload, context):
    # Deliberately offline even if an inherited shell contains ML_FULLTEXT_LIVE=1.
    # Live processing needs its own reconciled budget and processor version.
    inference = Inference(context, live=False)
    return process_with(payload, context, inference)


def process_with(payload, context, inference):
    from radar_ai.workers.processing import ProcessingFailure

    try:
        item = Input.model_validate(payload)
        item.company_profile = frozen_profile(item.company_profile)
        output, trace = run(item, inference)
        target = (
            STATE / "mvp-integration/worker-traces" / (fingerprint(trace) + ".json")
        )
        try:
            write_new(target, trace)
        except FileExistsError:
            pass
        return output
    except ValidationError:
        raise ProcessingFailure("ml_invalid_input") from None
    except ValueError as error:
        allowed = {
            "offline_cache_miss",
            "cache_integrity_error",
            "frozen_profile_mismatch",
            "deadline_or_cancellation",
            "bank_provenance_mismatch",
            "paid_attempt_requires_reconciliation",
            "semantic_attempt_limit",
            "gateway_balance_unavailable",
            "gateway_budget_margin_exhausted",
            "semantic_runner_stopped",
            "background_generation_paused",
            "post_reset_generation_limit",
            "gateway_not_configured",
            "gateway_http_error",
            "gateway_timeout",
            "gateway_invalid_response",
        }
        code = str(error) if str(error) in allowed else "ml_validation_failed"
        raise ProcessingFailure(code, retryable=False) from None
    except (KeyError, TypeError):
        raise ProcessingFailure("ml_invalid_input") from None
    except OSError:
        raise ProcessingFailure("ml_runtime_unavailable") from None
    finally:
        inference.close()
