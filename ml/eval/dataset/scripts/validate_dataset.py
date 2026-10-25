#!/usr/bin/env python3
"""Validate local eval references and labels; read the event corpus in SQLite read-only mode."""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = HERE.parents[2] / "ml" / ".scratch" / "ml063a-event-corpus" / "corpus.sqlite3"
ALLOWED_IMPACTS = {"risk", "opportunity", "monitor", "none"}
ALLOWED_MODALITIES = {"occurred", "announced", "proposed", "forecast", "opinion", "uncertain"}


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args()
    news = read_jsonl(HERE / "news.jsonl")
    labels = read_jsonl(HERE / "labels.jsonl")
    clients_doc = json.loads((HERE / "demo_clients.json").read_text(encoding="utf-8"))
    clients = clients_doc["clients"]
    assert clients_doc["fixture_status"].startswith("synthetic only")
    assert len(news) == 64 and len({x["news_id"] for x in news}) == 64
    assert len(clients) == 4 and all(c["synthetic"] and c["source_company_id"] is None for c in clients)
    assert len(labels) == 256
    news_ids = {x["news_id"] for x in news}
    client_ids = {c["id"] for c in clients}
    assert all(x["news_id"] in news_ids and x["demo_client_id"] in client_ids for x in labels)
    assert all(x["review_status"] == "provisional_agent_label" for x in labels)
    assert all(x["expected_impact"] in ALLOWED_IMPACTS for x in labels)
    assert all(isinstance(x["relevant"], bool) and x["rationale"] and x["exposure_feature"] for x in labels)
    assert all(x["extracted_event"]["assertion_status"] in ALLOWED_MODALITIES for x in news)
    types = collections.Counter(x["extracted_event"]["event_type"] for x in news)
    assert len(types) == 8 and set(types.values()) == {8}
    modalities = collections.Counter(x["extracted_event"]["assertion_status"] for x in news)
    assert len(modalities) >= 5
    per_client = collections.Counter(x["demo_client_id"] for x in labels)
    assert set(per_client.values()) == {64}

    conn = sqlite3.connect(f"file:{args.corpus.resolve()}?mode=ro", uri=True)
    try:
        for row in news:
            ref = row["source_ref"]
            found = conn.execute(
                "select news, record, source_version, processing_key from items where run_id=? and version_id=?",
                (ref["run_id"], ref["position"]),
            ).fetchone()
            assert found, f"missing corpus row {row['news_id']}"
            source_news, record, source_version, processing_key = found
            source_news, record = json.loads(source_news), json.loads(record)
            assert source_news["id"] == row["news_id"]
            assert source_version == ref["source_version"] and processing_key == ref["processing_key"]
            event = record["events"][0]
            assert event["event_type"] == row["extracted_event"]["event_type"]
            assert event["assertion_status"] == row["extracted_event"]["assertion_status"]
            for ref_fact in row["extracted_event"]["evidence_refs"]:
                field, start, end = ref_fact["field"], ref_fact["start"], ref_fact["end"]
                text = source_news.get(field)
                assert isinstance(text, str) and 0 <= start < end <= len(text)
                assert any(f.get("field") == field and f.get("start") == start and f.get("end") == end for f in event["facts"])
    finally:
        conn.close()
    print(f"OK: {len(news)} news, {len(labels)} provisional labels, {len(clients)} synthetic clients")
    print(f"Event types: {dict(types)}")
    print(f"Assertion modalities: {dict(modalities)}")
    print("All evidence offsets resolve to saved fulltext event facts; no article bodies are copied into eval files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
