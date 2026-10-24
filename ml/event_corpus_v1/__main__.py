"""Offline by default. Explicit --live resumes missing records, never retries failures."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from ml.news_events_v1.pipeline import read_snapshot

from .corpus import (
    ROOT,
    Corpus,
    Gateway,
    batch,
    configuration,
    recover_saved,
    saved_responses,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--model", default="google/gemma-4-26b-a4b-it")
    parser.add_argument(
        "--prompt", choices=("extract/2", "extract/3"), default="extract/3"
    )
    parser.add_argument("--revision", default="1")
    parser.add_argument("--reasoning-effort", choices=("low",))
    parser.add_argument("--portable-numbers", action="store_true")
    parser.add_argument(
        "--max-tokens", type=int, choices=(2000, 4000, 8000), default=2000
    )
    parser.add_argument("--reprocess-reason")
    parser.add_argument("--ids", type=Path, help="Frozen JSON object with news_ids")
    parser.add_argument("--import-saved", action="store_true")
    parser.add_argument("--recover-saved", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.revision != "1" and not args.reprocess_reason:
        parser.error("explicit reprocessing requires --reprocess-reason")
    news, _ = read_snapshot(ROOT / "data/news-snapshot/news.jsonl")
    if args.ids:
        ids = json.loads(args.ids.read_text(encoding="utf-8"))["news_ids"]
        by_id = {n.id: n for n in news}
        if len(ids) != len(set(ids)) or any(i not in by_id for i in ids):
            parser.error("unique snapshot IDs required")
        news = [by_id[i] for i in ids]
    corpus = Corpus(
        args.name,
        configuration(
            args.model,
            args.prompt,
            args.revision,
            args.reasoning_effort,
            args.portable_numbers,
            args.max_tokens,
        ),
    )
    recordings = (
        saved_responses(ROOT / "ml/.scratch/ml-quality-research")
        if args.import_saved
        else None
    )
    if args.recover_saved:
        if (
            not args.import_saved
            or not args.reprocess_reason
            or args.live
            or args.dry_run
        ):
            parser.error(
                "offline recovery requires --import-saved --reprocess-reason, without --live/--dry-run"
            )
        print(
            json.dumps(
                {
                    "recovered": recover_saved(
                        corpus, news, recordings, args.reprocess_reason
                    )
                }
            ),
            flush=True,
        )
    plan = batch(corpus, news, recordings=recordings, dry_run=True)
    print(json.dumps({"plan": plan}, ensure_ascii=False), flush=True)
    if args.dry_run:
        return
    missing = plan["total"] - plan["cache_hits"] - plan["saved_response_hits"]
    with Gateway() if args.live and missing else nullcontext() as gateway:
        result = batch(
            corpus,
            news,
            recordings=recordings,
            gateway=gateway,
            reason=args.reprocess_reason,
        )
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
