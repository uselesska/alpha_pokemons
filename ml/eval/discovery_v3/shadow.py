"""Compare existing and event-level discovery on one frozen offline snapshot."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from time import perf_counter

from ml.fulltext_recommendations import discover
from ml.fulltext_recommendations.contracts import News
from ml.semantic_feed_v1.semantic import fingerprint

from .rules import score_event


def legacy_reasons(profile, payload):
    news = News.model_validate(payload)
    # Keep the background registration gate without importing the runtime DB client.
    if (
        news.date_guessed
        or news.text_origin not in {"article", "feed_content"}
        or len(news.body) < 200
    ):
        return []
    return discover(profile, news, version="fulltext-discovery/2")


def pair_key(row):
    return (
        row["news_id"],
        row["company_id"],
        row["event_id"],
        row.get("event_fingerprint"),
        row["profile_hash"],
    )


def percentile(samples, ratio):
    if samples:
        return sorted(samples)[math.ceil(len(samples) * ratio) - 1]
    return None


def compare(snapshot):
    started = perf_counter()
    profiles = [
        (profile["company_id"], fingerprint(profile), profile)
        for profile in sorted(snapshot["profiles"], key=lambda item: item["company_id"])
    ]
    if len({uid for uid, _, _ in profiles}) != len(profiles):
        raise ValueError("duplicate company profiles")
    positives = {pair_key(row) for row in snapshot["positives"]}
    counts = dict.fromkeys(("A", "B", "C_high", "C_review", "C_reserve"), 0)
    delta = dict.fromkeys(
        (
            "common",
            "removed_from_high",
            "removed_from_pool",
            "added_high",
            "added_to_pool",
            "deferred",
        ),
        0,
    )
    delta_b = dict.fromkeys(("common", "removed", "added"), 0)
    retention = dict.fromkeys(
        ("exact", "A", "B", "C_high", "C_review", "C_reserve", "C_all"), 0
    )
    legacy_by_news = {}
    timings, rows = [], []
    reasons, reason_sets, event_types = Counter(), Counter(), Counter()
    articles, companies, events_per_article = Counter(), Counter(), Counter()
    seen = set()
    profile_keys = {(uid, digest) for uid, digest, _ in profiles}
    stored = {
        (p["news_id"], p["company_id"], p["profile_hash"]): p
        for p in snapshot["pairs"]
        if p["version"] == "background-common/1"
    }
    for article in sorted(snapshot["news"], key=lambda item: item["id"]):
        if article["artifact_status"] != "ready":
            continue
        news_id = article["id"]
        payload = article["payload"]
        legacy = {uid: legacy_reasons(profile, payload) for uid, _, profile in profiles}
        legacy_by_news[news_id] = legacy
        events = [
            event
            for event in article["events"]
            if event.get("status") != "insufficient_data"
        ]
        events_per_article[len(events)] += 1
        for event in sorted(events, key=lambda item: item["event_id"]):
            event_started = perf_counter()
            event_hash = fingerprint(event)
            for uid, profile_hash, profile in profiles:
                row = {
                    "news_id": news_id,
                    "company_id": uid,
                    "profile_hash": profile_hash,
                    "event_id": event["event_id"],
                    "event_fingerprint": event_hash,
                    "source": event.get("event_source", article.get("source")),
                    "source_news_id": payload.get("id"),
                    "input_hash": article.get("input_hash"),
                    "event_type": event["event_type"],
                }
                key = pair_key(row)
                if key in seen:
                    raise ValueError("duplicate event-company input")
                seen.add(key)
                scored = score_event(payload, event, profile)
                a = bool(legacy[uid])
                b = bool(scored["baseline_reasons"])
                route = scored["route"]
                old_pair = stored.get((news_id, uid, profile_hash))
                if route == "reserve" and not (a or b or scored["reasons"] or old_pair):
                    route = "outside_pool"
                high = route == "high"
                counts["A"] += a
                counts["B"] += b
                if route != "outside_pool":
                    counts["C_" + route] += 1
                delta["common"] += a and high
                delta["removed_from_high"] += a and not high
                delta["removed_from_pool"] += a and route == "outside_pool"
                delta["added_high"] += high and not a
                delta["added_to_pool"] += not a and route != "outside_pool"
                delta["deferred"] += a and route in {"review", "reserve"}
                delta_b["common"] += a and b
                delta_b["removed"] += a and not b
                delta_b["added"] += b and not a
                if a:
                    reasons.update(legacy[uid])
                    reason_sets[",".join(sorted(legacy[uid]))] += 1
                    articles[news_id] += 1
                    companies[uid] += 1
                    event_types[event["event_type"]] += 1
                is_positive = key in positives
                if is_positive:
                    retention["exact"] += 1
                    retention["A"] += a
                    retention["B"] += b
                    if route != "outside_pool":
                        retention["C_" + route] += 1
                        retention["C_all"] += 1
                rows.append(
                    {
                        **scored,
                        **row,
                        "route": route,
                        "legacy_selected": a,
                        "legacy_reasons": legacy[uid],
                        "stored_legacy_reasons": old_pair["reasons"]
                        if old_pair
                        else [],
                        "event_rules_selected": b,
                        "known_positive": is_positive,
                        "legacy_removed_from_high": a and not high,
                    }
                )
            timings.append((perf_counter() - event_started) * 1000)

    comparable_stored = {
        key: pair
        for key, pair in stored.items()
        if key[0] in legacy_by_news and key[1:] in profile_keys
    }
    reproduced = {
        (news_id, uid, digest)
        for news_id, matches in legacy_by_news.items()
        for uid, digest, _ in profiles
        if matches[uid]
    }
    comparable_keys = comparable_stored.keys()
    workload = counts["A"]
    retention["recorded"] = len(positives)
    retention["outside_exact_slice"] = len(positives - seen)
    return {
        "snapshot_fingerprint": fingerprint(snapshot),
        "source_counts": snapshot.get("baseline", {}),
        "news_statuses": dict(
            Counter(article["artifact_status"] for article in snapshot["news"])
        ),
        "stored_pair_statuses": dict(
            Counter(pair["status"] for pair in snapshot["pairs"])
        ),
        "stored_pairs_outside_ready_slice": sum(
            pair["news_id"] not in legacy_by_news for pair in snapshot["pairs"]
        ),
        "profiles": len(profiles),
        "events": len(timings),
        "counts": counts,
        "C_vs_A": delta,
        "B_vs_A": delta_b,
        "reduction_high": 1 - counts["C_high"] / workload if workload else None,
        "reduction_high_and_review": (
            1 - (counts["C_high"] + counts["C_review"]) / workload if workload else None
        ),
        "known_positives": retention,
        "known_positive_retention": {
            key: retention[key] / retention["exact"] if retention["exact"] else None
            for key in ("A", "B", "C_high", "C_all")
        },
        "legacy_queue_check": {
            "stored_rows": len(snapshot["pairs"]),
            "comparable_stored": len(comparable_stored),
            "stored_only": len(comparable_keys - reproduced),
            "reproduced_without_stored_row": len(reproduced - comparable_keys),
            "reason_disagreements": sum(
                sorted(comparable_stored[key]["reasons"])
                != sorted(legacy_by_news[key[0]][key[1]])
                for key in comparable_keys & reproduced
            ),
        },
        "legacy_event_pair_reasons": dict(reasons.most_common()),
        "legacy_event_pair_reason_sets": dict(reason_sets.most_common()),
        "legacy_event_pairs_by_news": dict(articles),
        "legacy_event_pairs_by_company": dict(companies),
        "legacy_event_pairs_by_event_type": dict(event_types),
        "events_per_news_distribution": dict(events_per_article),
        "timing": {
            "wall_seconds": perf_counter() - started,
            "event_p50_ms": percentile(timings, 0.50),
            "event_p95_ms": percentile(timings, 0.95),
        },
    }, rows


def export(snapshot, output):
    summary, rows = compare(snapshot)
    output.mkdir(parents=True, mode=0o700)
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    with (output / "pairs.jsonl").open("x", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.snapshot.open(encoding="utf-8-sig") as file:
        snapshot = json.load(file)
    summary = export(snapshot, args.output)
    print(json.dumps(summary["counts"]))


if __name__ == "__main__":
    main()
