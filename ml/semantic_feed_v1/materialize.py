"""Publish checked experimental traces to the existing local Inspector, offline."""

import json
from pathlib import Path

from ml.workflow_inspector_v1.pipeline import Pipeline

from .experiment import STORAGE as EXPERIMENT
from .service import STORAGE, SemanticService


def main():
    traces = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (EXPERIMENT / "cache").glob("*.json")
    ]
    high = {
        r["context"]["pair_id"]: r
        for r in traces
        if r["identity"]["request"].get("reasoning_effort") == "high"
    }
    for source in (EXPERIMENT / "cache").glob("*.json"):
        destination = STORAGE / "cache" / source.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.read_bytes() != source.read_bytes():
                raise ValueError("immutable cache collision")
        else:
            with destination.open("xb") as handle:
                handle.write(source.read_bytes())
    service = SemanticService(Pipeline())
    summaries = []
    for uid in ("U_102920", "U_111822", "U_19717", "U_27148"):
        run = service.discovery("snapshot-glm", uid)
        selected = [p["pair_id"] for p in run["pairs"] if p["pair_id"] in high]
        if selected:
            run = service.prepare(run["run_id"], selected)
            service.process(run, selected)
            if run["progress"]["cache_hits"] != len(selected):
                raise ValueError("Inspector replay identity mismatch")
        run["experiment"] = {
            "origin": "saved real GLM high responses + separate AI-assisted review",
            "independent_human": False,
            "new_inference_attempts": 0,
            "historical_experiment": "continuation-20261024",
        }
        service.save(run)
        summaries.append(
            {
                "company_id": uid,
                "run_id": run["run_id"],
                "replayed": len(selected),
                "baseline_cards": len(run["comparison"]["baseline"]),
                "economic_cards": len(run["comparison"]["economic/2"]),
                "supported_cards": len(run["feed"]),
                "topics": sorted({c["event_type"] for c in run["feed"]}),
                "decisions": run.get("decision_counts", {}),
                "guard_unavailable": run.get("guard_unavailable", 0),
            }
        )
    output = Path(__file__).with_name("reports") / "continuation/inspector-runs.json"
    with output.open("x", encoding="utf-8") as handle:
        json.dump(summaries, handle, ensure_ascii=False, indent=2)
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
