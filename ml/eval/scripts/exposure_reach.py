"""How many sample companies a sector named by Light could reach, without any LLM.

For every OKVED division: companies bound by registered activity, by a material
share of customers' or suppliers' payments, and how many of them main's activity
regular expressions never match. This measures reach of the evidence, not relevance.
"""

import argparse
import json
import re
import statistics
from pathlib import Path

from ml.event_impact_v1.exposure import OKVED_DIVISIONS, payment_exposures
from ml.semantic_feed_v1.discovery import SUBJECTS


def reach(profiles, **thresholds):
    families = {**SUBJECTS, "fish": r"\b(?:рыб\w*|fish\w*)"}
    no_family = {
        p["company_id"]
        for p in profiles
        if not any(
            re.search(pattern, p["raw"]["MAINOKVED_NAME"], re.IGNORECASE)
            for pattern in families.values()
        )
    }
    coverage = []
    table = {}
    for p in profiles:
        uid = p["company_id"]
        division = p["raw"]["MAINOKVED_CODE"].strip()[:2]
        if division in OKVED_DIVISIONS:
            table.setdefault(
                division,
                {"own_activity": set(), "customers": set(), "suppliers": set()},
            )
            table[division]["own_activity"].add(uid)
        for side in ("incoming", "outgoing"):
            data = p["derived"]["payments"].get(side) or {}
            total = (data.get("all_observed") or {}).get("amount") or 0
            known = sum(
                r["amount"]
                for r in data.get("candidate_external_sector_exposures") or []
                if r.get("division") in OKVED_DIVISIONS
            )
            if total:
                coverage.append(known / total)
        for e in payment_exposures(p, **thresholds):
            table.setdefault(
                e.division,
                {"own_activity": set(), "customers": set(), "suppliers": set()},
            )
            table[e.division][e.side].add(uid)
    rows = []
    for division, sets in sorted(table.items()):
        union = set().union(*sets.values())
        rows.append(
            {
                "division": division,
                "name": OKVED_DIVISIONS[division],
                **{k: len(v) for k, v in sets.items()},
                "payment_only": len(union - sets["own_activity"]),
                "reachable": len(union),
                "reachable_without_main_activity_family": len(union & no_family),
            }
        )
    with_payment = {
        p["company_id"] for p in profiles if payment_exposures(p, **thresholds)
    }
    return {
        "schema_version": "exposure-reach/1",
        "profiles": len(profiles),
        "profiles_without_main_activity_family": len(no_family),
        "profiles_with_material_payment_exposure": len(with_payment),
        "known_sector_share_of_all_flows": {
            "median": round(statistics.median(coverage), 3),
            "p75": round(sorted(coverage)[int(0.75 * len(coverage))], 3),
            "sides": len(coverage),
        },
        "thresholds": thresholds,
        "divisions": rows,
        "note": "Reach of observed evidence, not relevance; payment units/period unconfirmed.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    parser.add_argument("--min-share", type=float, default=0.2)
    parser.add_argument("--min-counterparties", type=int, default=2)
    args = parser.parse_args()
    profiles = [json.loads(line) for line in args.profiles.read_text().splitlines()]
    print(
        json.dumps(
            reach(
                profiles,
                min_share=args.min_share,
                min_counterparties=args.min_counterparties,
            ),
            ensure_ascii=False,
            indent=1,
        )
    )
