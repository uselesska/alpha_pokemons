"""Stage-2 preview: disabled/replay only. No CLI route to paid dispatch."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from .. import storage
from .journal import Journal
from .runner import Replay, process_records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["file", "database", "migrate"])
    parser.add_argument("--input", type=Path)
    parser.add_argument("--responses", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dsn-file", type=Path)
    parser.add_argument("--persist", action="store_true")
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100000:
        parser.error("invalid limit")
    if args.persist and args.mode != "database":
        parser.error("persist requires database")
    if (args.persist or args.mode == "migrate") and os.environ.get(
        "EVENT_IMPACT_ENABLED", "0"
    ) != "1":
        parser.exit(2, "event_impact_writes_disabled\n")
    for source in (args.input, args.responses, args.dsn_file):
        if source and args.output and source.resolve() == args.output.resolve():
            parser.error("output must not replace an input")
    connections = []
    try:
        entries = None
        if args.responses:
            loaded = json.loads(args.responses.read_text())
            if (
                loaded["schema_version"] != "impact-light-replay/1"
                or loaded["execution_mode"] != "fixture_replay"
            ):
                raise ValueError("invalid_replay_file")
            entries = loaded["responses"]
        journal = None
        if args.mode == "file":
            if not args.input:
                parser.error("input required")
            data = json.loads(args.input.read_text())
            records = data["records"] if isinstance(data, dict) else data
            if not isinstance(records, list):
                raise ValueError("invalid_records")
            persist = None
        else:
            dsn = (
                args.dsn_file.read_text().strip()
                if args.dsn_file
                else os.environ["EVENT_IMPACT_DATABASE_URL"]
            )
            if args.mode == "migrate":
                writer = storage.connect(dsn, readonly=False)
                connections.append(writer)
                storage.migrate(writer)
                Journal(writer).migrate()
                print('{"event":"light_migration_complete"}')
                return
            reader = storage.connect(dsn, readonly=True)
            connections.append(reader)
            records = storage.corpus_events(reader)
            persist = None
            if args.persist:
                writer = storage.connect(dsn, readonly=False)
                connections.append(writer)
                journal = Journal(writer)

                def persist(rules, light, combined):
                    with writer.transaction():
                        storage.save(writer, rules)
                        journal.save_results(light, combined)

        infer = Replay(entries, journal=journal) if entries is not None else None
        report = process_records(
            records, infer=infer, persist=persist, limit=args.limit
        )
        report["model_quality_verified"] = False
        text = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        if args.output:
            temp = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=args.output.parent, mode="w", encoding="utf-8", delete=False
                ) as stream:
                    temp = Path(stream.name)
                    stream.write(text)
                temp.replace(args.output)
            finally:
                if temp:
                    temp.unlink(missing_ok=True)
        else:
            print(text, end="")
    except Exception as exc:  # noqa: BLE001 -- no credential-bearing error text
        parser.exit(2, "light_failed_" + type(exc).__name__ + "\n")
    finally:
        for connection in reversed(connections):
            connection.close()


if __name__ == "__main__":
    main()
