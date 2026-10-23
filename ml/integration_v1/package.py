"""Export source-verified candidates with honest Insight compatibility diagnostics."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from pydantic import ValidationError
from radar_ai.schemas import Insight
from radar_ai.schemas.export import build

from ml.company_event_matching_v1.matching import load_profiles, rank, read_events
from ml.news_events_v1.pipeline import baseline, read_snapshot, write_json

ROOT = Path(__file__).resolve().parents[2]
NEWS = ROOT / "data/news-snapshot/news.jsonl"
PROFILES = ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
SCHEMA = ROOT / "contracts/schemas/insight.schema.json"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def export_package(candidates_path: Path, events_path: Path):
    """Verify exact reproducibility before handing data to a backend."""
    if build(Insight) != json.loads(SCHEMA.read_text(encoding="utf-8")):
        raise ValueError("Insight model and committed JSON Schema differ")
    news, _ = read_snapshot(NEWS)
    by_id = {n.id: n for n in news}
    profiles = {p["company_id"]: p for p in load_profiles(PROFILES)}
    events = read_events(events_path, by_id)
    saved_ids = {e.news_id for e in events}
    events += [baseline(n) for n in news if n.id not in saved_ids]
    cards = [
        json.loads(s) for s in candidates_path.read_text(encoding="utf-8").splitlines()
    ]
    expected = {}
    for uid in sorted({c["company_id"] for c in cards}):
        for card in rank(profiles[uid], events, by_id):
            expected[(uid, card["event_id"])] = card
    seen, checks = set(), []
    for card in cards:
        key = (card["company_id"], card["event_id"])
        if key in seen or expected.get(key) != card:
            raise ValueError("duplicate or non-reproducible candidate: " + str(key))
        seen.add(key)
        try:
            Insight.model_validate(card)
        except ValidationError as error:
            checks.append(
                {
                    "company_id": key[0],
                    "event_id": key[1],
                    "insight_valid": False,
                    "missing_required": sorted(
                        {
                            str(e["loc"][0])
                            for e in error.errors()
                            if e["type"] == "missing"
                        }
                    ),
                    "errors": [
                        {"path": list(e["loc"]), "type": e["type"]}
                        for e in error.errors()
                    ],
                }
            )
        else:
            raise ValueError(
                "unexpected Insight compatibility; review adapter decision"
            )
    return {
        "manifest": {
            "schema_version": "ml-integration-package/1",
            "news_count": len(news),
            "profile_count": len(profiles),
            "candidate_count": len(cards),
            "publishable_insights": 0,
            "provenance_counts": dict(Counter(c["provenance"] for c in cards)),
            "company_ids": sorted({c["company_id"] for c in cards}),
            "source_sha256": {
                "news": digest(NEWS),
                "profiles": digest(PROFILES),
                "insight_schema": digest(SCHEMA),
                "candidates": digest(candidates_path),
                "events": digest(events_path),
            },
            "source_hash_policy": "SHA256 of UTF-8 text bytes with CRLF normalized to LF",
            "verification_status": "review_required",
            "not_for": [
                "mockdata.Load insights/",
                "published insights.card",
                "AnalysisResult.insight",
            ],
            "cluster_policy": "publication IDs only; this snapshot has no Go cluster map",
        },
        "candidates": cards,
        "compatibility": checks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "ml/.scratch") or output.exists():
        parser.error("output must be a new directory within ml/.scratch")
    result = export_package(args.candidates, args.events)
    output.mkdir(parents=True)
    write_json(output / "package.json", result)
    (output / "candidates.jsonl").write_text(
        "".join(
            json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n"
            for c in result["candidates"]
        ),
        encoding="utf-8",
    )
    print(json.dumps(result["manifest"], ensure_ascii=False))


if __name__ == "__main__":
    main()
