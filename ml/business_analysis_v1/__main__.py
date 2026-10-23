"""Offline-only CLI: source IDs + recorded analysis/critic responses -> trace."""

import argparse
import json
from pathlib import Path

from ml.company_event_matching_v1.matching import load_profiles, rank, read_events
from ml.news_events_v1.pipeline import read_snapshot, write_json

from .engine import build_context, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--news", type=Path, default=Path("data/news-snapshot/news.jsonl")
    )
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    parser.add_argument("--news-id", required=True)
    parser.add_argument("--company-id", required=True)
    parser.add_argument("--role", required=True)
    parser.add_argument("--responses", type=Path, required=True)
    parser.add_argument("--bank-materials", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    news, _ = read_snapshot(args.news)
    by_id = {n.id: n for n in news}
    events = read_events(args.events, by_id)
    selected = [e for e in events if e.news_id == args.news_id]
    if len(selected) != 1:
        parser.error(
            "select an events file with exactly one event for this publication"
        )
    profiles = {p["company_id"]: p for p in load_profiles(args.profiles)}
    event = selected[0]
    profile = profiles[args.company_id]
    cards = rank(profile, [event], by_id)
    bank = (
        json.loads(args.bank_materials.read_text(encoding="utf-8"))
        if args.bank_materials
        else []
    )
    context = build_context(
        by_id[event.news_id],
        event,
        cards[0] if cards else None,
        profile,
        args.role,
        bank,
    )
    recording = json.loads(args.responses.read_text(encoding="utf-8"))
    if recording["model"] != "google/gemma-4-26b-a4b-it" or recording[
        "prompt_version"
    ] not in ("business-analysis/1", "business-analysis/2", "business-analysis/3"):
        parser.error("recording model/prompt mismatch")
    if recording["context"] != context.model_dump():
        parser.error("recording context mismatch")
    responses = iter(recording["responses"])
    if len(recording["responses"]) not in (1, 2):
        parser.error("one or two recorded responses required")
    trace = run(context, lambda request: next(responses))
    trace["response_origin"] = "offline_replay"
    trace["recorded_origin"] = recording["origin"]
    trace["recorded_prompt_version"] = recording["prompt_version"]
    write_json(args.output, trace)
    print(trace["verification_status"])


if __name__ == "__main__":
    main()
