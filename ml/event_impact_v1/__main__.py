"""Stage 1 CLI: explicit file run or dev-only corpus read; no LLM or publication."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from .contracts import CorpusEvent, DiscoveryResult
from .discovery import discover
from .rules import RULES_FINGERPRINT, RULES_VERSION


def process_records(records, *, cached=None, persist=None, limit=1000):
    counts = dict.fromkeys(
        [
            "hypotheses_ready",
            "no_rule_match",
            "needs_review",
            "invalid",
            "cache_hits",
            "saved",
        ],
        0,
    )
    results = []
    limit_reached = False
    for number, raw in enumerate(records, 1):
        if len(results) >= limit:
            limit_reached = True
            break
        try:
            if isinstance(raw, dict) and "error" in raw:
                raise ValueError("source_integrity_error")
            event = CorpusEvent.model_validate(raw)
            previous = cached(event) if cached else None
            if previous is not None:
                result = DiscoveryResult.model_validate(previous)
                counts["cache_hits"] += 1
            else:
                result = discover(event)
                if persist and persist(result):
                    counts["saved"] += 1
            counts[result.status] += 1
            results.append({"record": number, "result": result.model_dump()})
        except (ValidationError, ValueError, TypeError) as exc:
            counts["invalid"] += 1
            results.append(
                {
                    "record": number,
                    "status": "invalid",
                    "event_id": raw.get("event_id")
                    if isinstance(raw, dict) and isinstance(raw.get("event_id"), str)
                    else None,
                    "reason": "source_integrity_error"
                    if isinstance(raw, dict) and "error" in raw
                    else "invalid_event_or_evidence",
                    "issues": [
                        {"path": list(e["loc"]), "type": e["type"], "message": e["msg"]}
                        for e in exc.errors(include_input=False, include_context=False)
                    ]
                    if isinstance(exc, ValidationError)
                    else [],
                }
            )
    return {
        "schema_version": "event-discovery-report/1",
        "rules_version": RULES_VERSION,
        "counts": counts,
        "llm_requests": 0,
        "limit_reached": limit_reached,
        "records": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["file", "database", "migrate"])
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dsn-file", type=Path)
    parser.add_argument("--persist", action="store_true")
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 100000:
        parser.error("limit must be between 1 and 100000")
    if args.mode != "database" and args.persist:
        parser.error("persist is only valid in database mode")
    if (args.persist or args.mode == "migrate") and os.environ.get(
        "EVENT_IMPACT_ENABLED", "0"
    ) != "1":
        parser.exit(2, "event_impact_writes_disabled\n")
    if args.input and args.output and args.input.resolve() == args.output.resolve():
        parser.error("output must not overwrite the corpus input")
    connections = []
    try:
        if args.mode == "file":
            if not args.input:
                parser.error("file mode requires --input")
            loaded = json.loads(args.input.read_text(encoding="utf-8"))
            records = loaded["records"] if isinstance(loaded, dict) else loaded
            if not isinstance(records, list):
                raise ValueError("invalid_record_container")
            report = process_records(records, limit=args.limit)
            if isinstance(loaded, dict) and "provenance" in loaded:
                report["input_provenance"] = loaded["provenance"]
        else:
            from . import storage

            dsn = (
                args.dsn_file.read_text().strip()
                if args.dsn_file
                else os.environ["EVENT_IMPACT_DATABASE_URL"]
            )
            if args.mode == "migrate":
                writer = storage.connect(dsn, readonly=False)
                connections.append(writer)
                storage.migrate(writer)
                print('{"event":"discovery_migration_complete"}')
                return
            reader = storage.connect(dsn, readonly=True)
            connections.append(reader)
            cache = None
            persist = None
            if args.persist:
                writer = storage.connect(dsn, readonly=False)
                connections.append(writer)
                cache = lambda event: storage.existing(
                    writer, event, RULES_VERSION, RULES_FINGERPRINT
                )
                persist = lambda result: storage.save(writer, result)
            report = process_records(
                storage.corpus_events(reader),
                cached=cache,
                persist=persist,
                limit=args.limit,
            )
        output = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        if args.output:
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=args.output.parent, mode="w", encoding="utf-8", delete=False
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(output)
                temporary.replace(args.output)
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)
        else:
            print(output, end="")
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(2, "discovery_input_or_configuration_error\n")
    except Exception as exc:  # noqa: BLE001 -- never print DSNs or provider/database text
        parser.exit(2, "discovery_failed_" + type(exc).__name__ + "\n")
    finally:
        for connection in reversed(connections):
            connection.close()


if __name__ == "__main__":
    main()
