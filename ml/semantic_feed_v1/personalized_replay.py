"""Materialize NEW Inspector runs from saved high responses, without paid calls.

Original runs, cache entries, source corpus and historical reports are untouched.
Missing exact cache contexts remain explicitly unverified research candidates.
"""

import argparse
import json
from pathlib import Path

from ml.news_events_v1.contracts import NewsEvent
from ml.news_events_v1.pipeline import write_json
from ml.workflow_inspector_v1.pipeline import Pipeline

from .personalized import VERSIONS, compose_feed
from .semantic import build_context
from .semantic_validation_v2 import revalidate_trace
from .service import STORAGE, SemanticService

EXPERIMENT = STORAGE / "continuation-20261024"
DEFAULT_OUTPUT = STORAGE.parent / "ml044/personalized-feed-replay.json"


def materialize(pipeline, *, experiment=EXPERIMENT, storage=STORAGE):
    service = SemanticService(pipeline, storage)
    manifest = json.loads(
        (Path(experiment) / "development-high/manifest.json").read_text(
            encoding="utf-8"
        )
    )
    selected_keys = {row["cache_key"] for row in manifest["results"]}
    traces = {}
    for path in sorted((Path(experiment) / "cache").glob("*.json")):
        trace = json.loads(path.read_text(encoding="utf-8"))
        if trace["cache_key"] not in selected_keys:
            continue
        revalidate_trace(trace)  # Integrity guard, even for an economic rejection.
        pair_id = trace["context"]["pair_id"]
        if pair_id in traces and traces[pair_id]["cache_key"] != trace["cache_key"]:
            raise ValueError(
                "multiple high contexts for same pair: select experiment explicitly"
            )
        traces[pair_id] = trace
    if len(traces) != len(selected_keys):
        raise ValueError(
            "development-high saved traces incomplete; no inference fallback"
        )
    if not traces:
        raise ValueError("saved high traces unavailable; no inference fallback")
    adjudications = json.loads(
        Path(__file__)
        .with_name("reports")
        .joinpath("continuation/adjudications.json")
        .read_text(encoding="utf-8")
    )["reviews"]
    overlays = {r["cache_key"]: r for r in adjudications}
    summaries = []
    # Show controls even if empty; also include companies with supported recovery.
    companies = sorted(
        {"U_27148", "U_19717", "U_111822"}
        | {t["context"]["company_id"] for t in traces.values()}
    )
    for uid in companies:
        run = service.discovery("snapshot-glm", uid)
        discovered_ids = {p["pair_id"] for p in run["pairs"]}
        supplemental = []
        for trace in traces.values():
            context = trace["context"]
            if context["company_id"] != uid:
                continue
            # The frozen experiment deliberately includes negative strata outside
            # Discovery. Keep them inspectable without relabeling them discovery hits.
            news_id, pair_id = context["news_id"], context["pair_id"]
            expected_context = build_context(
                pipeline.profiles[uid],
                NewsEvent.model_validate(run["events"][news_id]),
                pipeline.source.by_id[news_id],
                context["discovery"],
            )
            if expected_context != context:
                raise ValueError(
                    "saved source/profile/discovery context changed; do not reuse trace"
                )
            if pair_id not in discovered_ids:
                supplemental.append(pair_id)
                run["pairs"].append(
                    {
                        **context["discovery"],
                        "event_type": context["event_type"],
                        "selection_origin": "frozen_development_negative_stratum_not_discovery_hit",
                    }
                )
            run["reviews"][pair_id] = {**trace, "cache_hit": True}
            if trace["cache_key"] in overlays:
                run["reviews"][pair_id]["ai_review"] = overlays[trace["cache_key"]]
        count = len(run["reviews"])
        run["progress"] = {"total": count, "completed": count, "cache_hits": count}
        run["experiment"] = {
            "version": "ml044-offline-personalized/1",
            "new_inference_attempts": 0,
            "source": str(experiment),
            "phase": "development-high only; saved holdout excluded",
            "supplemental_frozen_pairs_outside_discovery": supplemental,
            "independent_human": False,
        }
        # Preserve the original meaning of legacy run.feed; new layers are computed on read.
        from .service import feed_cards

        run["feed"] = feed_cards(run)
        service.save(run)
        views = {v: compose_feed(run, role="cfo", version=v) for v in VERSIONS}
        roles = {
            role: compose_feed(run, role=role)
            for role in ("ceo", "cfo", "treasurer", "operations")
        }
        if len({view["applicability_fingerprint"] for view in roles.values()}) != 1:
            raise ValueError("role changed semantic applicability")
        summaries.append(
            {
                "company_id": uid,
                "run_id": run["run_id"],
                "replayed_high_traces": count,
                "supplemental_frozen_pairs_outside_discovery": supplemental,
                "layers": {
                    v: {"counts": f["counts"], "economic_topics": f["economic_topics"]}
                    for v, f in views.items()
                },
                "role_questions": {
                    role: [
                        c["management_questions"]
                        for c in view["tiers"]["supported_relevance"]
                    ]
                    for role, view in roles.items()
                },
                "supported_cards_v2": roles["cfo"]["tiers"]["supported_relevance"],
                "empty_reason": roles["cfo"]["empty_reason"],
            }
        )
    return {
        "version": "ml044-offline-personalized/1",
        "new_inference_attempts": 0,
        "independent_human": False,
        "companies": summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = materialize(Pipeline())
    write_json(args.output, result)
    print(
        json.dumps(
            {
                "report": str(args.output),
                "companies": [
                    {
                        "company_id": c["company_id"],
                        "run_id": c["run_id"],
                        "supported_v2": c["layers"]["validated-v2"]["counts"][
                            "supported_relevance"
                        ],
                    }
                    for c in result["companies"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
