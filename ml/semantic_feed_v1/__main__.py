"""Discover from a saved corpus, optionally replay selected semantic pairs offline."""

import argparse
import json

from ml.workflow_inspector_v1.pipeline import Pipeline

from .service import SemanticService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="snapshot-glm")
    parser.add_argument("--company", required=True)
    parser.add_argument("--replay", nargs="*", default=[])
    args = parser.parse_args()
    service = SemanticService(Pipeline())
    run = service.discovery(args.corpus, args.company)
    if args.replay:
        service.prepare(run["run_id"], args.replay)
        run = service.process(service.load(run["run_id"]), args.replay)
    print(
        json.dumps(
            {k: run[k] for k in ("run_id", "coverage", "progress", "errors")},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
