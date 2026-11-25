"""Metrics for a frozen, independently judged ranking pool."""

import math


def fraction(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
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
