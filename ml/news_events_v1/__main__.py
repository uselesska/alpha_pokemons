"""Run from checkout root: python -m ml.news_events_v1 --help."""

import argparse
import json
from pathlib import Path

from .contracts import Extraction
from .eval.evaluate import evaluate
from .extractor import Extractor, ProcessingError
from .pipeline import baseline, read_snapshot, to_annotation, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect")
    inspect.add_argument("input", type=Path)
    schema = sub.add_parser("schema")
    schema.add_argument("output", type=Path)
    run = sub.add_parser("run")
    run.add_argument("input", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--live", action="store_true")
    run.add_argument("--limit", type=int, default=5)
    run.add_argument("--run-id")
    run.add_argument("--storage", type=Path, default=Path("ml/.scratch/news-events"))
    score = sub.add_parser("evaluate")
    score.add_argument("output", type=Path)
    score.add_argument(
        "--labels", type=Path, default=Path("ml/news_events_v1/eval/labels.json")
    )
    score.add_argument("--predictions", type=Path)
    args = parser.parse_args()
    extractor = None
    try:
        if args.command == "inspect":
            rows, duplicates = read_snapshot(args.input)
            print(
                json.dumps(
                    {
                        "records": len(rows),
                        "duplicates": duplicates,
                        "empty_lead": sum(not n.lead for n in rows),
                    }
                )
            )
        elif args.command == "schema":
            if args.output.exists():
                parser.error("output already exists")
            write_json(args.output, Extraction.model_json_schema())
        elif args.command == "evaluate":
            print(
                json.dumps(
                    evaluate(args.labels, args.output, args.predictions),
                    ensure_ascii=False,
                )
            )
        else:
            if args.output.exists() or args.limit < 1:
                parser.error("new output path and positive limit required")
            if args.live:
                if not args.run_id or args.limit > 5:
                    parser.error("live requires --run-id and --limit <=5")
                extractor = Extractor(args.storage, run_id=args.run_id, live=True)
            rows, _ = read_snapshot(args.input)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            # Exclusive create, flush each record: preserve partial results if a later item fails.
            with args.output.open("x", encoding="utf-8") as stream:
                for news in rows[: args.limit]:
                    event = extractor.process(news) if extractor else baseline(news)
                    stream.write(event.model_dump_json() + "\n")
                    stream.flush()
                    if extractor:
                        write_json(
                            args.storage / "last-annotation.json", to_annotation(event)
                        )
    except ProcessingError as error:
        detail = f": {error.reason}" if error.reason else ""
        parser.exit(2, f"{error}{detail}\n")
    except (ValueError, OSError):
        parser.exit(2, "invalid input or inaccessible output; inspect local paths\n")
    finally:
        if extractor:
            extractor.close()


if __name__ == "__main__":
    main()
