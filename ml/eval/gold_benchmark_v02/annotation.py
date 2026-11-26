"""Prepare local blinded review inputs and a complete adjudicated event matrix."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from ml.semantic_feed_v1.semantic import fingerprint

from .telemetry import Stage, Telemetry

MODALITIES = {"occurred", "announced", "proposed", "forecast", "opinion", "uncertain"}
ARTICLE_FIELDS = ("source_news_id", "title", "body", "published_at", "source_id", "url")
EVENT_FIELDS = {
    "local_event_id",
    "actor",
    "action",
    "object",
    "time",
    "scope",
    "modality",
    "event_type",
    "evidence",
    "significance_reason",
}


def load_lines(path):
    with path.open(encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file if line.strip()]


def write_lines(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def index(rows, name):
    result = {}
    for row in rows:
        key = row[name]
        if key in result:
            raise ValueError(f"duplicate {name}: {key}")
        result[key] = row
    return result


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def article_inputs(snapshot, selection, inventory, approvals):
    selected = index(selection, "news_key")
    known = index(inventory, "news_key")
    approved = index(approvals, "news_key")
    frozen = index(
        [{**row, "news_key": f"radar_ml_dev:{row['id']}"} for row in snapshot["news"]],
        "news_key",
    )
    unexpected = approved.keys() - selected.keys()
    if unexpected:
        raise ValueError(f"approvals outside selection: {sorted(unexpected)}")
    result = []
    for key in sorted(approved):
        approval = approved[key]
        version = frozen[key]
        p = version["payload"]
        record = known[key]
        if not isinstance(approval.get("basis"), str) or not approval["basis"].strip():
            raise ValueError(f"missing approval basis: {key}")
        if not (
            version["input_hash"]
            == selected[key]["input_hash"]
            == record["input_hash"]
            == approval["input_hash"]
            and p["id"] == record["source_news_id"]
            and sha256(p["body"]) == record["body_sha256"]
            and sha256(p["title"]) == record["title_sha256"]
        ):
            raise ValueError(f"source version mismatch: {key}")
        values = {
            name: p["id" if name == "source_news_id" else name]
            for name in ARTICLE_FIELDS
        }
        result.append(
            {
                "news_key": key,
                "input_hash": version["input_hash"],
                "body_sha256": record["body_sha256"],
                **values,
            }
        )
    return result


def profile_inputs(snapshot, profiles):
    exact = index(snapshot["profiles"], "company_id")
    projected = index(profiles, "company_id")
    result = []
    for uid, p in sorted(projected.items()):
        if p["profile_fingerprint"] != fingerprint(exact[uid]):
            raise ValueError(f"frozen profile mismatch: {uid}")
        allowed_raw = {
            "MAINOKVED_CODE",
            "MAINOKVED_NAME",
            "REVENUE_COMPANY",
            "AMOUNT_WORKERS_FNS_GRADATION",
            "AMOUNT_WORKERS_SPARK_GRADATION",
            "FTS_FLAG",
            "FTS_COUNTRY_NAME",
            "CL_PRODUCT_LOA_MARK",
            "CL_PRODUCT_LEA_MARK",
            "CL_PRODUCT_DEP_MARK",
            "CL_PRODUCT_RKO_MARK",
            "CL_PRODUCT_GAR_MARK",
            "CL_PRODUCT_ZPP_MARK",
            "FACTORING_MARK",
        }
        source = exact[uid]
        d = source["derived"]
        payments = {}
        for direction in ("incoming", "outgoing"):
            part = d["payments"].get(direction)
            payments[direction] = (
                {
                    "all_observed": part.get("all_observed", {}),
                    "candidate_external_sector_exposures": [
                        {
                            k: row[k]
                            for k in ("division", "amount", "counterparties")
                            if k in row
                        }
                        for row in part.get("candidate_external_sector_exposures", [])
                    ],
                }
                if part
                else None
            )
            if part:
                payments[direction]["all_observed"] = {
                    k: v
                    for k, v in payments[direction]["all_observed"].items()
                    if k in {"amount", "counterparties", "count", "edges"}
                    and type(v) in {int, float}
                }
        result.append(
            {
                "company_id": uid,
                "profile_fingerprint": p["profile_fingerprint"],
                "profile_schema_version": p["schema_version"],
                "raw": {k: v for k, v in source["raw"].items() if k in allowed_raw},
                "derived": {
                    "products": d["products"],
                    "industry": d["industry"],
                    "fts": d["fts"],
                    "observed_sector_position": d["observed_sector_position"],
                    "payments": payments,
                },
            }
        )
    return result


def prepare(snapshot, selection, inventory, approvals, profiles, output):
    articles = article_inputs(snapshot, selection, inventory, approvals)
    if not articles:
        raise ValueError("no approved exact article versions")
    company_inputs = profile_inputs(snapshot, profiles)
    if len(company_inputs) != 8:
        raise ValueError("expected the eight frozen benchmark profiles")
    output.mkdir(mode=0o700, parents=True)
    for reviewer in ("reviewer_a", "reviewer_b"):
        folder = output / reviewer
        folder.mkdir(mode=0o700)
        write_lines(folder / "articles.jsonl", articles)
        # Profiles are released for link review after each event submission is sealed.
        write_lines(
            folder / "event_review.blank.jsonl",
            [
                {
                    "news_key": row["news_key"],
                    "input_hash": row["input_hash"],
                    "reviewer_id": reviewer,
                    "review_status": "pending",
                    "events": None,
                    "zero_event_reason": None,
                    "story_group_id": None,
                    "notes": None,
                }
                for row in articles
            ],
        )
    owner = output / "owner_profiles.jsonl"
    write_lines(owner, company_inputs)
    review_ledger = Telemetry(
        stages=[
            Stage(
                stage_id=f"{reviewer}:{row['news_key']}",
                input_id=row["news_key"],
                stage="extraction",
                state="not_started",
                reason="awaiting_independent_reviewer",
                cache_lookup="not_applicable",
            )
            for reviewer in ("reviewer_a", "reviewer_b")
            for row in articles
        ],
        attempts=[],
        jobs=[],
        cards=[],
    )
    with (output / "owner_review_telemetry.json").open("x", encoding="utf-8") as file:
        json.dump(review_ledger.model_dump(mode="json"), file, indent=2)
    return len(articles), len(company_inputs)


def validate_reviews(rows, articles, identity):
    by_news = index(rows, "news_key")
    if by_news.keys() != articles.keys():
        raise ValueError(
            f"{identity}: expected a submission for every approved article"
        )
    for key, row in by_news.items():
        article = articles[key]
        if (
            row.get("reviewer_id") != identity
            or row.get("input_hash") != article["input_hash"]
        ):
            raise ValueError(f"{identity}: wrong reviewer or source version for {key}")
        state = row["review_status"]
        if state not in {"complete", "zero_confirmed"}:
            raise ValueError(f"{identity}: incomplete article {key}")
        events = index(row["events"], "local_event_id")
        if bool(events) != (state == "complete"):
            raise ValueError(
                f"{identity}: use zero_confirmed only for verified empty articles"
            )
        if (
            state == "zero_confirmed"
            and not str(row.get("zero_event_reason") or "").strip()
        ):
            raise ValueError(f"{identity}: missing zero-event rationale in {key}")
        for event in events.values():
            if set(event) != EVENT_FIELDS or event["modality"] not in MODALITIES:
                raise ValueError(f"{identity}: invalid event contract for {key}")
            required = (
                "actor",
                "action",
                "object",
                "event_type",
                "significance_reason",
            )
            if any(
                not isinstance(event[k], str) or not event[k].strip() for k in required
            ):
                raise ValueError(f"{identity}: missing event fields in {key}")
            if not isinstance(event["local_event_id"], str) or not re.fullmatch(
                r"[A-Za-z0-9_.-]{1,80}", event["local_event_id"]
            ):
                raise ValueError(f"{identity}: invalid local event ID in {key}")
            if not event["evidence"]:
                raise ValueError(f"{identity}: event without evidence in {key}")
            for span in event["evidence"]:
                field, start, end = span["field"], span["start"], span["end"]
                if (
                    field not in {"title", "body"}
                    or type(start) is not int
                    or type(end) is not int
                    or not 0 <= start < end <= len(article[field])
                ):
                    raise ValueError(f"{identity}: invalid evidence range in {key}")
    return by_news


def build_matrix(articles, profiles, review_a, review_b, adjudicated):
    sources = index(articles, "news_key")
    for rows, reviewer in ((review_a, "reviewer_a"), (review_b, "reviewer_b")):
        validate_reviews(rows, sources, reviewer)
    resolved = validate_reviews(adjudicated, sources, "adjudicator")
    portfolio = index(profiles, "company_id")
    if len(portfolio) != 8:
        raise ValueError("expected eight distinct profiles")
    return [
        {
            "news_key": key,
            "input_hash": sources[key]["input_hash"],
            "event_key": f"{key}:{event['local_event_id']}",
            "local_event_id": event["local_event_id"],
            "event_fingerprint": fingerprint(event),
            "company_id": company,
            "profile_fingerprint": p["profile_fingerprint"],
            "discovery_review_worthy": None,
            "semantic_label": None,
            "critical_reason": None,
            "economic_channel": None,
            "feature_paths": [],
            "applicability_conditions": [],
            "missing_information": [],
            "rationale": None,
            "confidence": None,
            "reviewer_id": None,
            "status": "not_started",
        }
        for key, record in sorted(resolved.items())
        for event in sorted(record["events"], key=lambda row: row["local_event_id"])
        for company, p in sorted(portfolio.items())
    ]


def seal_reviews(articles, rows, reviewer):
    if reviewer not in {"reviewer_a", "reviewer_b"}:
        raise ValueError("use a configured independent reviewer ID")
    validate_reviews(rows, index(articles, "news_key"), reviewer)
    return {
        "reviewer_id": reviewer,
        "submission_fingerprint": fingerprint(rows),
        "rows": rows,
    }


def unseal(path, reviewer):
    package = json.loads(path.read_bytes())
    if (
        package["reviewer_id"] != reviewer
        or fingerprint(package["rows"]) != package["submission_fingerprint"]
    ):
        raise ValueError(f"{reviewer}: changed review submission")
    return package["rows"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    make = cmd.add_parser("prepare")
    for name in (
        "snapshot",
        "selection",
        "inventory",
        "approvals",
        "profiles",
        "output",
    ):
        make.add_argument(name, type=Path)
    seal = cmd.add_parser("seal")
    seal.add_argument("reviewer", choices=("reviewer_a", "reviewer_b"))
    for name in ("articles", "submitted", "output"):
        seal.add_argument(name, type=Path)
    matrix = cmd.add_parser("matrix")
    for name in (
        "articles",
        "profiles",
        "review_a",
        "review_b",
        "adjudicated",
        "output",
    ):
        matrix.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        print(
            prepare(
                json.loads(args.snapshot.read_bytes()),
                load_lines(args.selection),
                load_lines(args.inventory),
                load_lines(args.approvals),
                load_lines(args.profiles),
                args.output,
            )
        )
    elif args.command == "seal":
        package = seal_reviews(
            load_lines(args.articles), load_lines(args.submitted), args.reviewer
        )
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(package, file, ensure_ascii=False, sort_keys=True)
    else:
        write_lines(
            args.output,
            build_matrix(
                load_lines(args.articles),
                load_lines(args.profiles),
                unseal(args.review_a, "reviewer_a"),
                unseal(args.review_b, "reviewer_b"),
                load_lines(args.adjudicated),
            ),
        )


if __name__ == "__main__":
    main()
