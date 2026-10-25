"""No PostgreSQL: append CSV, shortlist, run live or replay exact paid requests."""

import argparse
import json
import threading
import time
from collections import Counter
from pathlib import Path

from ml.semantic_feed_v1.semantic import fingerprint, write_new

from . import (
    BANK_PIPELINE_VERSION,
    PIPELINE_VERSION,
    PREPARED_PIPELINE_VERSION,
    discover,
    run,
)
from .contracts import Input, News
from .inference import ROOT, STORAGE, Inference
from .store import import_csv, publications


class LocalContext:
    def __init__(self, seconds):
        self.deadline = time.monotonic() + seconds
        self.cancelled = threading.Event()

    @property
    def remaining_seconds(self):
        return max(0, self.deadline - time.monotonic())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--news-dir", type=Path, default=ROOT / ".scratch/live-news")
    parser.add_argument("--import-csv", type=Path)
    parser.add_argument("--company")
    parser.add_argument(
        "--role",
        choices=["ceo", "cfo", "treasurer", "chief_accountant", "owner"],
        default="cfo",
    )
    parser.add_argument("--news-id", action="append", default=[])
    parser.add_argument(
        "--news-version-id",
        type=int,
        help="Replay a pinned immutable version; requires one --news-id",
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--bank-research",
        action="store_true",
        help="Use locally reviewed historical Alfa excerpts",
    )
    parser.add_argument("--list", action="store_true")
    parser.add_argument(
        "--pipeline-version",
        choices=[PIPELINE_VERSION, BANK_PIPELINE_VERSION, PREPARED_PIPELINE_VERSION],
    )
    parser.add_argument("--seconds", type=float, default=900)
    args = parser.parse_args()
    if args.news_version_id is not None and (
        args.news_version_id < 1 or len(args.news_id) != 1
    ):
        parser.error(
            "--news-version-id requires a positive version and exactly one --news-id"
        )
    pipeline_version = args.pipeline_version or (
        BANK_PIPELINE_VERSION if args.bank_research else PIPELINE_VERSION
    )
    if args.import_csv:
        print(
            json.dumps(import_csv(args.import_csv, args.news_dir), ensure_ascii=False)
        )
    if not args.company:
        if args.import_csv:
            return
        parser.error("--company is required for analysis")
    profiles = [
        json.loads(line)
        for line in (ROOT / "company_profiles_v1/results/company_profiles.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    profile = next((p for p in profiles if p["company_id"] == args.company), None)
    if profile is None:
        parser.error("unknown company")
    totals = Counter()
    rows = publications(args.news_dir, version_id=args.news_version_id)
    if args.news_version_id is not None and (
        not rows or rows[0]["news"]["id"] != args.news_id[0]
    ):
        parser.error("news version does not match requested news ID")
    for row in rows:
        news = News.model_validate(row["news"])
        reasons = discover(
            profile,
            news,
            version="fulltext-discovery/2"
            if pipeline_version == PREPARED_PIPELINE_VERSION
            else "fulltext-discovery/1",
        )
        if args.news_id and news.id not in args.news_id:
            continue
        if not args.news_id and not reasons:
            continue
        if args.list:
            print(
                json.dumps(
                    {
                        "news_id": news.id,
                        "title": news.title,
                        "body_chars": len(news.body),
                        "reasons": reasons,
                    },
                    ensure_ascii=False,
                )
            )
            continue
        item = Input(
            schema_version="recommendation-input/1",
            job_id=1,
            company_id=args.company,
            role=args.role,
            pipeline_version=pipeline_version,
            news_input_version_id=row["version_id"],
            company_profile_version_id=1,
            profile_schema_version=profile["schema_version"],
            company_profile=profile,
            news=news,
        )
        inference = Inference(LocalContext(args.seconds), live=args.live)
        try:
            output, trace = run(item, inference)
            trace["cli_profile_version"] = fingerprint(profile)
            trace_path = STORAGE / "traces" / (fingerprint(trace) + ".json")
            if not trace_path.exists():
                write_new(trace_path, trace)
            totals[output["outcome"]] += 1
            print(
                json.dumps(
                    {
                        "news_id": news.id,
                        "outcome": output["outcome"],
                        "trace": str(trace_path),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        except (ValueError, KeyError, TypeError, OSError) as exc:
            totals["insufficient_data"] += 1
            # Only known internal codes; provider errors and validation messages stay private.
            code = (
                str(exc)
                if type(exc) is ValueError and str(exc).replace("_", "").isalnum()
                else "processing_failed"
            )
            print(
                json.dumps(
                    {"news_id": news.id, "outcome": "insufficient_data", "reason": code}
                ),
                flush=True,
            )
            if inference.runner and inference.runner.stopped:
                break
        finally:
            inference.close()
    print(json.dumps({"summary": dict(totals)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
