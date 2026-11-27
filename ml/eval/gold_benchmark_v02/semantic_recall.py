"""Replay review suggestions and verify an experimental prompt without a gateway."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    assess_event,
    features,
    semantic_context,
)
from ml.fulltext_recommendations.contracts import News
from ml.semantic_feed_v1.rule_recheck import review_suggestion
from ml.semantic_feed_v1.semantic import fingerprint

from .annotation import index, load_lines, write_lines
from .smoke import event_payload

POSITIVE = {"direct", "supported_conditional"}
PROMPT_SUFFIX = """
Раздели три элемента: наблюдаемый признак компании, экономический канал и условия его реализации.
Условный вердикт допустим только при доказанном основном канале и конкретном действии для проверки.
Отметь неизвестные сроки договора, данные о зарплатах или условия расчётов явно.
Признак ВЭД без подтверждённой валютной экспозиции — основание для проверки гипотезы.
Не выводи из него валюту договора, направление торговли, финансовый эффект или размер ущерба.
Прогноз остаётся прогнозом. Сохранение ставки не означает роста расходов.
Используй только точные идентификаторы доказательств, переданные во входе.
""".strip()


class FirstRequest(Exception):
    pass


def capture_prompt_pair(item, event, observed):
    class Capture:
        body = None

        def complete(self, body):
            self.body = deepcopy(body)
            raise FirstRequest

    capture = Capture()
    try:
        assess_event(item, event, observed, capture)
    except FirstRequest:
        pass
    control = capture.body
    experiment = deepcopy(control)
    experiment["messages"][0]["content"] += "\n" + PROMPT_SUFFIX
    return control, experiment


def events_by_id(handoff, candidate, articles):
    original = load_lines(handoff / "stage_inputs/observed/events.jsonl")
    events = {r["gold_event_id"]: (r["news_key"], r) for r in original}
    for review in load_lines(candidate / "article_review.jsonl"):
        key = review["news_key"]
        row = articles[int(key.split(":")[-1])]
        if row["input_hash"] != review["input_hash"]:
            raise ValueError(f"source version mismatch: {key}")
        payload = row["payload"]
        for event in review["events"]:
            spans = [
                {**span, "quote": payload[span["field"]][span["start"] : span["end"]]}
                for span in event["evidence"]
            ]
            events[key + ":" + event["local_event_id"]] = (
                key,
                {
                    "evidence": spans,
                    "assertion_status": event["modality"],
                    "event_type": event["event_type"],
                    "subject": " ".join(
                        event[k] for k in ("actor", "action", "object")
                    ),
                },
            )
    return events


def replay(cohort, handoff, candidate, snapshot_file, baseline_dir):
    manifest = json.loads((cohort / "manifest.json").read_bytes())
    for name in ("pair_selection.jsonl", "evaluator_only.jsonl"):
        if (
            sha256((cohort / name).read_bytes()).hexdigest()
            != manifest["fingerprints"][name]
        ):
            raise ValueError(f"cohort fingerprint mismatch: {name}")
    pairs = load_lines(cohort / "pair_selection.jsonl")
    labels = index(load_lines(cohort / "evaluator_only.jsonl"), "pair_id")
    saved_results = []
    for path in sorted(baseline_dir.glob("case-*-0.result.json")):
        result = json.loads(path.read_bytes())
        ordinal = int(path.name.split("-")[1])
        receipt = json.loads(
            (baseline_dir / f"{ordinal * 3:02}-01.reserved.json").read_bytes()
        )
        if receipt["input_id"] != result["case"]:
            raise ValueError(f"baseline receipt identity mismatch: {path.name}")
        saved_results.append({**result, "request_sha256": receipt["body_fingerprint"]})
    baseline = index(saved_results, "case")
    keys = index(pairs, "pair_id").keys()
    if len(keys) != 72 or keys != labels.keys() or keys != baseline.keys():
        raise ValueError(
            "the cohort, evaluator and baseline must contain the same 72 pairs"
        )
    snapshot = json.loads(snapshot_file.read_bytes())
    articles = index(snapshot["news"], "id")
    profiles = index(snapshot["profiles"], "company_id")
    events = events_by_id(handoff, candidate, articles)
    results = []
    for pair in pairs:
        key, record = events[pair["gold_event_id"]]
        profile = profiles[pair["company_id"]]
        if (
            key != pair["news_key"]
            or fingerprint(profile) != pair["profile_fingerprint"]
        ):
            raise ValueError("frozen pair identity mismatch")
        payload = articles[int(key.split(":")[-1])]["payload"]
        news = News.model_validate(payload)
        event = event_payload(record, {"payload": payload})
        item = SimpleNamespace(
            company_id=pair["company_id"],
            news=news,
            company_profile=profile,
            pipeline_version=PREPARED_PIPELINE_VERSION,
        )
        observed = features(profile)
        context = semantic_context(item, event, observed)
        control, experiment = capture_prompt_pair(item, event, observed)
        system = experiment["messages"][0]["content"]
        experiment["messages"][0]["content"] = control["messages"][0]["content"]
        if control != experiment or control["reasoning_effort"] != "low":
            raise ValueError("unexpected settings difference from the GLM low control")
        experiment["messages"][0]["content"] = system
        pair_id = pair["pair_id"]
        request_hash = fingerprint(control)
        if request_hash != baseline[pair_id]["request_sha256"]:
            raise ValueError(
                f"control request differs from the original paid request: {pair_id}"
            )
        results.append(
            {
                "pair_id": pair_id,
                "event_type": event["event_type"],
                "baseline_decision": baseline[pair_id]["decision"],
                "review_suggestion": review_suggestion(context),
                "has_profile_payment_currency": profile["derived"]["payments"][
                    "currency"
                ]
                is not None,
                "exposes_currency_to_semantic": any(
                    row["path"].split(".")[-1] in {"currency", "settlement_currency"}
                    and row.get("value") is not None
                    for row in context["company_features"]
                ),
                "control_request_sha256": request_hash,
                "experiment_request_sha256": fingerprint(experiment),
            }
        )
    added = [
        row
        for row in results
        if row["review_suggestion"] and row["baseline_decision"] not in POSITIVE
    ]
    relevant = [row for row in results if row["event_type"] == "currency"]
    return results, {
        "pairs": len(results),
        "retained_positive": sum(
            row["baseline_decision"] in POSITIVE for row in results
        ),
        "retained_positive_labels": dict(
            Counter(
                labels[row["pair_id"]]["semantic_label"]
                for row in results
                if row["baseline_decision"] in POSITIVE
            )
        ),
        "additional_reviews": len(added),
        "additional_review_labels": dict(
            Counter(labels[row["pair_id"]]["semantic_label"] for row in added)
        ),
        "additional_review_kinds": dict(
            Counter(row["review_suggestion"]["kind"] for row in added)
        ),
        "currency_pairs": len(relevant),
        "profiles_with_currency": sum(
            profiles[uid]["derived"]["payments"]["currency"] is not None
            for uid in {r["company_id"] for r in pairs}
        ),
        "currency_pairs_with_feature": sum(
            row["exposes_currency_to_semantic"] for row in relevant
        ),
        "prompt_only_request_comparisons": len(results),
        "exact_control_request_matches": len(results),
        "paid_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cohort", "handoff", "candidate", "snapshot", "baseline", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rows, summary = replay(
        args.cohort, args.handoff, args.candidate, args.snapshot, args.baseline
    )
    args.output.mkdir()
    write_lines(args.output / "pair_replay.jsonl", rows)
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
