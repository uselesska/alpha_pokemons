"""Offline candidate selection and conservative Event Corpus reconciliation."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations

POLICY_VERSION = "event-matching/3"
MONTHS = dict(
    zip(
        [
            "января",
            "февраля",
            "марта",
            "апреля",
            "мая",
            "июня",
            "июля",
            "августа",
            "сентября",
            "октября",
            "ноября",
            "декабря",
        ],
        range(1, 13),
        strict=True,
    )
)
RATE = r"\d{1,3}(?:[.,]\d{1,6})?"
RATE_UNIT = r"\s*(?:%|процент(?:а|ов)?\b)"
RATE_ACTION = re.compile(
    r"(?P<direction>повысил\w*|поднял\w*|снизил\w*|понизил\w*|сохранил\w*|оставил\w*)"
    r"[^.!?;]{0,80}?ключев\w* ставк\w*\s*"
    rf"(?:с\s+(?P<old>{RATE}){RATE_UNIT}\s*)?"
    rf"(?:на\s+(?P<delta>{RATE})\s*(?P<delta_unit>б\.\s*п\.|п\.\s*п\.|"
    r"базисн\w* пункт\w*|процентн\w* пункт\w*)\s*,?\s*)?"
    rf"(?:до|на уровне|на отметке)\s+(?P<new>{RATE}){RATE_UNIT}",
    re.IGNORECASE,
)
BANK = re.compile(r"\b(?:банк россии|цб рф|цб россии|центробанк россии|цбрф)\b")
OFFICIAL = re.compile(r"\b(?:решение|указ|постановление|приказ)\s*№\s*([\w/-]+)")
KNOWN_MODALITIES = {
    "occurred",
    "announced",
    "proposed",
    "forecast",
    "opinion",
    "uncertain",
}


def fingerprint(value):
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def validated_report(report):
    body = {key: value for key, value in report.items() if key != "report_id"}
    if report.get("report_id") != fingerprint(body):
        raise ValueError("report fingerprint mismatch")
    return report


def ref(row):
    return {"event_id": row["event_id"], "version": row["version"]}


def normalize_text(value):
    return " ".join((value or "").casefold().replace("ё", "е").split())


def normalize_date(value):
    value = normalize_text(value)
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        pass
    match = re.fullmatch(r"(\d{1,2})\s+([а-я]+)\s+(\d{4})(?:\s+года|\s*г\.?)?", value)
    if match and match[2] in MONTHS:
        try:
            return date(int(match[3]), MONTHS[match[2]], int(match[1])).isoformat()
        except ValueError:
            return None
    return None


def decimal_text(value):
    return format(Decimal(value.replace(",", ".")).normalize(), "f")


def quote_records(row):
    return [
        (f"{source_index}:{quote_index}", quote["quote"])
        for source_index, source in enumerate(row.get("sources", []))
        for quote_index, quote in enumerate(source.get("evidence", []))
        if quote.get("quote")
    ]


def date_anchors(expression, quote, action_start):
    if not expression or not normalize_date(expression):
        return False
    for date_match in re.finditer(rf"(?<!\w){re.escape(expression)}(?!\w)", quote):
        position = date_match.start()
        nearby = quote[max(0, position - 56) : position].rstrip()
        if re.search(r"\b(?:с|до|после|к|начиная с|в силу)\s*$", nearby):
            continue
        if position < action_start and not re.search(
            r"[!?;]", quote[position:action_start]
        ):
            return True
        if re.search(r"\b(?:заседани[еяи]|решение от|решение принято)\s*$", nearby):
            return True
    return False


def prepare(row):
    quotes = quote_records(row)
    date_expression = normalize_text(row.get("event_date_text"))
    subject = normalize_text(row.get("subject"))
    regulator = "bank_of_russia" if BANK.fullmatch(subject) else None
    rates, documents, evidence_ids = set(), set(), set()
    for evidence_id, quote in quotes:
        normalized = normalize_text(quote)
        documents.update(OFFICIAL.findall(normalized))
        if not BANK.search(normalized):
            continue
        matches = list(RATE_ACTION.finditer(normalized))
        if len(matches) != 1:
            continue
        match = matches[0]
        if re.search(r"\b(?:не|может|должен)\s*$", normalized[: match.start()]):
            continue
        verb = match["direction"]
        direction = (
            "raise"
            if verb.startswith(("повыс", "подня"))
            else ("lower" if verb.startswith(("сниз", "пониз")) else "hold")
        )
        old = decimal_text(match["old"]) if match["old"] else None
        new = decimal_text(match["new"])
        delta_bps = None
        if match["delta"]:
            delta_bps = Decimal(match["delta"].replace(",", "."))
            if match["delta_unit"].startswith(("п",)):
                delta_bps *= 100
            if direction == "lower":
                delta_bps = -delta_bps
        if old is not None:
            implied_bps = (Decimal(new) - Decimal(old)) * 100
            valid = {
                "raise": implied_bps > 0,
                "lower": implied_bps < 0,
                "hold": implied_bps == 0,
            }
            if not valid[direction] or (
                delta_bps is not None and delta_bps != implied_bps
            ):
                continue
            delta_bps = implied_bps
        grounded_date = (
            normalize_date(date_expression)
            if date_anchors(date_expression, normalized, match.start())
            else None
        )
        rates.add(
            (
                old,
                new,
                direction,
                grounded_date,
                format(delta_bps.normalize(), "f") if delta_bps is not None else None,
            )
        )
        evidence_ids.add(evidence_id)
    old, new, direction, grounded_date, delta_bps = (
        next(iter(rates)) if len(rates) == 1 else (None,) * 5
    )
    if regulator is None or row.get("category") != "monetary_policy":
        old, new, direction, grounded_date, delta_bps = (None,) * 5
    return {
        **row,
        "attributes": {
            "action": "rate_decision" if new is not None else None,
            "instrument": "key_rate" if new is not None else None,
            "regulator": regulator,
            "date": grounded_date,
            "new_rate": new,
            "old_rate": old,
            "direction": direction,
            "delta_bps": delta_bps,
            "official_id": next(iter(documents)) if len(documents) == 1 else None,
        },
        "rule_evidence": sorted(evidence_ids),
        "subject_key": regulator or subject,
    }


def published_dates(row):
    days = set()
    for source in row.get("sources", []):
        if source.get("date_guessed"):
            continue
        value = source.get("published_at")
        day = normalize_date(value[:10]) if isinstance(value, str) else None
        if day:
            days.add(date.fromisoformat(day))
    return days


def publication_ids(event):
    sources = event.get("sources", [])
    ids = [source.get("source_news_id") for source in sources]
    if not all(
        isinstance(value, str) and value and value == value.strip() for value in ids
    ):
        return set()
    return set(ids)


def candidates(left, right):
    a, b = left["attributes"], right["attributes"]
    if (
        a["official_id"]
        and a["official_id"] == b["official_id"]
        and left["subject_key"] == right["subject_key"]
    ):
        return True
    clusters = {
        s["cluster_id"]
        for s in left.get("sources", [])
        if s.get("cluster_id") is not None
    }
    if any(s.get("cluster_id") in clusters for s in right.get("sources", [])):
        return True
    if left.get("category") != right.get("category"):
        return False
    if not left["subject_key"] or left["subject_key"] != right["subject_key"]:
        return False
    if a["date"] and b["date"]:
        return a["date"] == b["date"]
    return any(
        abs((ld - rd).days) <= 7
        for ld in published_dates(left)
        for rd in published_dates(right)
    )


def assess(left, right):
    a, b = left["attributes"], right["attributes"]
    if a["date"] and b["date"] and a["date"] != b["date"]:
        return "different_event", "different_event_dates"
    if a["regulator"] and b["regulator"] and a["regulator"] != b["regulator"]:
        return "different_event", "different_regulator"
    m1, m2 = left.get("modality"), right.get("modality")
    if (
        m1 != m2
        and m1 in KNOWN_MODALITIES - {"uncertain", "announced"}
        and m2 in KNOWN_MODALITIES - {"uncertain", "announced"}
    ):
        return "different_event", "different_modality"
    if a["action"] != "rate_decision" or b["action"] != "rate_decision":
        return "uncertain", "unformalized_or_missing_action"
    fields = ("regulator", "instrument", "date", "new_rate")
    if not all(a[field] is not None and b[field] is not None for field in fields):
        return "uncertain", "missing_required_fields"
    if any(
        a[field] != b[field]
        for field in ("new_rate", "direction", "old_rate", "delta_bps")
        if a[field] is not None and b[field] is not None
    ):
        return "possible_correction", "contradicting_rate_details"
    if m1 == m2 == "occurred" and all(a[field] == b[field] for field in fields):
        return "same_event", "verified_rate_identity"
    return "uncertain", "decision_modality_unconfirmed"


def complete_groups(decisions):
    edges = {
        (d["left"]["event_id"], d["right"]["event_id"]): d
        for d in decisions
        if d["decision"] == "same_event"
    }
    groups = []
    members = {
        d[side]["event_id"]: d[side] for d in decisions for side in ("left", "right")
    }
    for left, right in sorted(edges):
        first = next((g for g in groups if left in g), {left})
        second = next((g for g in groups if right in g), {right})
        if first is second:
            continue
        merged = sorted(first | second)
        if all(pair in edges for pair in combinations(merged, 2)):
            groups = [g for g in groups if g is not first and g is not second]
            groups.append(set(merged))
    result = []
    for group in sorted(sorted(g) for g in groups):
        refs = [members[key] for key in group]
        result.append(
            {
                "group_id": fingerprint(refs),
                "members": refs,
                "decisions": [edges[pair] for pair in combinations(group, 2)],
                "eligible_for_apply": all(
                    edges[pair]["formalized"] for pair in combinations(group, 2)
                ),
                "requires_manual_review": any(
                    edges[pair]["method"] == "model" for pair in combinations(group, 2)
                ),
            }
        )
    return result


def make_report(rows, *, review=None, previous=None, focus=None):
    """Report one latest version per event. Prior outcomes are reused for unchanged inputs."""
    latest = {}
    for row in rows:
        key = row["event_id"]
        current = latest.get(key)
        if current is None or row["version"] > current["version"]:
            latest[key] = row
        elif row["version"] == current["version"] and row != current:
            raise ValueError(f"conflicting snapshot rows for {key}")
    events = [prepare(latest[key]) for key in sorted(latest)]
    publications = [publication_ids(event) for event in events]
    reviews_enabled = review is not None
    previous_rules = {}
    if previous is not None:
        validated_report(previous)
    if previous and previous.get("policy_version") == POLICY_VERSION:
        previous_rules = {
            d.get("input_hash"): d
            for d in previous.get("decisions", [])
            if d.get("method") == "rules"
            and (d["decision"] != "uncertain" or not reviews_enabled)
        }
    # Intersect hard gates only after candidate discovery. Grouping requires every pair to agree.
    buckets = defaultdict(list)
    for position, event in enumerate(events):
        attrs = event["attributes"]
        if event["subject_key"]:
            buckets["subject", event.get("category"), event["subject_key"]].append(
                position
            )
            if attrs["official_id"]:
                buckets["document", event["subject_key"], attrs["official_id"]].append(
                    position
                )
        for cluster in {
            s["cluster_id"]
            for s in event.get("sources", [])
            if s.get("cluster_id") is not None
        }:
            buckets["cluster", cluster].append(position)
    pairs = sorted(
        {pair for positions in buckets.values() for pair in combinations(positions, 2)}
    )
    decisions = []
    for left_index, right_index in pairs:
        left_publications = publications[left_index]
        right_publications = publications[right_index]
        if (
            not left_publications
            or not right_publications
            or not left_publications.isdisjoint(right_publications)
        ):
            continue
        left, right = events[left_index], events[right_index]
        if (
            focus is not None
            and left["event_id"] not in focus
            and right["event_id"] not in focus
        ):
            continue
        if not candidates(left, right):
            continue
        pair_hash = fingerprint([latest[left["event_id"]], latest[right["event_id"]]])
        prior = previous_rules.get(pair_hash)
        if prior is not None:
            decisions.append(prior)
            continue
        decision, reason = assess(left, right)
        entry = {
            "left": ref(left),
            "right": ref(right),
            "decision": decision,
            "method": "rules",
            "reason": reason,
            "formalized": all(
                event["attributes"]["action"] == "rate_decision"
                for event in (left, right)
            ),
            "input_hash": pair_hash,
            "evidence": {
                "left": left["rule_evidence"],
                "right": right["rule_evidence"],
            },
            "sources": {
                "left": left.get("sources", []),
                "right": right.get("sources", []),
            },
            "attributes": {"left": left["attributes"], "right": right["attributes"]},
        }
        correction_mentioned = decision == "possible_correction" and any(
            re.search(r"исправ|уточн", text, re.IGNORECASE)
            for _, text in quote_records(left) + quote_records(right)
        )
        if (
            review
            and (decision == "uncertain" or correction_mentioned)
            and quote_records(left)
            and quote_records(right)
        ):
            reason = "documented_correction_candidate" if correction_mentioned else None
            entry.update(review(left, right, reason), method="model")
            if entry.get("technical_error"):
                entry["decision"] = "technical_error"
            elif correction_mentioned and entry["decision"] == "same_event":
                entry["decision"] = "possible_correction"
        decisions.append(entry)
    result = {
        "mode": "report",
        "policy_version": POLICY_VERSION,
        "snapshot": [ref(event) for event in events],
        "decisions": decisions,
        "groups": complete_groups(decisions),
        "counts": dict(sorted(Counter(d["decision"] for d in decisions).items())),
    }
    result["report_id"] = fingerprint(result)
    return result
