"""Offline comparison of feed selection before and after event-discovery/4.

`slots` runs on any news file without model calls. For every profile it picks
the two feed slots a user request would take and reports how many of them go
to economy-wide news (rate, wage, macro). The legacy rules are reproduced
verbatim from `background-common/1`, title boosts included.

`fanout` needs prepared events and their scope records exported from the
shared-stage tables (see README) and reports, per event, how many companies
each channel reaches and how many pairs would be queued.

    python -m ml.eval.event_scope_v1.compare slots data/news-snapshot/news.jsonl
    python -m ml.eval.event_scope_v1.compare fanout events.jsonl scopes.jsonl
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from ml.event_scope_v1 import discovery
from ml.fulltext_recommendations import discover
from ml.mvp_integration import background
from ml.semantic_feed_v1.discovery import SUBJECTS

LEGACY_FX = (
    r"курс\w* (?:доллар|евро|юан|рубл|валют)|доллар\w*|\bюан\w*|\bевро\b|валют\w*"
    r"|девальвац\w*|пошлин\w*|санкци\w*"
)


def legacy_priority(profile, news, reasons):
    """background-common/1 order before this change (title boosts for macro)."""
    raw, title = profile["raw"], news.title
    score = 0
    for reason in reasons:
        if reason.startswith("subject_activity:"):
            pattern = SUBJECTS.get(reason.split(":", 1)[1], r"\b(?:рыб\w*|fish\w*)")
            score += 6 if re.search(pattern, title, re.IGNORECASE) else 2
    if "financing_research" in reasons:
        score += 5 if re.search(background.FINANCING_TITLE, title, re.IGNORECASE) else 1
    if "employer_research" in reasons:
        score += 5 if re.search(background.LABOUR_TITLE, title, re.IGNORECASE) else 0
    if "trade_country_research" in reasons:
        score += 1
    if raw.get("FTS_FLAG") in ("1", "1.0") and re.search(
        LEGACY_FX, title, re.IGNORECASE
    ):
        score += 4
    return score


def load_news(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        body = item.get("body") or item.get("lead") or ""
        rows.append(
            SimpleNamespace(
                id=item["id"],
                title=item["title"],
                body=body,
                published_at=item["published_at"],
            )
        )
    return rows


def pick(candidates, *, slots, quota):
    """Order and slot rules of request_feed: legacy (no quota) or v4 text fallback."""
    if quota:
        candidates.sort(
            key=lambda c: (not c["macro"], c["rank"], c["date"]), reverse=True
        )
    else:
        candidates.sort(key=lambda c: (c["rank"], c["date"]), reverse=True)
    chosen, macro_taken = [], False
    for c in candidates:
        if quota and c["macro"] and macro_taken:
            continue
        chosen.append(c)
        macro_taken = macro_taken or c["macro"]
        if len(chosen) == slots:
            break
    return chosen


def slots(news_path, profiles=None, *, slots_per_company=2):
    profiles = profiles or discovery.portfolio()
    news = load_news(news_path)
    report = {}
    for name, rank_fn, quota in (
        ("legacy", legacy_priority, False),
        ("v4_text_fallback", background.priority, True),
    ):
        taken, macro, kinds = 0, 0, Counter()
        titles = Counter()
        companies_with_specific = 0
        for profile in profiles.values():
            candidates = []
            for item in news:
                reasons = discover(profile, item, version="fulltext-discovery/2")
                if not reasons or (quota and background.foreign_macro(item, reasons)):
                    continue
                candidates.append(
                    {
                        "id": item.id,
                        "title": item.title,
                        "rank": rank_fn(profile, item, reasons),
                        "date": item.published_at,
                        "macro": background.is_macro(reasons),
                    }
                )
            chosen = pick(candidates, slots=slots_per_company, quota=quota)
            taken += len(chosen)
            macro += sum(c["macro"] for c in chosen)
            companies_with_specific += any(not c["macro"] for c in chosen)
            kinds.update("macro" if c["macro"] else "specific" for c in chosen)
            titles.update(c["title"] for c in chosen)
        report[name] = {
            "companies": len(profiles),
            "slots": taken,
            "macro_slots": macro,
            "macro_share": round(macro / taken, 3) if taken else None,
            "companies_with_specific_slot": companies_with_specific,
            "distinct_news": len(titles),
            "top_news": titles.most_common(5),
        }
    return report


def fanout(events_path, scopes_path, profiles=None):
    profiles = profiles or discovery.portfolio()
    scopes = {}
    for line in Path(scopes_path).read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        scopes[record["event_id"]] = record
    rows = []
    for line in Path(events_path).read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        event = item["event"]
        found = discovery.match_event(
            item["news_id"], event, scopes.get(event["event_id"]), profiles
        )
        primary = Counter(match["primary"] for match in found.values())
        specific = [m for m in found.values() if not m["macro"]]
        rows.append(
            {
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "scope_status": (scopes.get(event["event_id"]) or {}).get(
                    "status", "missing"
                ),
                "companies": len(found),
                "by_primary_channel": dict(primary),
                "specific_pairs": len(specific),
                "queued_specific": len(specific),
            }
        )
    events_with_specific = sum(1 for r in rows if r["specific_pairs"])
    return {
        "events": len(rows),
        "events_with_specific_pairs": events_with_specific,
        "specific_pairs": sum(r["queued_specific"] for r in rows),
        "note": "Paid background Semantic runs only for companies with an active feed; this counts all specific matches.",
        "scope_status": dict(Counter(r["scope_status"] for r in rows)),
        "per_event": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("slots")
    s.add_argument("news")
    f = sub.add_parser("fanout")
    f.add_argument("events")
    f.add_argument("scopes")
    args = parser.parse_args()
    result = (
        slots(args.news)
        if args.command == "slots"
        else fanout(args.events, args.scopes)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
