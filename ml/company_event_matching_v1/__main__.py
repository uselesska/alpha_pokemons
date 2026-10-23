"""Run from repository root: python -m ml.company_event_matching_v1 --help."""

import argparse
import json
from pathlib import Path

from ml.news_events_v1.pipeline import baseline, read_snapshot, write_json

from .matching import load_profiles, rank, read_events


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company-id", action="append", required=True)
    parser.add_argument(
        "--news", type=Path, default=Path("data/news-snapshot/news.jsonl")
    )
    parser.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    parser.add_argument(
        "--events", type=Path, help="NewsEvent or news_annotations JSONL"
    )
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Explicit offline fallback for publications without saved events",
    )
    parser.add_argument(
        "--clusters",
        type=Path,
        help="JSON object mapping news_id to existing Go cluster ID",
    )
    parser.add_argument("--output", type=Path, default=Path("ml/.scratch/ne07/demo"))
    args = parser.parse_args(argv)
    scratch = Path("ml/.scratch").resolve()
    output = args.output.resolve()
    if not output.is_relative_to(scratch) or output == scratch:
        parser.error("output must be a new directory inside ml/.scratch")
    if output.exists():
        parser.error(
            "output already exists; choose a new directory to preserve results"
        )
    if not args.events and not args.baseline:
        parser.error("provide --events or explicitly enable --baseline")
    news, duplicates = read_snapshot(args.news)
    by_id = {n.id: n for n in news}
    profiles = {p["company_id"]: p for p in load_profiles(args.profiles)}
    unknown = set(args.company_id) - profiles.keys()
    if unknown:
        parser.error("unknown company IDs: " + ", ".join(sorted(unknown)))
    events = read_events(args.events, by_id) if args.events else []
    saved_ids = {e.news_id for e in events}
    if args.baseline:
        events.extend(baseline(n) for n in news if n.id not in saved_ids)
    clusters = (
        json.loads(args.clusters.read_text(encoding="utf-8")) if args.clusters else {}
    )
    if not isinstance(clusters, dict) or any(
        k not in by_id or not isinstance(v, str) or not v.strip()
        for k, v in clusters.items()
    ):
        parser.error("clusters must map known news IDs to nonempty strings")
    cards = [
        c
        for uid in sorted(set(args.company_id))
        for c in rank(profiles[uid], events, by_id, clusters)
    ]
    output.mkdir(parents=True)
    (output / "candidates.jsonl").write_text(
        "".join(
            json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n" for c in cards
        ),
        encoding="utf-8",
    )
    metrics = {
        "news": len(news),
        "profiles": len(profiles),
        "selected_companies": len(set(args.company_id)),
        "events": len(events),
        "snapshot_duplicates": duplicates,
        "candidates": len(cards),
        "saved_extraction_cards": sum(
            c["provenance"] == "saved_extraction" for c in cards
        ),
        "baseline_cards": sum(c["provenance"] == "offline_baseline" for c in cards),
        "confirmed_insights": 0,
    }
    write_json(output / "metrics.json", metrics)
    lines = [
        "# Offline Insight Candidates",
        "",
        json.dumps(metrics),
        "",
        "All candidates require review. Score is relative relevance, not probability.",
        "",
    ]
    for card in cards:
        lines.extend(
            [
                f"## {card['company_id']} / {card['news_id']}",
                "",
                card["title"],
                "",
                f"Score: {card['score']}; {card['provenance']}; review_required",
                "",
                card["explanation"],
                "",
                card["hypothesis"],
                "",
                f"Source: {card['sources'][0]['url']}",
                "",
                "Evidence: " + "; ".join(f["quote"] for f in card["facts"]),
                "",
            ]
        )
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
