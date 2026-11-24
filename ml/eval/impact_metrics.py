"""Development measurements. Structural acceptance is never semantic precision."""

import math
from statistics import median


def fraction(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def proposal_metrics(results, judgments=()):
    """Judgments are external reviews, never inferred from validator acceptance."""
    hypotheses = [h for result in results for h in result.hypotheses]
    ids = {h.hypothesis_id for h in hypotheses}
    reviews = {}
    for row in judgments:
        ident = row["hypothesis_id"]
        if ident not in ids or ident in reviews:
            raise ValueError("unknown_or_duplicate_judgment")
        if row["verdict"] not in {"accepted", "rejected", "needs_review"}:
            raise ValueError("invalid_judgment")
        if not isinstance(row["errors"], list) or not isinstance(
            row["adds_to_baseline"], bool
        ):
            raise TypeError("explicit_errors_and_baseline_comparison_required")
        reviews[ident] = row
    reviewed = list(reviews.values())
    rejected = [p for result in results for p in result.rejected]
    return {
        "input_events": len(results),
        "structurally_accepted_proposals": len(hypotheses),
        "unique_proposals": len(ids),
        "duplicate_proposals": len(hypotheses) - len(ids),
        "structurally_rejected_proposals": len(rejected),
        "structural_rejection_reasons": {
            reason: sum(p["reason"] == reason for p in rejected)
            for reason in sorted({p["reason"] for p in rejected})
        },
        "review_coverage": fraction(len(reviewed), len(ids)),
        "accepted_on_review": fraction(
            sum(r["verdict"] == "accepted" for r in reviewed), len(reviewed)
        ),
        "accepted_additions_to_baseline": sum(
            r["verdict"] == "accepted" and r["adds_to_baseline"] for r in reviewed
        )
        if reviewed
        else None,
        "reviewed_with_errors": fraction(
            sum(bool(r["errors"]) for r in reviewed), len(reviewed)
        ),
        "semantic_quality_verified": False,
        "note": "Review provenance and independence must be assessed separately; acceptance by schema is not a gold label.",
    }


def ranking_metrics(pool, qrels, rankings, *, k=5):
    """Same frozen pool for all systems. Missing labels block aggregate metrics.

    P@k uses k, including missing result slots. nDCG uses all graded pool labels;
    queries with no relevant item have undefined nDCG and are counted separately.
    """
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("positive_k_required")
    if not set(qrels) <= pool.keys() or not set(rankings) <= pool.keys():
        raise ValueError("unknown_query")
    rows = []
    for query, candidates in pool.items():
        ranked, labels = rankings.get(query, []), qrels.get(query, {})
        if len(set(candidates)) != len(candidates) or len(set(ranked)) != len(ranked):
            raise ValueError("duplicate_candidate")
        if not set(labels) <= set(candidates) or not set(ranked) <= set(candidates):
            raise ValueError("candidate_outside_frozen_pool")
        if any(type(v) is not int or not 0 <= v <= 3 for v in labels.values()):
            raise ValueError("graded_labels_0_to_3_required")
        complete = set(labels) == set(candidates)
        top = ranked[:k]
        p_at_k = sum(labels[x] > 0 for x in top) / k if complete else None
        ndcg = None
        relevant = sum(v > 0 for v in labels.values()) if complete else None
        if complete and relevant:

            def dcg(grades):
                return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(grades))

            ndcg = dcg([labels[x] for x in top]) / dcg(
                sorted(labels.values(), reverse=True)[:k]
            )
        rows.append(
            {
                "query_id": query,
                "judged": len(labels),
                "pool_size": len(candidates),
                "complete": complete,
                "p_at_k": p_at_k,
                "ndcg_at_k": ndcg,
                "relevant_in_pool": relevant,
                "returned": len(top),
            }
        )
    complete = bool(rows) and all(r["complete"] for r in rows)
    ndcgs = [r["ndcg_at_k"] for r in rows if r["ndcg_at_k"] is not None]
    return {
        "k": k,
        "queries": rows,
        "all_queries_fully_judged": complete,
        "p_at_k": sum(r["p_at_k"] for r in rows) / len(rows) if complete else None,
        "ndcg_at_k": sum(ndcgs) / len(ndcgs) if complete and ndcgs else None,
        "ndcg_query_denominator": len(ndcgs) if complete else 0,
        "queries_without_relevant_items": sum(r["relevant_in_pool"] == 0 for r in rows),
        "queries_with_results": fraction(
            sum(r["returned"] > 0 for r in rows), len(rows)
        ),
        "semantic_quality_verified": False,
    }


def execution_metrics(attempts):
    """Reported usage only; missing responses never become zero-cost attempts."""
    usages = [
        r["usage"]
        for r in attempts
        if isinstance(r.get("usage"), dict)
        and all(
            type(r["usage"].get(k)) is int and r["usage"][k] >= 0
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        )
    ]
    durations = [
        r["seconds"] for r in attempts if isinstance(r.get("seconds"), (int, float))
    ]
    return {
        "attempts": len(attempts),
        "http_200": sum(r.get("http_status") == 200 for r in attempts),
        "usage_known_attempts": len(usages),
        "usage_unknown_attempts": len(attempts) - len(usages),
        "reported_prompt_tokens": sum(u["prompt_tokens"] for u in usages)
        if usages
        else None,
        "reported_completion_tokens": sum(u["completion_tokens"] for u in usages)
        if usages
        else None,
        "reported_total_tokens": sum(u["total_tokens"] for u in usages)
        if usages
        else None,
        "http_seconds_sum": sum(durations) if durations else None,
        "http_seconds_median": median(durations) if durations else None,
        "http_seconds_max": max(durations) if durations else None,
        "cost_rub": None,
        "note": "HTTP duration is not product latency; no verified RUB tariff or zero-cost assumption.",
    }
