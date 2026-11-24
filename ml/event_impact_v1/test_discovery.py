"""Focused stage-1 acceptance. Authored scenarios are not independent accuracy labels."""

import copy
import json
import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from ml.event_impact_v1.__main__ import process_records
from ml.event_impact_v1.contracts import CorpusEvent, fingerprint
from ml.event_impact_v1.discovery import discover


def example(
    text,
    *,
    event_id="example",
    version=1,
    modality="occurred",
    subject="Банк России",
    category="monetary_policy",
):
    fact = {"field": "body", "start": 0, "end": len(text), "quote": text}
    source = {
        "source_id": "synthetic_acceptance",
        "url": "https://example.org/test",
        "title": "Синтетический пример для приёмки",
        "body": text,
        "published_at": "2026-11-24T00:00:00+03:00",
        "date_guessed": False,
    }
    return {
        "event_id": event_id,
        "event_version": version,
        "payload": {
            "category": category,
            "subject": subject,
            "modality": modality,
            "event_date_text": None,
            "facts": [fact],
            "uncertainty": [],
        },
        "source_refs": [
            {
                "news_version_id": 1,
                "input_hash": fingerprint(source),
                "evidence": [fact],
                "source": source,
            }
        ],
    }


def channels(record):
    result = discover(CorpusEvent.model_validate(record))
    return result, {h.channel for h in result.hypotheses}


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Банк России повысил ключевую ставку до 15%.",
            {"financing_conditions", "deposit_conditions"},
        ),
        (
            "Банк России снизил ключевую ставку до 10%.",
            {"financing_conditions", "deposit_conditions"},
        ),
        (
            "Банк России сохранил ключевую ставку на уровне 14%.",
            {"financing_conditions", "deposit_conditions"},
        ),
        ("Банк России не повысил ключевую ставку.", set()),
        (
            "Банк России упомянул ключевую ставку в обзоре. Продажи выросли на 5%.",
            set(),
        ),
        ("Банк России: повысится ли ключевая ставка?", set()),
    ],
)
def test_supported_rate_meaning_and_counterexamples(text, expected):
    result, actual = channels(example(text))
    assert actual == expected
    for hypothesis in result.hypotheses:
        assert hypothesis.effect_established is False and hypothesis.effect_size is None
        assert hypothesis.applicability_conditions and hypothesis.realization_conditions
        assert hypothesis.mechanism_basis == "authored_rule_candidate"
        assert hypothesis.review_status == "not_independently_reviewed"


@pytest.mark.parametrize("modality", ["proposed", "forecast"])
def test_proposal_and_forecast_remain_scenarios(modality):
    text = "Банк России: аналитики прогнозируют, что ключевая ставка будет повышена до 15%."
    result, actual = channels(example(text, modality=modality))
    assert actual == {"financing_conditions", "deposit_conditions"}
    assert all(
        h.event_modality == modality
        and any("сценарно" in x for x in h.information_gaps)
        for h in result.hypotheses
    )
    # Same quote must not silently become an occurred measure.
    result, _ = channels(example(text, modality="occurred"))
    assert result.status == "needs_review" and not result.hypotheses


@pytest.mark.parametrize(
    "text,subject,modality,channel",
    [
        (
            "Правительство предлагает повысить импортную пошлину на товар.",
            "Правительство",
            "proposed",
            "foreign_trade_conditions",
        ),
        (
            "Правительство повысило МРОТ.",
            "Правительство",
            "occurred",
            "labour_cost_planning",
        ),
        (
            "Власти приостановили движение по мосту.",
            "Власти",
            "occurred",
            "logistics_continuity",
        ),
        (
            "Цены на газ выросли на 8%.",
            "Цены на газ",
            "occurred",
            "resource_cost_conditions",
        ),
        (
            "Банк России отозвал лицензию у организации.",
            "Банк России",
            "occurred",
            "named_counterparty_continuity",
        ),
    ],
)
def test_other_business_channels(text, subject, modality, channel):
    result, actual = channels(example(text, subject=subject, modality=modality))
    assert actual == {channel}
    for hypothesis in result.hypotheses:
        assert hypothesis.evidence[0].quote == text
        assert hypothesis.target_features and hypothesis.possible_exclusions


def test_preserved_rate_does_not_assert_new_expense_increase():
    result, _ = channels(example("Банк России сохранил ключевую ставку на уровне 14%."))
    assert all(h.trigger_direction == "unchanged" for h in result.hypotheses)
    assert all(h.causal_chain[0].startswith("Сохранение") for h in result.hypotheses)
    assert all(
        any("не доказывает нового роста" in x for x in h.information_gaps)
        for h in result.hypotheses
    )


def test_bad_record_does_not_stop_neighbors_and_no_match_is_not_invalid():
    good = example("Банк России повысил ключевую ставку.")
    bad = copy.deepcopy(good)
    bad["source_refs"][0]["source"]["body"] = "Не тот текст"
    empty = example(
        "Кредитная организация занимает 355 место по активам.",
        subject="Кредитная организация",
        category="other",
    )
    report = process_records([good, bad, empty, good])
    assert report["counts"]["hypotheses_ready"] == 2
    assert report["counts"]["invalid"] == 1 and report["counts"]["no_rule_match"] == 1
    assert (
        report["records"][0]["result"]["artifact_id"]
        == report["records"][3]["result"]["artifact_id"]
    )
    assert report["llm_requests"] == 0


def test_source_date_hash_and_event_version_participate_in_reuse():
    record = example("Банк России повысил ключевую ставку.")
    first = discover(CorpusEvent.model_validate(record))
    assert first == discover(CorpusEvent.model_validate(record))
    for mutate in [
        lambda r: r.update(event_version=2),
        lambda r: r["source_refs"][0]["source"].update(
            published_at="2026-11-23T00:00:00+03:00"
        ),
        lambda r: r["source_refs"][0]["source"].update(source_id="another_source"),
        lambda r: r["source_refs"][0].update(input_hash="a" * 64),
    ]:
        changed = copy.deepcopy(record)
        mutate(changed)
        assert (
            discover(CorpusEvent.model_validate(changed)).artifact_id
            != first.artifact_id
        )


def test_reprint_adds_evidence_without_inventing_second_mechanism():
    record = example("Банк России повысил ключевую ставку.")
    first = discover(CorpusEvent.model_validate(record))
    second = copy.deepcopy(record["source_refs"][0])
    second["news_version_id"] = 2
    second["source"]["url"] = "https://example.org/reprint"
    record["source_refs"].append(second)
    result = discover(CorpusEvent.model_validate(record))
    assert [h.hypothesis_id for h in result.hypotheses] == [
        h.hypothesis_id for h in first.hypotheses
    ]
    assert all(len(h.evidence) == 2 for h in result.hypotheses)
    assert result.artifact_id != first.artifact_id
    reversed_sources = copy.deepcopy(record)
    reversed_sources["source_refs"].reverse()
    assert discover(CorpusEvent.model_validate(reversed_sources)) == result


def test_no_corpus_company_or_network_dependencies():
    script = (
        "import sys; import ml.event_impact_v1.discovery; "
        "assert not any(x.startswith(('ml.night_event_corpus','ml.company','ml.business','httpx')) for x in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_source_integrity_and_modality_are_not_silently_corrected():
    record = example("Банк России повысил ключевую ставку.")
    record["source_refs"][0]["evidence"][0]["end"] = 2
    with pytest.raises(ValidationError):
        CorpusEvent.model_validate(record)
    for modality in ["opinion", "uncertain"]:
        result, _ = channels(
            example("Банк России повысил ключевую ставку.", modality=modality)
        )
        assert result.status == "needs_review" and not result.hypotheses


def test_file_cli_is_reproducible_and_writes_are_disabled_by_default(tmp_path):
    path = tmp_path / "input.json"
    path.write_text(json.dumps([example("Банк России повысил ключевую ставку.")]))
    command = [sys.executable, "-m", "ml.event_impact_v1", "file", "--input", str(path)]
    first = subprocess.check_output(command)
    assert first == subprocess.check_output(command)
    blocked = subprocess.run(
        [sys.executable, "-m", "ml.event_impact_v1", "migrate"],
        env={k: v for k, v in os.environ.items() if k != "EVENT_IMPACT_ENABLED"},
        capture_output=True,
        check=False,
    )
    assert blocked.returncode == 2 and b"writes_disabled" in blocked.stderr


def test_report_explicitly_marks_limited_batch():
    record = example("Банк России повысил ключевую ставку.")
    result = process_records([record, record], limit=1)
    assert result["limit_reached"] is True and len(result["records"]) == 1


def test_fixed_content_examples_against_authored_references():
    from pathlib import Path

    root = Path(__file__).with_name("fixtures")
    examples = json.loads((root / "examples.json").read_text())
    expected = json.loads((root / "reference_expectations.json").read_text())
    assert expected["provenance"]["independent_expert_review"] is False
    report = process_records(examples["records"])
    assert report["counts"]["invalid"] == 0
    results = {row["result"]["event_id"]: row["result"] for row in report["records"]}
    for reference in expected["cases"]:
        result = results[reference["event_id"]]
        assert result["status"] == reference["expected_status"]
        assert {h["channel"] for h in result["hypotheses"]} == set(
            reference["expected_channels"]
        )


def test_cancellation_of_rate_increase_is_not_the_increase_itself():
    result, actual = channels(example("Банк России отменил повышение ключевой ставки."))
    assert result.status == "needs_review" and not actual
    assert "withdrawn_or_corrected_trigger_requires_review" in result.reasons


def test_invalid_record_identifies_event_without_leaking_source_text():
    record = example("Банк России повысил ключевую ставку.", event_id="broken-source")
    record["source_refs"][0]["source"]["body"] = "other"
    report = process_records([record])
    error = report["records"][0]
    assert error["event_id"] == "broken-source" and error["issues"]
    assert record["source_refs"][0]["source"]["body"] not in json.dumps(error)
