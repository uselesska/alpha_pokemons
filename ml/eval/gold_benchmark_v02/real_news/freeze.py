"""Freeze unseen regional benchmark news and the existing profile snapshot."""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from ml.night_event_corpus.contracts import News
from ml.semantic_feed_v1.semantic import fingerprint

SOURCES = {"source_verified_summary"}


def lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line]


def frozen_inputs(destination, source_rows, prior, as_of):
    previous_ids = {
        row["benchmark_article_id"] for row in lines(prior / "news_versions.jsonl")
    }
    previous_urls = {row["url"] for row in lines(prior / "news.jsonl")}

    def url_key(url):
        parsed = urlsplit(url)
        return parsed.netloc.lower(), parsed.path.rstrip("/"), parsed.query

    seen = {url_key(url) for url in previous_urls}
    articles, versions = [], []
    for row in sorted(source_rows, key=lambda value: value["article_id"]):
        keys = {url_key(row["url"]), url_key(row["canonical_url"])}
        if row["article_id"] in previous_ids or keys & seen:
            continue
        if row["source_quality"] not in SOURCES:
            raise ValueError("unexpected_source_quality")
        day = row["reference_date"]
        if len(day) == 7:
            day += "-01"
        if datetime.fromisoformat(day).date() > as_of:
            raise ValueError("source_postdates_snapshot")
        provider = "reference_" + fingerprint(row["publisher"])[:10]
        article = News(
            schema_version="news-fulltext/1",
            id=provider + "_" + fingerprint(row["article_id"])[:12],
            source_id=provider,
            url=row["url"],
            title=row["title"],
            body=row["body"],
            published_at=day + "T00:00:00+03:00",
            date_guessed=row["date_basis"] != "publication_date",
            categories=[],
            text_origin="feed_summary",
        ).model_dump()
        if not article["body"].strip():
            raise ValueError("empty_source_summary")
        articles.append(article)
        versions.append(
            {
                "news_id": article["id"],
                "news_version_id": len(articles),
                "benchmark_article_id": row["article_id"],
                "source_quality": row["source_quality"],
                "release_id": row["release_id"],
                "original_input_fingerprint": row["input_fingerprint"],
                "fingerprint": fingerprint(article),
            }
        )
        seen.update(keys)
    if not articles:
        raise ValueError("no_unseen_news")
    destination.mkdir()
    for name in ("company_profiles.jsonl", "profile_versions.jsonl"):
        (destination / name).write_bytes((prior / name).read_bytes())
    for name, records in (("news.jsonl", articles), ("news_versions.jsonl", versions)):
        with (destination / name).open("w", encoding="utf-8") as file:
            for record in records:
                file.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {
        "as_of": as_of.isoformat(),
        "articles": len(articles),
        "excluded_prior_or_duplicate": len(source_rows) - len(articles),
        "releases": sorted({row["release_id"] for row in versions}),
        "profiles": len(lines(destination / "company_profiles.jsonl")),
        "files": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(destination.glob("*.jsonl"))
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    manifest = frozen_inputs(
        args.root / "inputs",
        lines(args.source),
        args.prior,
        datetime.fromisoformat(args.as_of).date(),
    )
    manifest["commit"] = args.commit
    manifest["status"] = "frozen"
    (args.root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
