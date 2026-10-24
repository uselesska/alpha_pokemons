"""Post-hoc saved-holdout replay after validator-v2 freeze; no live dispatcher."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ml.semantic_feed_v1.reports.ml044.audit import CONTINUATION, read, sha
from ml.semantic_feed_v1.semantic_validation_v2 import (
    REGISTRY_PATH,
    VALIDATOR_SHA256,
    revalidate_trace,
)


def replay():
    manifest = read(CONTINUATION / "holdout/manifest.json")
    pairs = []
    for entry in manifest["results"]:
        trace = read(CONTINUATION / "cache" / f"{entry['cache_key']}.json")
        overlay = revalidate_trace(trace)
        pairs.append({"pair_id": entry["pair_id"], "overlay": overlay})
    return {
        "version": "ml044-posthoc-holdout/1",
        "live_calls": 0,
        "independent_human": False,
        "interpretation": "Post-hoc development diagnostic after v2 freeze. Existing holdout outputs were already observed; this is not a new independent test or a recomputed frozen benchmark score.",
        "validator_code_sha256": VALIDATOR_SHA256,
        "premise_registry_file_sha256": sha(REGISTRY_PATH),
        "before": dict(
            Counter(
                (r["overlay"]["frozen_result"] or {}).get(
                    "decision", "verification_unavailable"
                )
                for r in pairs
            )
        ),
        "after": dict(
            Counter(
                (r["overlay"]["result"] or {}).get(
                    "decision", "verification_unavailable"
                )
                for r in pairs
            )
        ),
        "changed_pairs": [
            r["pair_id"]
            for r in pairs
            if r["overlay"]["frozen_result"] != r["overlay"]["result"]
        ],
        "pairs": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("holdout-posthoc-v2.json"),
    )
    args = parser.parse_args()
    result = replay()
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "pairs"}, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
