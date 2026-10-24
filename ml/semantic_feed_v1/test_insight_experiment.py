import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ml.business_analysis_v1.research_ledger import Ledger

from .insight_experiment import SavedCompletion, freeze_case, resume_budget_history


def gateway(tmp_path):
    output = tmp_path / "new-analysis"
    output.mkdir()
    return SimpleNamespace(
        output=output,
        ledger=Ledger(tmp_path / "ledger.sqlite3"),
        complete=lambda *a: pytest.fail("unexpected physical dispatch"),
    )


def test_offline_miss_never_dispatches_or_reserves(tmp_path):
    adapter = SavedCompletion(gateway(tmp_path))
    with pytest.raises(ValueError, match="offline_analysis_cache_miss"):
        adapter.complete({"model": "example"}, "company:news:cfo:analysis")
    assert adapter.gateway.ledger.balance()["used"] == 0


def test_exact_saved_stage_replays_and_unknown_stage_never_retries(tmp_path):
    adapter = SavedCompletion(gateway(tmp_path), allow_live=True)
    ledger = adapter.gateway.ledger
    body = {"model": "example"}
    attempt = ledger.reserve(
        run_id=adapter.gateway.output.name,
        bucket="analyst",
        model="example",
        prompt_version="test",
        case_id="pair:cfo:analysis",
        stage="Analyst",
        gateway_remaining=100,
    )
    with pytest.raises(ValueError, match="spent_stage_cannot_be_retried"):
        adapter.complete(body, "pair:cfo:analysis")
    ledger.finish(attempt, status="ok")
    (adapter.gateway.output / f"attempt-{attempt:04}.json").write_text(
        json.dumps({"request": body, "response": "saved", "finish_reason": "stop"})
    )
    assert adapter.complete(body, "pair:cfo:analysis") == "saved"
    assert adapter.cache_hits == 1
    with pytest.raises(ValueError, match="saved_analysis_request_mismatch"):
        adapter.complete({"model": "changed"}, "pair:cfo:analysis")
    assert ledger.balance()["used"] == 1


def test_resume_preserves_budget_observations_and_original_reset_epoch(tmp_path):
    from ml.business_analysis_v1.live_smoke import Live

    adapter = gateway(tmp_path)
    history = [
        {
            "budget_reset_at": "original-epoch",
            "remaining": 100,
            "timestamp": "original-time",
        }
    ]
    (adapter.output / "budgets.json").write_text(json.dumps(history))
    live = Live(None, "unused-offline-key", adapter.ledger, adapter.output)
    resume_budget_history(live)
    assert live.reset_at == "original-epoch"
    live.budgets.append({"budget_reset_at": "original-epoch", "remaining": 99})
    live.save_budgets()
    assert json.loads((adapter.output / "budgets.json").read_text())[0] == history[0]


def test_resume_cannot_switch_to_another_previously_unspent_pair(tmp_path):
    from .personalized import analyst_context
    from .semantic_validation_v2 import validate_result_v2

    fixtures = json.loads(
        (Path(__file__).parent / "validation-v2-fixtures.json").read_text()
    )
    case = next(c for c in fixtures["cases"] if c["case_id"] == "P04")
    trace = {"context": case["context"], "cache_key": case["cache_key"]}
    result = validate_result_v2(case["raw_response"], case["context"])["result"]
    context = analyst_context(trace, result, "cfo")
    freeze_case(trace, context, tmp_path)
    freeze_case(trace, context, tmp_path)
    with pytest.raises(ValueError, match="analysis_experiment_inputs_changed"):
        freeze_case({**trace, "cache_key": "different-pair-cache"}, context, tmp_path)
    assert (
        json.loads((tmp_path / f"input-{context.company_id}.json").read_text())[
            "recorded_before_first_dispatch"
        ]
        is True
    )
