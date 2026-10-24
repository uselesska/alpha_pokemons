"""Run from repo root: python -m ml.runtime_v1 --help."""

import argparse
import json
import os
from pathlib import Path

from ml.company_event_matching_v1.matching import load_profiles
from ml.news_events_v1.pipeline import read_snapshot
from ml.runtime_v1.store import Store
from ml.runtime_v1.worker import process_one, seed_demo


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument(
        "--init", action="store_true", help="Initialize local SQLite demo schema only"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Seed one real saved publication into SQLite",
    )
    parser.add_argument("--max-jobs", type=int, default=1)
    args = parser.parse_args(argv)
    config = dict(os.environ)
    if args.env_file:
        for line in args.env_file.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or key.strip() not in {
                "DATABASE_URL",
                "ML_PROFILES",
                "ML_EVENTS",
                "ML_COMPANY_IDS",
            }:
                parser.error(
                    "env file supports only DATABASE_URL and ML_PROFILES/ML_EVENTS/ML_COMPANY_IDS"
                )
            config.setdefault(key.strip(), value.strip().strip("\"'"))
    url = config.get("DATABASE_URL")
    if not url or args.max_jobs < 1:
        parser.error("DATABASE_URL and positive --max-jobs required")
    profiles = load_profiles(
        Path(
            config.get(
                "ML_PROFILES", "ml/company_profiles_v1/results/company_profiles.jsonl"
            )
        )
    )
    selected = set(config.get("ML_COMPANY_IDS", "U_102920").split(","))
    if not selected <= {p["company_id"] for p in profiles}:
        parser.error("unknown company ID; no fallback profile is allowed")
    profiles = [p for p in profiles if p["company_id"] in selected]
    events = Path(config.get("ML_EVENTS", "ml/.scratch/runtime-v1/events"))
    store = Store(url)
    try:
        if args.init:
            store.initialize()
        if args.demo:
            if not store.sqlite:
                parser.error("--demo cannot write to PostgreSQL")
            row = json.loads(
                Path("ml/integration_v1/fixtures/events.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()[1]
            )
            publications, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
            news = next(n for n in publications if n.id == row["news_id"])
            events.mkdir(parents=True, exist_ok=True)
            path = events / (news.id + ".jsonl")
            body = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            if path.exists() and path.read_text(encoding="utf-8") != body:
                parser.error("existing saved event differs; refusing overwrite")
            if not path.exists():
                path.write_text(body, encoding="utf-8")
            seed_demo(store, news, 1)
        for _ in range(args.max_jobs):
            result = process_one(store, events, profiles)
            print(json.dumps(result))
            if result["status"] in ("idle", "failed", "retry", "lease_lost"):
                break
        return 1 if result["status"] in ("failed", "retry", "lease_lost") else 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
