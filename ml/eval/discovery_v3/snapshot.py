"""Verify and normalize a read-only Sequelize export without DB or model access."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    features,
    semantic_context,
)
from ml.fulltext_recommendations.contracts import Event, News
from ml.mvp_integration.corpus_events import SOURCE, build
from ml.semantic_feed_v1.context_binding import validate_bound_result
from ml.semantic_feed_v1.semantic import fingerprint

PROFILE_PATH = (
    Path(__file__).resolve().parents[2]
    / "company_profiles_v1/results/company_profiles.jsonl"
)


def version_id(value):
    number = int(value)
    if number <= 0 or str(number) != str(value):
        raise ValueError("invalid news version ID")
    return number


def verify_event(event, news, source_hash):
    if (
        event["news_id"] != news.id
        or event["source_ref"] != "news:" + news.id
        or event["url"] != news.url
        or event["source_version"] != source_hash
        or event["event_id"]
        != news.id
        + ":"
        + fingerprint(
            {key: value for key, value in event.items() if key != "event_id"}
        )[:16]
    ):
        raise ValueError("event identity does not match the source version")
    fields = {key: event[key] for key in Event.model_fields}
    fields["facts"] = [
        {key: fact[key] for key in ("field", "quote", "assertion_status")}
        for fact in event["facts"]
    ]
    Event.model_validate(fields)
    if event["status"] == "insufficient_data":
        if (
            event["facts"]
            or event["event_type"] != "unknown"
            or not event["information_gaps"]
        ):
            raise ValueError("invalid event abstention")
        return False
    if not event["facts"] or event["event_type"] == "unknown":
        raise ValueError("missing event facts")
    for fact in event["facts"]:
        text = news.title if fact["field"] == "title" else news.body
        start, end = fact["start"], fact["end"]
        if (
            type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(text)
            or text[start:end] != fact["quote"]
        ):
            raise ValueError("event quote does not match source offsets")
    return True


def checked_positives(stored_pairs, verified, profiles):
    positives, states = {}, Counter()
    for pair in stored_pairs:
        if pair["status"] != "ready":
            continue
        artifact = pair["artifact"]
        if not artifact or fingerprint(artifact) != pair["artifact_hash"]:
            states["invalid_pair_artifacts"] += 1
            continue
        company = profiles.get(pair["company_id"])
        exact_profile = (
            company is not None and fingerprint(company) == pair["profile_hash"]
        )
        news_and_events = verified.get(version_id(pair["news_id"]))
        for entry in artifact["data"]:
            validation = entry.get("validation") or {}
            if (validation.get("result") or {}).get("decision") not in {
                "direct",
                "supported_conditional",
            }:
                continue
            states["recorded_positive_decisions"] += 1
            if not exact_profile or news_and_events is None:
                states["outside_exact_comparison"] += 1
                continue
            news, events = news_and_events
            try:
                trace = entry["trace"]
                event = events.get(trace["context"]["event_id"])
                if event is None:
                    states["outside_exact_comparison"] += 1
                    continue
                item = SimpleNamespace(
                    company_id=pair["company_id"],
                    news=news,
                    company_profile=company,
                    pipeline_version=PREPARED_PIPELINE_VERSION,
                )
                context = semantic_context(item, event, features(company))
                if (
                    trace["context"] != context
                    or trace["identity"]["context"] != context
                    or fingerprint(trace["identity"]) != trace["cache_key"]
                    or fingerprint(trace["raw_response"]) != trace["raw_fingerprint"]
                    or not any(
                        receipt["request_fingerprint"]
                        == fingerprint(trace["identity"]["request"])
                        and receipt["response_hash"] == trace["raw_fingerprint"]
                        for receipt in artifact["receipts"]
                    )
                    or validate_bound_result(trace["raw_response"], context)
                    != validation
                ):
                    raise ValueError("stored Semantic evidence mismatch")
            except (KeyError, TypeError, ValueError):
                states["unverified_positive_decisions"] += 1
                continue
            key = (
                version_id(pair["news_id"]),
                pair["company_id"],
                event["event_id"],
                pair["profile_hash"],
            )
            positives[key] = dict(
                zip(("news_id", "company_id", "event_id", "profile_hash"), key)
            )
            positives[key]["event_fingerprint"] = fingerprint(event)
    return list(positives.values()), dict(states)


def normalize(raw, profiles):
    if raw["database"] != "radar_ml_dev":
        raise ValueError("expected radar_ml_dev export")
    profile_map = {profile["company_id"]: profile for profile in profiles}
    if len(profile_map) != len(profiles):
        raise ValueError("duplicate company profile")
    common = {version_id(row["news_id"]): row for row in raw["commonNews"]}
    corpus = defaultdict(list)
    for row in raw["corpus"]:
        corpus[version_id(row["news_version_id"])].append(row)

    articles, verified = [], {}
    diagnostics = Counter()
    for row in raw["news"]:
        news_id = version_id(row["id"])
        current = common.get(news_id)
        status = current["status"] if current else "missing_event_artifact"
        article = {
            "id": news_id,
            "input_hash": row["input_hash"],
            "payload": row["payload"],
            "artifact_status": status,
            "source": None,
            "events": [],
        }
        articles.append(article)
        try:
            news = News.model_validate(row["payload"])
        except ValueError:
            article["artifact_status"] = "invalid_news"
            continue
        source_hash = fingerprint(news.model_dump())
        artifact = current["artifact"] if current and status == "ready" else None
        stored_ready = current is not None and status == "ready"
        if stored_ready and (
            not artifact
            or fingerprint(artifact) != current["artifact_hash"]
            or current["source_hash"] != source_hash
        ):
            article["artifact_status"] = "invalid_event_artifact"
            diagnostics["invalid_stored_artifacts"] += 1
            continue
        if stored_ready:
            events = artifact["data"]
            article["source"] = artifact.get("source") or "stored_fulltext"
        else:
            events = []
            if corpus[news_id]:
                article["source"] = SOURCE
            for entry in corpus[news_id]:
                try:
                    if entry["input_hash"] != row["input_hash"]:
                        raise ValueError("corpus source hash mismatch")
                    event = build(entry["payload"], news, entry["event_id"])
                    if event is None:
                        raise ValueError("no valid corpus quotes")
                    events.append(event)
                except (KeyError, TypeError, ValueError):
                    diagnostics["invalid_corpus_events"] += 1
        checked = {}
        for event in events:
            try:
                if verify_event(event, news, source_hash):
                    checked[event["event_id"]] = event
            except (KeyError, TypeError, ValueError):
                diagnostics["invalid_stored_events"] += 1
        article["events"] = list(checked.values())
        if checked:
            article["artifact_status"] = "ready"
            verified[news_id] = (news, checked)
        elif stored_ready:
            article["artifact_status"] = "ready_without_verified_event"

    positives, positive_stats = checked_positives(raw["pairs"], verified, profile_map)
    pairs = [
        {
            **{
                key: row[key]
                for key in (
                    "company_id",
                    "profile_hash",
                    "version",
                    "status",
                    "reasons",
                    "priority",
                )
            },
            "news_id": version_id(row["news_id"]),
        }
        for row in raw["pairs"]
    ]
    return {
        "news": articles,
        "profiles": profiles,
        "pairs": pairs,
        "positives": positives,
        "baseline": {
            "database": raw["database"],
            "tables": raw["tables"],
            "news": len(articles),
            "stored_pair_statuses": dict(Counter(row["status"] for row in pairs)),
            "corpus_events": raw["counts"]["events"],
            "corpus_jobs": {row["status"]: row["n"] for row in raw["jobCounts"]},
            "validation": dict(diagnostics),
            "historical_positive_validation": positive_stats,
            "physical_attempt_latency": None,
            "physical_attempt_latency_reason": "SQLite inference ledger is separate from the Dev connection",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    profiles = [
        json.loads(line)
        for line in PROFILE_PATH.read_text(encoding="utf-8").splitlines()
    ]
    snapshot = normalize(json.load(sys.stdin), profiles)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(snapshot, file, ensure_ascii=False, sort_keys=True)
        file.write("\n")


if __name__ == "__main__":
    main()
