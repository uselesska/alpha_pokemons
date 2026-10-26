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
    parser.add_argument("--metadata-only", action="store_true", help="skip checks requiring the ignored local event-corpus SQLite file")
    args = parser.parse_args()
    news = read_jsonl(HERE / "news.jsonl")
    labels = read_jsonl(HERE / "labels.jsonl")
    observed_labels = read_jsonl(HERE / "observed_labels.jsonl")
    clients_doc = json.loads((HERE / "demo_clients.json").read_text(encoding="utf-8"))
    observed_doc = json.loads((HERE / "observed_demo_clients.json").read_text(encoding="utf-8"))
    clients = clients_doc["clients"]
    assert clients_doc["fixture_status"].startswith("synthetic only")
    assert len(news) == 64 and len({x["news_id"] for x in news}) == 64
    assert len(clients) == 4 and all(c["synthetic"] and c["source_company_id"] is None for c in clients)
    assert len(labels) == 256
    news_ids = {x["news_id"] for x in news}
    client_ids = {c["id"] for c in clients}
    assert all(x["news_id"] in news_ids and x["demo_client_id"] in client_ids for x in labels)
    expected_synthetic_pairs = {(n["news_id"], c["id"]) for n in news for c in clients}
    actual_synthetic_pairs = {(x["news_id"], x["demo_client_id"]) for x in labels}
    assert len(actual_synthetic_pairs) == len(labels) == 256
    assert actual_synthetic_pairs == expected_synthetic_pairs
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

    observed_clients = observed_doc["clients"]
    expected_ids = {"U_102920", "U_68157", "U_49836", "U_10529"}
    assert len(observed_clients) == 4
    assert {x["demo_client_id"] for x in observed_clients} == expected_ids
    assert len(observed_labels) == 256
    expected_observed_pairs = {(n["news_id"], c["demo_client_id"]) for n in news for c in observed_clients}
    actual_observed_pairs = {(x["news_id"], x["demo_client_id"]) for x in observed_labels}
    assert len(actual_observed_pairs) == len(observed_labels) == 256
    assert actual_observed_pairs == expected_observed_pairs
    assert all(x["news_id"] in news_ids for x in observed_labels)
    assert all(x["expected_impact"] in {"monitor", "none"} for x in observed_labels)
    assert all((x["relevant"] and x["expected_impact"] == "monitor") or (not x["relevant"] and x["expected_impact"] == "none") for x in observed_labels)
    assert all(x["review_provenance"].startswith("rule-assisted author self-review") for x in observed_labels)
    actual_rows = {
        json.loads(line)["company_id"]: json.loads(line)
        for line in (HERE.parents[2] / "ml" / "company_profiles_v1" / "results" / "company_profiles.jsonl").read_text(encoding="utf-8").splitlines()
    }
    allowed_features = {"main_okved_code", "main_activity", "loan_product_marker", "fts_marker", "fts_country_names"}
    for client in observed_clients:
        cid, feats = client["demo_client_id"], client["features"]
        assert set(feats) == allowed_features
        source = actual_rows[cid]
        for out_key, raw_key in (("main_okved_code", "MAINOKVED_CODE"), ("main_activity", "MAINOKVED_NAME"), ("loan_product_marker", "CL_PRODUCT_LOA_MARK"), ("fts_marker", "FTS_FLAG")):
            assert feats[out_key] == source["raw"][raw_key]
            provenance = client["provenance"][raw_key]
            assert all(provenance[k] == source["provenance"]["raw"][raw_key][k] for k in ("file", "sha256", "source_row", "column"))
        assert feats["fts_country_names"] == (source["raw"]["FTS_COUNTRY_NAME"] or None)
        provenance = client["provenance"]["FTS_COUNTRY_NAME"]
        assert all(provenance[k] == source["provenance"]["raw"]["FTS_COUNTRY_NAME"][k] for k in ("file", "sha256", "source_row", "column"))
        assert client["profile_status"] == "observed_anonymized_profile_candidate"

    if not args.metadata_only and not args.corpus.is_file():
        raise SystemExit(f"Full evidence validation needs {args.corpus}; this ignored corpus is missing. Use --metadata-only for counts, IDs, and pair-structure checks.")
    if not args.metadata_only:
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
    print(f"OK: {len(news)} news × 4 observed-profile candidates = {len(observed_labels)} primary provisional labels")
    print(f"Supplemental stress set: {len(news)} news × {len(clients)} synthetic fixtures = {len(labels)} provisional labels")
    print(f"Event types: {dict(types)}")
    print(f"Assertion modalities: {dict(modalities)}")
    if args.metadata_only:
        print("Metadata-only validation: counts, unique pairs, IDs, selected client features, and profile provenance checked; corpus offsets were not opened.")
    else:
        print("All evidence offsets resolve to saved fulltext event facts; no article bodies are copied into eval files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
