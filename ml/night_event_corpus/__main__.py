"""Inspect a full-text news snapshot without calling the live pipeline."""

import argparse
import csv
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from ml.fulltext_recommendations.contracts import News

from .routing import ROUTING_VERSION, assess_publication

SCHEMA_VERSION = "night-corpus-intake/1"
CSV_FIELDS = {
    "id",
    "source_id",
    "url",
    "title",
    "body",
    "published_at",
    "date_guessed",
    "text_origin",
}


def parse_news(row):
    guessed = row["date_guessed"].lower()
    if guessed not in {"true", "false"}:
        raise ValueError("invalid_date_guessed")

    categories = row.get("categories") or ""
    try:
        categories = json.loads(categories) if categories else []
    except json.JSONDecodeError:
        categories = [part for part in categories.split("|") if part]

    return News(
        schema_version="news-fulltext/1",
        id=row["id"],
        source_id=row["source_id"],
        url=row["url"],
        title=row["title"],
        body=row["body"],
        published_at=row["published_at"],
        date_guessed=guessed == "true",
        categories=[] if categories is None else categories,
        text_origin=row["text_origin"] or "unknown",
        fetch_error=row.get("fetch_error") or "",
        lang=row.get("lang") or "ru",
        author=row.get("author") or "",
    )


def inspect_record(number, row):
    record = {"record": number, "route": "invalid"}
    if None in row or None in row.values():
        return dict(record, reasons=["invalid_csv_columns"])
    try:
        news = parse_news(row)
    except ValidationError:
        return dict(record, reasons=["invalid_news_payload"])
    except ValueError:
        return dict(record, reasons=["invalid_date_guessed"])

    decision = assess_publication(news)
    return dict(
        record,
        news_id=news.id,
        source_version=decision.source_version,
        route=decision.route,
        reasons=decision.reasons,
    )


def inspect_snapshot(path):
    counts = dict.fromkeys(("invalid", "quality_hold", "extract", "light_screen"), 0)
    records = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if not CSV_FIELDS.issubset(headers) or len(headers) != len(set(headers)):
            raise ValueError("invalid_csv_header")
        for number, row in enumerate(reader, 1):
            record = inspect_record(number, row)
            records.append(record)
            counts[record["route"]] += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "routing_version": ROUTING_VERSION,
        "counts": counts,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    # Full articles often exceed the standard CSV field limit.
    csv.field_size_limit(16 * 1024 * 1024)
    try:
        report = inspect_snapshot(args.snapshot)
    except UnicodeError:
        parser.exit(2, "invalid_csv_encoding\n")
    except csv.Error:
        parser.exit(2, "invalid_csv_structure\n")
    except OSError:
        parser.exit(2, "snapshot_unreadable\n")
    except ValueError as exc:
        if str(exc) != "invalid_csv_header":
            raise
        parser.exit(2, "invalid_csv_header\n")

    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
