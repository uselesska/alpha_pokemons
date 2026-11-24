"""One authorized run: Light format/4 -> sector binding -> paired Semantic A/B.

Hard ceilings: at most 10 Light requests and 16 Semantic requests (26 in total),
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


def main(args, *, transport=None):
    output = args.output
    output.mkdir(mode=0o700, exist_ok=False)
    events = json.loads(args.inputs.read_text())
    if len(events) > LIGHT_LIMIT:
        raise ValueError("more_events_than_authorized")
    run_light_pilot.run(
        args.inputs,
        output / "light",
        args.key_file,
        args.authorization,
        prompt_version="event-impact-light/4",
        max_events=LIGHT_LIMIT,
        transport=transport,
    )
    results = output / "light" / "light-results.json"
    if not results.exists():
        save(output / "summary.json", {"stopped": "no_light_results"})
        return
    manifest = semantic_light_ab.prepare_exposure(
        args.inputs,
        results,
        args.profiles,
        args.database,
        output / "ab-manifest.private.json",
        additions=4,
        enrichments=2,
        controls=2,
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
            "light": json.loads((output / "light" / "summary.json").read_text()),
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
