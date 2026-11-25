"""Build a private, offline ranking cohort from saved full-text candidate traces."""

import argparse
import json
import sqlite3
from collections import Counter
from datetime import UTC, date, datetime, time
from pathlib import Path

from ml.fulltext_recommendations.contracts import Input, News
from ml.mvp_integration.presentation import present
from ml.mvp_integration.scoring import ratings_for
from ml.semantic_feed_v1.semantic import fingerprint

CANDIDATE_SNAPSHOT = "feed-ranking-candidates/1"


def traces(directories):
    paths = sorted(
        {path for directory in directories for path in directory.glob("*.json")}
    )
    for path in paths:
        try:
            trace = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if (
            isinstance(trace, dict)
            and trace.get("schema_version") == "fulltext-trace/1"
        ):
            output = trace.get("output")
            if isinstance(output, dict) and isinstance(
                candidate := output.get("candidate"), dict
            ):
                yield trace, candidate


def replay(directories, news_db, profiles_file, *, as_of):
    entries = list(traces(directories))
    source_ids = {candidate["news_id"] for _, candidate in entries}
    profiles = {
        profile["company_id"]: profile
        for profile in map(
            json.loads, profiles_file.read_text(encoding="utf-8").splitlines()
        )
    }
    news_by_version = {}
    with sqlite3.connect(news_db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        for news_id, raw in conn.execute("SELECT news_id, news FROM versions"):
            if news_id in source_ids:
                news = News.model_validate_json(raw)
                news_by_version[news_id, fingerprint(news.model_dump())] = news

    created_at = datetime.combine(as_of, time.min, UTC)
    rows = {}
    exclusions = Counter()
    for trace, candidate in entries:
        company, role, news_id = (
            candidate[key] for key in ("company_id", "role", "news_id")
        )
        key = company, role, news_id
        if key in rows:
            continue
        try:
            payload = candidate["ml_payload"]
            versions = trace["input_versions"]
            profile = profiles[company]
            news = news_by_version[news_id, payload["source_version"]]
            if datetime.fromisoformat(news.published_at).astimezone(UTC).date() > as_of:
                exclusions["source_after_evaluation_day"] += 1
                continue
            item = Input(
                schema_version="recommendation-input/1",
                job_id=1,
                company_id=company,
                role=role,
                pipeline_version=trace["pipeline_version"],
                news_input_version_id=versions["news_input_version_id"],
                company_profile_version_id=versions.get(
                    "company_profile_version_id", 1
                ),
                profile_schema_version=versions.get(
                    "profile_schema_version", profile["schema_version"]
                ),
                news=news,
                company_profile=profile,
            )
            if (
                fingerprint(item.model_dump(exclude={"job_id"}))
                != payload["input_fingerprint"]
            ):
                exclusions["input_fingerprint_mismatch"] += 1
                continue
            ratings = ratings_for(candidate, item)
            card = present(candidate, item, ratings=ratings, created_at=created_at)
        except KeyError:
            exclusions["missing_saved_input"] += 1
            continue
        except (TypeError, ValueError):
            exclusions["invalid_saved_candidate"] += 1
            continue
        rows[key] = {
            "id": card["id"],
            "company_id": company,
            "role": role,
            "card": card,
            "status": "candidate",
            "event_published_at": card["event"]["published_at"],
            "rank_score": card["ranking"]["score"],
        }

    return {
        "schema_version": CANDIDATE_SNAPSHOT,
        "source_cutoff_utc": as_of.isoformat(),
        "replay_exclusions": dict(exclusions),
        "items": [{"insight": rows[key]} for key in sorted(rows)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--news-db", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("trace_dirs", type=Path, nargs="+")
    args = parser.parse_args()
    result = replay(args.trace_dirs, args.news_db, args.profiles, as_of=args.as_of)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
