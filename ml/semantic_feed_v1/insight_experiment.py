"""Explicit three-case Analyst7 experiment; exact saved replay is the default."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from ml.business_analysis_v1.engine import run
from ml.business_analysis_v1.live_smoke import Live, smoke_client
from ml.business_analysis_v1.research_ledger import Ledger
from ml.event_corpus_v1.locking import writer_lock
from ml.workflow_inspector_v1.inspector import ROOT, load_key

from .personalized import analyst_context, decision_layer
from .semantic import MODEL, fingerprint, write_new

RESEARCH = ROOT / "ml/.scratch/ml-quality-research"
OUTPUT = RESEARCH / "ml044-insights-20261025"
CASES = ("U_102920", "U_107248", "U_209525")
SETTINGS = {"max_tokens": None, "reasoning_effort": "high"}


def resume_budget_history(gateway):
    path = gateway.output / "budgets.json"
    if path.exists():
        history = json.loads(path.read_text())
        if not isinstance(history, list) or any(
            not isinstance(row, dict) or "budget_reset_at" not in row for row in history
        ):
            raise ValueError("saved_budget_history_invalid")
        gateway.budgets = history
        if history:
            gateway.reset_at = history[-1]["budget_reset_at"]


def freeze_case(trace, context, output):
    """Refuse retargeting a company to another pair or evidence version on resume."""
    from . import semantic_validation_v2

    manifest = {
        "version": "ml044-analyst-input/1",
        "company_id": context.company_id,
        "pair_id": trace["context"]["pair_id"],
        "role": context.role,
        "semantic_cache_key": trace["cache_key"],
        "semantic_context_fingerprint": fingerprint(trace["context"]),
        "analyst_context_fingerprint": fingerprint(context.model_dump()),
        "validator_code_sha256": hashlib.sha256(
            Path(semantic_validation_v2.__file__).read_bytes()
        ).hexdigest(),
        "registry_fingerprint": fingerprint(semantic_validation_v2.REGISTRY),
    }
    path = output / f"input-{context.company_id}.json"
    if path.exists():
        saved = json.loads(path.read_text())
        if any(saved.get(key) != value for key, value in manifest.items()):
            raise ValueError("analysis_experiment_inputs_changed")
        return
    prior = []
    for path_old in output.glob("attempt-*.json"):
        body = json.loads(path_old.read_text())["request"]
        original = json.loads(body["messages"][1]["content"])["context"]
        if original["company_id"] == context.company_id:
            prior.append(original)
    if any(
        fingerprint(original) != manifest["analyst_context_fingerprint"]
        for original in prior
    ):
        raise ValueError("analysis_experiment_inputs_changed")
    # First three calls predate this extra freeze; bind to their actual inputs
    # retrospectively without pretending this manifest existed before dispatch.
    write_new(path, {**manifest, "recorded_before_first_dispatch": not prior})


class SavedCompletion:
    """Reuse exact successes; a spent/uncertain stage is never redispatched."""

    def __init__(self, gateway, *, allow_live=False):
        self.gateway = gateway
        self.allow_live = allow_live
        self.cache_hits = 0

    def complete(self, body, case_id):
        gateway = self.gateway
        with writer_lock(gateway.ledger.path.parent / "visual-pipeline.guard"):
            with sqlite3.connect(gateway.ledger.path) as db:
                prior = db.execute(
                    "SELECT id,status FROM attempts WHERE run_id=? AND case_id=?",
                    (gateway.output.name, case_id),
                ).fetchall()
                count = db.execute(
                    "SELECT count(*) FROM attempts WHERE run_id=?",
                    (gateway.output.name,),
                ).fetchone()[0]
            if prior:
                if len(prior) != 1 or prior[0][1] != "ok":
                    raise ValueError("spent_stage_cannot_be_retried")
                record = json.loads(
                    (gateway.output / f"attempt-{prior[0][0]:04}.json").read_text()
                )
                if (
                    record["request"] != body
                    or record.get("finish_reason") != "stop"
                    or not isinstance(record.get("response"), str)
                ):
                    raise ValueError("saved_analysis_request_mismatch")
                self.cache_hits += 1
                return record["response"]
            if not self.allow_live:
                raise ValueError("offline_analysis_cache_miss")
            if count >= 6:
                raise ValueError("analysis_experiment_attempt_limit")
            return gateway.complete(body, case_id)


def main():
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly authorize this fixed new three-case experiment",
    )
    args = parser.parse_args()
    load_key()
    key = os.environ.get("NEWS_EVENTS_API_KEY", "")
    if args.live and not key:
        raise ValueError("gateway_key_unavailable")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    metadata = {
        "version": "ml044-analyst-experiment/1",
        "model": MODEL,
        "generation_settings": SETTINGS,
        "companies": list(CASES),
        "key_fingerprint": hashlib.sha256(key.encode()).hexdigest() if key else None,
    }
    metadata_path = OUTPUT / "experiment.json"
    with writer_lock(RESEARCH / "visual-pipeline.guard"):
        if metadata_path.exists():
            saved = json.loads(metadata_path.read_text())
            compared = (
                metadata
                if args.live
                else {**metadata, "key_fingerprint": saved.get("key_fingerprint")}
            )
            if saved != compared:
                raise ValueError("experiment_account_or_settings_changed")
        elif args.live:
            write_new(metadata_path, metadata)
    cache = ROOT / "ml/.scratch/semantic-feed/continuation-20261024/cache"
    traces = [json.loads(p.read_text()) for p in sorted(cache.glob("*.json"))]
    summaries = []
    with smoke_client() as client:
        gateway = Live(client, key, Ledger(RESEARCH / "ledger.sqlite3"), OUTPUT)
        resume_budget_history(gateway)
        completion = SavedCompletion(gateway, allow_live=args.live)
        if args.live and (
            gateway.balance() <= 70
            or MODEL not in (gateway.allowed_models or [])
            and "*" not in (gateway.allowed_models or [])
        ):
            raise ValueError("gateway_model_or_budget_unavailable")
        for uid in CASES:
            selected = next(
                (
                    t
                    for t in traces
                    if t["context"]["company_id"] == uid
                    and t["identity"]["request"].get("reasoning_effort") == "high"
                    and (decision_layer(t, "validated-v2")["result"] or {}).get(
                        "decision"
                    )
                    == "supported_conditional"
                ),
                None,
            )
            if selected is None:
                raise ValueError("supported_saved_pair_unavailable")
            context = analyst_context(
                selected, decision_layer(selected, "validated-v2")["result"], "cfo"
            )
            with writer_lock(RESEARCH / "visual-pipeline.guard"):
                freeze_case(selected, context, OUTPUT)
            pair_id = context.company_id + ":" + context.news_id

            def complete(body, pair_id=pair_id):
                stage = body["response_format"]["json_schema"]["name"]
                return completion.complete(body, pair_id + ":cfo:" + stage)

            analysis = run(context, complete, model=MODEL, generation_settings=SETTINGS)
            record = {
                **analysis,
                "semantic_provenance": {
                    "layer": "validated-v2",
                    "cache_key": selected["cache_key"],
                    "raw_fingerprint": selected["raw_fingerprint"],
                    "reviewer_status": "ai_assisted_pending_review",
                    "independent_human": False,
                },
                "generation_settings": SETTINGS,
            }
            path = OUTPUT / f"insight-{uid}.json"
            if path.exists():
                if json.loads(path.read_text()) != record:
                    raise ValueError("immutable_analysis_collision")
            else:
                write_new(path, record)
            summaries.append(
                {
                    "company_id": uid,
                    "news_id": context.news_id,
                    "role": "cfo",
                    "verification_status": analysis["verification_status"],
                    "outcome": analysis["analytical_outcome"],
                    "deterministic_findings": analysis["deterministic_findings"],
                    "trace": str(path.relative_to(ROOT)),
                    "fingerprint": fingerprint(record),
                }
            )
    print(
        json.dumps(
            {
                "cases": summaries,
                "exact_cache_hits": completion.cache_hits,
                "published": False,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
