"""Offline metrics; reference labels never become model inputs."""

import hashlib
import json
from pathlib import Path

from ..contracts import NewsEvent, NewsSnapshot
from ..pipeline import assemble, baseline, write_json


def ratio(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def metrics(examples, predictions):
    matched, modalities, covered = 0, 0, 0
    abstain_correct, abstained, should_abstain = 0, 0, 0
    supported, predicted_facts, recalled, expected_facts = 0, 0, 0, 0
    categories = {}
    for example in examples:
        news = NewsSnapshot.model_validate(example["news"])
        expected = example["expected"]
        event = predictions[news.id]
        predicted = event.event_type
        actual = (
            predicted
            if predicted in expected["event_types"]
            else expected["event_types"][0]
        )
        matched += predicted in expected["event_types"]
        modalities += event.assertion_status in expected["assertion_statuses"]
        for name in {actual, predicted}:
            counts = categories.setdefault(name, [0, 0, 0])
            counts[0] += predicted == name and name == actual
            counts[1] += predicted == name and name != actual
            counts[2] += predicted != name and name == actual
        abstention = event.status == "insufficient_data"
        abstained += abstention
        should_abstain += not expected["answerable"]
        abstain_correct += abstention and not expected["answerable"]
        gold = {(f["field"], f["quote"]) for f in expected["facts"]}
        found = {(f.field, f.quote) for f in event.facts}
        recalled += len(gold & found)
        expected_facts += len(gold)
        predicted_facts += len(found)
        supported += len(gold & found)
        covered += expected["answerable"] and bool(gold & found)
    scores = [
        2 * tp / (2 * tp + fp + fn)
        for tp, fp, fn in categories.values()
        if 2 * tp + fp + fn
    ]
    return {
        "items": len(examples),
        "category_accuracy": ratio(matched, len(examples)),
        "assertion_accuracy": ratio(modalities, len(examples)),
        "category_macro_f1": sum(scores) / len(scores) if scores else None,
        "abstention_precision": ratio(abstain_correct, abstained),
        "abstention_recall": ratio(abstain_correct, should_abstain),
        "answerable_coverage": ratio(covered, len(examples) - should_abstain),
        "exact_reference_fact_precision": ratio(supported, predicted_facts),
        "exact_reference_fact_recall": ratio(recalled, expected_facts),
    }


def evaluate(labels_path: Path, output: Path, predictions_path: Path | None = None):
    if output.exists():
        raise ValueError("refusing to overwrite report")
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    examples = labels["examples"]
    if predictions_path is None:
        predictions = {
            e["news"]["id"]: baseline(NewsSnapshot.model_validate(e["news"]))
            for e in examples
        }
    else:
        predictions = {}
        for line in predictions_path.read_text(encoding="utf-8").splitlines():
            event = NewsEvent.model_validate_json(line)
            if event.news_id in predictions:
                raise ValueError("duplicate prediction")
            predictions[event.news_id] = event
        if set(predictions) != {e["news"]["id"] for e in examples}:
            raise ValueError("predictions must cover the frozen evaluation set exactly")
    from ..contracts import Extraction

    for example in examples:
        news = NewsSnapshot.model_validate(example["news"])
        event = predictions[news.id]
        if event.url != news.url or event.source_ref != f"news:{news.id}":
            raise ValueError("prediction provenance mismatch")
        checked = assemble(
            news,
            Extraction.model_validate(
                event.model_dump(include=set(Extraction.model_fields))
            ),
            event.processing,
        )
        if (
            checked.model_dump(exclude={"processing"})
            != event.model_dump(exclude={"processing"})
            or event.processing.date_guessed != news.date_guessed
        ):
            raise ValueError("prediction derived fields mismatch")
    report = {
        "mode": "baseline" if predictions_path is None else "provided_predictions",
        "labels_sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest(),
        "model_quality": "UNVERIFIED"
        if predictions_path is None
        else "MEASURED_ON_AUTHOR_LABELS",
        "notes": [
            "Exact-reference matching is strict and may miss valid alternative quotes.",
            "Source support does not verify categorization, modality or publisher truth.",
            "Baseline scores do not establish Gemma quality.",
        ],
        "all": metrics(examples, predictions),
    }
    for name, subset in [
        ("control", [e for e in examples if e["split"] == "control"]),
        ("title_only", [e for e in examples if not e["news"]["lead"]]),
    ]:
        report[name] = metrics(subset, predictions)
    report["title_only_control"] = metrics(
        [e for e in examples if e["split"] == "control" and not e["news"]["lead"]],
        predictions,
    )
    write_json(output, report)
    return report
