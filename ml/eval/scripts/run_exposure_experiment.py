"""One authorized run: Light format/4 -> sector binding -> paired Semantic A/B.

Hard ceilings: at most 10 Light requests and 16 Semantic requests (26 in total),
or with --reuse-light no Light requests at all (saved responses are re-validated),
no retries, unknown prices explicitly accepted by the user. Steps stop early when
there is nothing to compare: no A/B requests are sent without bound pairs.
Outputs land in one new private directory; nothing is written to a database.
"""

import argparse
import json
from pathlib import Path

from ml.eval.scripts import run_light_pilot, semantic_light_ab
from ml.eval.scripts.run_light_pilot import save

LIGHT_LIMIT = 10
AB_PAIRS_LIMIT = 8


def revalidate(saved, inputs, output):
    """Re-check saved live Light responses with the current validator; no requests.

    The request (prompt, schema, key) must be the one that was sent; only the
    server-side checks may differ. Original attempts are left untouched.
    """
    from ml.event_impact_v1.contracts import CorpusEvent
    from ml.event_impact_v1.light.engine import validate_response
    from ml.event_impact_v1.light.gateway import provider_content
    from ml.event_impact_v1.light.journal import LightBlocked

    events = {
        e["event_id"]: CorpusEvent.model_validate(e)
        for e in json.loads(inputs.read_text())
    }
    results, notes = [], []
    for path in sorted(saved.glob("attempt-*.json")):
        attempt = json.loads(path.read_text())
        if "response" not in attempt:
            notes.append({"attempt": path.name, "status": "no_response"})
            continue
        request = attempt["request"]
        try:
            light = validate_response(
                events[attempt["event_id"]],
                request,
                provider_content(attempt["response"]),
                receipt_ref="live:" + request["request_key"],
            )
        except LightBlocked as exc:
            notes.append({"attempt": path.name, "status": str(exc)})
            continue
        results.append(light.model_dump())
        notes.append(
            {
                "attempt": path.name,
                "status": light.status,
                "kept": len(light.hypotheses),
                "rejected": [r["reason"] for r in light.rejected],
            }
        )
    output.mkdir(mode=0o700, exist_ok=False)
    save(output / "light-results.json", results)
    save(output / "revalidation.json", {"source": str(saved), "attempts": notes})
    return output / "light-results.json"


def main(args, *, transport=None):
    output = args.output
    output.mkdir(mode=0o700, exist_ok=False)
    events = json.loads(args.inputs.read_text())
    if len(events) > LIGHT_LIMIT:
        raise ValueError("more_events_than_authorized")
    if getattr(args, "reuse_light", None):
        results = revalidate(args.reuse_light, args.inputs, output / "light")
    else:
        version = getattr(args, "prompt_version", None) or "event-impact-light/4"
        portfolio = None
        if version == "event-impact-light/5":
            from ml.event_impact_v1.exposure import portfolio_activities

            portfolio = portfolio_activities(
                [json.loads(line) for line in args.profiles.read_text().splitlines()]
            )
        run_light_pilot.run(
            args.inputs,
            output / "light",
            args.key_file,
            args.authorization,
            prompt_version=version,
            max_events=LIGHT_LIMIT,
            transport=transport,
            portfolio=portfolio,
            max_tokens=8192 if portfolio is not None else 4096,
        )
        results = output / "light" / "light-results.json"
    if not results.exists():
        save(output / "summary.json", {"stopped": "no_light_results"})
        return
    strata = getattr(args, "strata", None) or (4, 2, 2)
    manifest = semantic_light_ab.prepare_exposure(
        args.inputs,
        results,
        args.profiles,
        args.database,
        output / "ab-manifest.private.json",
        additions=strata[0],
        enrichments=strata[1],
        controls=strata[2],
    )
    bound = [c for c in manifest["cases"] if c["selection_kind"] != "unbound_control"]
    if not bound:
        save(
            output / "summary.json",
            {
                "stopped": "no_bound_pairs",
                "expansion": manifest["selection"]["expansion"],
            },
        )
        return
    if manifest["planned_pairs"] > AB_PAIRS_LIMIT:
        raise ValueError("more_pairs_than_authorized")
    semantic_light_ab.run(
        manifest,
        output / "ab",
        args.key_file,
        args.authorization,
        transport=transport,
    )
    save(
        output / "summary.json",
        {
            "light": json.loads(
                (
                    output
                    / "light"
                    / ("revalidation.json" if args.reuse_light else "summary.json")
                ).read_text()
            ),
            "expansion": manifest["selection"]["expansion"],
            "ab": json.loads((output / "ab" / "summary.json").read_text()),
            "independent_quality_verified": False,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--allow-unknown-price", action="store_true", required=True)
    parser.add_argument(
        "--prompt-version",
        choices=["event-impact-light/4", "event-impact-light/5"],
        default="event-impact-light/4",
    )
    parser.add_argument(
        "--strata",
        type=int,
        nargs=3,
        metavar=("ADDITIONS", "ENRICHMENTS", "CONTROLS"),
        help="A/B pairs per stratum; total pairs x2 Semantic requests (max 8 pairs)",
    )
    parser.add_argument(
        "--reuse-light",
        type=Path,
        help="Saved Light attempts to re-validate instead of new Light requests",
    )
    parser.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path("ml/.scratch/ml063a-event-corpus/corpus.sqlite3"),
    )
    main(parser.parse_args())
