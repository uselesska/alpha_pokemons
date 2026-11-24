"""Report, apply, or undo event matches without changing the extraction worker."""

import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..database import target_database
from .matching import fingerprint, make_report, validated_report


def read_json(path):
    with open(path, encoding="utf-8-sig") as file:
        return json.load(file)


def write_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path is None:
        sys.stdout.write(data)
        return
    target = Path(path)
    with tempfile.NamedTemporaryFile(
        dir=target.parent, mode="w", encoding="utf-8", delete=False
    ) as file:
        file.write(data)
        temp = Path(file.name)
    try:
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def database(args):
    import psycopg

    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        raise ValueError(f"{args.dsn_env} is required")
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != target_database():
                raise ValueError("refusing_unexpected_database")
        yield conn


def snapshot(conn):
    from psycopg.rows import dict_row

    with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cursor.execute("""
            WITH latest AS (
                SELECT DISTINCT ON (event_id) event_id, version, payload
                FROM night_event_corpus.event_versions
                ORDER BY event_id, version DESC
            )
            SELECT e.event_id, e.version, e.payload AS event, n.id AS news_version_id,
                   n.source_news_id, n.payload AS publication, s.evidence, p.cluster_id
            FROM latest e
            LEFT JOIN night_event_corpus.source_refs s
              ON (s.event_id, s.event_version) = (e.event_id, e.version)
            LEFT JOIN public.news_input_versions n ON n.id = s.news_version_id
            LEFT JOIN public.news p ON p.id = n.news_id
            ORDER BY e.event_id, n.id
        """)
        result = {}
        for row in cursor:
            event = result.setdefault(
                row["event_id"],
                {
                    **row["event"],
                    "event_id": row["event_id"],
                    "version": row["version"],
                    "sources": [],
                },
            )
            if row["news_version_id"] is None:
                continue
            publication = row["publication"]
            evidence = [
                quote for quote in row["evidence"] if verified_quote(quote, publication)
            ]
            event["sources"].append(
                {
                    "news_version_id": row["news_version_id"],
                    "source_news_id": row["source_news_id"],
                    "source_id": publication.get("source_id"),
                    "url": publication.get("url"),
                    "published_at": publication.get("published_at"),
                    "date_guessed": publication.get("date_guessed"),
                    "cluster_id": row["cluster_id"],
                    "evidence": evidence,
                }
            )
        return list(result.values())


def verified_quote(quote, publication):
    field = quote.get("field")
    start, end = quote.get("start"), quote.get("end")
    text = publication.get(field)
    return (
        field in {"title", "body"}
        and isinstance(text, str)
        and type(start) is int
        and type(end) is int
        and 0 <= start < end <= len(text)
        and text[start:end] == quote.get("quote")
    )


def offline_report(args, rows):
    previous = read_json(args.previous) if args.previous else None
    return make_report(rows, previous=previous)


def online_report(args, conn):
    from .ledger import ReviewLedger
    from .review import HTTPSGateway, review_pair

    if args.input or not all((args.ledger, args.max_attempts)):
        raise ValueError("live review requires the database, ledger and max attempts")
    if args.no_budget_cap:
        if args.budget is not None or args.prices is not None:
            raise ValueError("--no-budget-cap cannot be combined with budget or prices")
    elif not all((args.budget, args.prices)):
        raise ValueError("live review requires prices and a budget or --no-budget-cap")
    with conn.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(747102, 2)")
        if not cursor.fetchone()[0]:
            raise ValueError("another event-matching live review is running")
        cursor.execute("""
            SELECT EXISTS (
                SELECT 1 FROM night_event_corpus.heartbeat
                WHERE status IN ('running','idle') AND deadline > now()
            )
        """)
        if cursor.fetchone()[0]:
            raise ValueError("pause extraction before live review on the shared key")
    gateway_url = os.environ.get("NIGHT_LLM_BASE_URL", "")
    key_file = os.environ.get("NIGHT_LLM_API_KEY_FILE")
    if not key_file:
        raise ValueError("NIGHT_LLM_API_KEY_FILE is required")
    previous = read_json(args.previous) if args.previous else None
    with HTTPSGateway(
        gateway_url, Path(key_file).read_text(encoding="utf-8").strip()
    ) as gateway:
        ledger = ReviewLedger(
            args.ledger,
            gateway,
            prices=read_json(args.prices) if args.prices else None,
            max_attempts=args.max_attempts,
            budget=args.budget,
        )
        try:
            report = make_report(
                snapshot(conn),
                previous=previous,
                review=lambda left, right, reason: review_pair(
                    left, right, ledger, escalate_reason=reason
                ),
            )
            report.pop("report_id")
            report["review_ledger"] = ledger.summary()
            report["report_id"] = fingerprint(report)
            return report
        finally:
            ledger.close()


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-env", default="DATABASE_URL")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser(
        "report", help="build a report without writing the corpus"
    )
    report.add_argument(
        "--input", type=Path, help="frozen JSON observations; otherwise read PostgreSQL"
    )
    report.add_argument("--previous", type=Path, help="last report for unchanged pairs")
    report.add_argument("--output", type=Path)
    report.add_argument(
        "--live", action="store_true", help="explicitly enable paid LLM review"
    )
    report.add_argument("--ledger", type=Path)
    report.add_argument("--prices", type=Path)
    report.add_argument("--max-attempts", type=int)
    report.add_argument("--budget")
    report.add_argument(
        "--no-budget-cap", action="store_true", help="explicitly waive the monetary cap"
    )
    commands.add_parser("migrate", help="create additive matching tables and views")
    apply = commands.add_parser("apply", help="apply explicitly approved groups")
    apply.add_argument("--report", type=Path, required=True)
    apply.add_argument("--group", action="append", required=True)
    undo = commands.add_parser("rollback", help="undo a matching application")
    undo.add_argument("application_id")
    return parser.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    try:
        if args.command == "report" and args.input:
            if args.live:
                raise ValueError("live review requires a database snapshot")
            value = offline_report(args, read_json(args.input))
        else:
            with database(args) as conn:
                if args.command == "report":
                    value = (
                        online_report(args, conn)
                        if args.live
                        else offline_report(args, snapshot(conn))
                    )
                else:
                    from . import persistence

                    if args.command == "migrate":
                        persistence.migrate(conn)
                        value = {"status": "migration_applied"}
                    elif args.command == "apply":
                        report = validated_report(read_json(args.report))
                        value = persistence.apply(conn, report, args.group)
                    else:
                        value = persistence.rollback(conn, args.application_id)
        write_json(getattr(args, "output", None), value)
        return 0
    except (OSError, ValueError) as error:
        print(f"Event matching: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
