"""Derive the published timeline from a content-verified real worker trace."""

import json
import sqlite3
from pathlib import Path

from ml.fulltext_recommendations.inference import ROOT
from ml.semantic_feed_v1.semantic import fingerprint

WORKER_TRACES = ROOT / ".scratch/mvp-integration/worker-traces"


def usage_for(trace):
    from ml.fulltext_recommendations.inference import LEDGER

    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    live = [r for r in trace["inference_receipts"] if not r["cache_hit"]]
    if not live:
        return usage
    with sqlite3.connect(LEDGER.resolve().as_uri() + "?mode=ro", uri=True) as db:
        for receipt in live:
            rows = db.execute(
                "SELECT usage FROM attempts WHERE case_id=? AND status='ok'",
                (receipt["ledger_case_id"],),
            ).fetchall()
            if len(rows) != 1:
                raise ValueError("unique_successful_usage_receipt_required")
            saved = json.loads(rows[0][0])
            for key in usage:
                value = saved.get(key)
                if type(value) is not int or value < 0:
                    raise ValueError("valid_token_usage_required")
                usage[key] += value
    return usage


def verify_receipts(receipts):
    from ml.fulltext_recommendations.inference import STORAGE

    for receipt in receipts:
        key = receipt["request_fingerprint"]
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("invalid_receipt_fingerprint")
        saved = json.loads((STORAGE / "cache" / (key + ".json")).read_text())
        if (
            fingerprint(saved["request"]) != key
            or fingerprint(saved["response"]) != receipt["response_hash"]
            or saved["response_hash"] != receipt["response_hash"]
        ):
            raise ValueError("inference_receipt_integrity_error")


def verified_trace(candidate):
    for path in Path(WORKER_TRACES).glob("*.json"):
        trace = json.loads(path.read_text())
        if (
            trace.get("input_fingerprint")
            != candidate["ml_payload"]["input_fingerprint"]
        ):
            continue
        if fingerprint(trace.get("output", {}).get("candidate")) != fingerprint(
            candidate
        ):
            continue
        if path.stem != fingerprint(trace):
            raise ValueError("worker_trace_integrity_error")
        receipts = trace.get("inference_receipts", [])
        if not receipts or not all(
            type(receipt.get("cache_hit")) is bool for receipt in receipts
        ):
            raise ValueError("inference_receipts_required")
        verify_receipts(receipts)
        return trace, path.stem
    raise ValueError("matching_worker_trace_required")


def steps(candidate, card):
    trace, trace_hash = verified_trace(candidate)
    usage = usage_for(trace)
    if not trace["events"] or not trace["decisions"]:
        raise ValueError("incomplete_worker_trace")
    accepted = [
        analysis
        for analysis in trace["analyses"]
        if not analysis["findings"]
        and analysis.get("critic") == {"decision": "accept_for_review", "findings": []}
    ]
    if not accepted:
        raise ValueError("accepted_analysis_trace_required")
    known_sources = {source["id"] for source in card["sources"]}
    news = "news:" + candidate["news_id"]
    bank = sorted(source for source in known_sources if source.startswith("alfa:"))
    profile = sorted(
        source for source in known_sources if source.startswith("profile:")
    )
    features = [feature["ref"] for feature in card["relevance"]["matched_features"]]
    rows = [
        (
            "tool",
            "pinned_inputs",
            "Проверены закреплённые входы компании и новости",
            [news] + profile,
            features,
        ),
        (
            "tool",
            "saved_event_extraction",
            f"Извлечено подтверждённых событий: {len(trace['events'])}",
            [news],
            [],
        ),
        (
            "tool",
            "saved_semantic_decision",
            f"Проверок применимости: {len(trace['decisions'])}",
            [news] + profile,
            features,
        ),
        (
            "tool",
            "reviewed_bank_context",
            f"Проверенных исторических источников банка: {len(bank)}",
            bank,
            [],
        ),
        (
            "critic",
            "saved_gate_and_critic",
            "Ролевой анализ прошёл сохранённые проверки Gate и Critic",
            sorted(known_sources),
            features,
        ),
        (
            "final",
            "publication_policy",
            "Проверена политика публикации и привязка решения к содержимому карточки",
            [],
            [],
        ),
    ]
    return [
        {
            "seq": seq,
            "stage": stage,
            "name": name,
            "status": "skipped"
            if name == "reviewed_bank_context" and not bank
            else "ok",
            "summary": summary,
            "source_ids": sources,
            "feature_refs": refs,
            "proof": {
                "worker_trace_hash": trace_hash,
                "cache_hits": sum(r["cache_hit"] for r in trace["inference_receipts"]),
                "new_calls": sum(
                    not r["cache_hit"] for r in trace["inference_receipts"]
                ),
                "usage": usage,
            },
        }
        for seq, (stage, name, summary, sources, refs) in enumerate(rows, 1)
    ]
