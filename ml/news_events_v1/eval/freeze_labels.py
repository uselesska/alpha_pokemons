"""Materialize author decisions from fixed snapshot positions; never call a model."""

import hashlib
from pathlib import Path

from ..pipeline import read_snapshot, write_json

# Decisions made from reading publication titles/leads, independently of baseline output.
LABELS = [
    (0, "inflation", "occurred"),
    (1, "corporate", "occurred"),
    (2, "regulation", "opinion"),
    (4, "other", "forecast"),
    (5, "other", "occurred"),
    (6, "regulation", "announced"),
    (8, "key_rate", "announced"),
    (9, "inflation", "opinion"),
    (14, "consumer_demand", "forecast"),
    (15, "inflation", "occurred"),
    (18, "regulation", "proposed"),
    (20, "other", "opinion"),
    (22, "other", "proposed"),
    (23, "regulation", "proposed"),
    (26, "regulation", "proposed"),
    (31, "other", "forecast"),
    (33, "labour_market", "announced"),
    (35, "inflation", "forecast"),
    (37, "regulation", "occurred"),
    (40, "unknown", "uncertain"),
    (41, "other", "proposed"),
    (43, "regulation", "forecast"),
    (44, "other", "forecast"),
    (45, "labour_market", "forecast"),
    (48, "other", "announced"),
    (50, "regulation", "occurred"),
    (81, "regulation", "proposed"),
    (98, "regulation", "forecast"),
    (113, "currency", "announced"),
    (130, "currency", "forecast"),
    (137, "other", "announced"),
    (143, "regulation", "occurred"),
    (250, "commodity_prices", "occurred"),
    (300, "unknown", "uncertain"),
    (350, "other", "occurred"),
    (400, "regulation", "announced"),
    (450, "other", "opinion"),
    (550, "other", "occurred"),
    (650, "other", "announced"),
    (700, "key_rate", "occurred"),
]


def freeze(snapshot: Path, output: Path):
    if output.exists():
        raise ValueError("refusing to overwrite frozen labels")
    rows, _ = read_snapshot(snapshot)
    examples = []
    for position, (index, category, assertion) in enumerate(LABELS):
        news = rows[index]
        # Question headlines require using the factual/qualified lead, when present.
        field = "lead" if index in (2, 22, 43, 44, 130) else "title"
        answerable = category != "unknown"
        examples.append(
            {
                "news": news.model_dump(),
                "split": "development" if position < 25 else "control",
                "expected": {
                    "event_types": [category],
                    "assertion_statuses": [assertion],
                    "answerable": answerable,
                    "facts": [{"field": field, "quote": getattr(news, field)}]
                    if answerable
                    else [],
                },
                "provenance": "author_labeled",
                "review": "self_reviewed",
                "note": "Label describes reported assertion, not independently verified truth.",
            }
        )
    write_json(
        output,
        {
            "schema_version": "news-event-eval/1",
            "snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
            "labeling": "author_labeled; self_reviewed; frozen before extractor evaluation",
            "examples": examples,
        },
    )


if __name__ == "__main__":
    freeze(
        Path("data/news-snapshot/news.jsonl"),
        Path("ml/news_events_v1/eval/labels.json"),
    )
