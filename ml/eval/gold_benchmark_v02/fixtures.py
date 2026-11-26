"""Synthetic, typed card regressions for the existing deterministic Gate."""

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from ml.business_analysis_v1.contracts import ClaimV2, ContextV2, DraftV2, Evidence, Gap
from ml.business_analysis_v1.gate_v5 import GATE_VERSION, build_saved_overlay, verify_v5
from ml.semantic_feed_v1.semantic import fingerprint

from .annotation import load_lines
from .synthetic import adapt_company, adapt_news
from .telemetry import Stage, Telemetry

FIXTURE_VERSION = "gold-benchmark-fixture/0.2"

# Relevance, mechanism, conditional consequence, and the role's action.
ANALYSIS = {
    "G01": (
        "У СтройКонтура кредит привязан к ключевой ставке.",
        "Пересмотр по формуле договора может передать повышение ставки в проценты.",
        "Кредитные расходы могут вырасти после пересмотра.",
        "Проверьте формулу договора, дату пересмотра и сценарий процентных расходов.",
    ),
    "G02": (
        "У ЭлектроПрома есть плавающий кредит, а формула ставки неизвестна.",
        "Если договор учитывает решение регулятора, пересмотр может изменить ставку.",
        "Возможное изменение расходов зависит от условий кредита.",
        "Уточните базу расчёта и дату пересмотра.",
    ),
    "G03": (
        "РыбаМаркет оплачивает поставки рыбы из Чили в долларах.",
        "Курс может изменить рублёвый эквивалент неоплаченных счетов в долларах.",
        "Бюджет закупок может измениться при сохранении долларовой экспозиции.",
        "Сверьте валюту, сроки платежей и доступные условия хеджирования.",
    ),
    "G04": (
        "ТопливоТрейд получает оплату за экспорт дизеля в долларах.",
        "Курс меняет рублёвый эквивалент валютного поступления в момент пересчёта.",
        "Влияние на итоговый денежный поток зависит от валютных расходов и хеджирования.",
        "Проверьте валютные расходы, хеджирование и даты поступлений.",
    ),
    "G05": (
        "РыбаМаркет ввозит рыбу через Владивосток.",
        "Объявленная остановка может затронуть оформление импортных контейнеров в этом порту.",
        "Сроки отдельных поставок могут измениться, если контейнер попадёт на период остановки.",
        "Уточните затронутые грузы, сроки и альтернативные маршруты.",
    ),
    "G06": (
        "У ЭлектроПрома есть работники на прежнем минимуме.",
        "После вступления закона в силу часть начислений может подпадать под новый минимум.",
        "Изменение фонда оплаты зависит от применимости нормы к конкретным работникам.",
        "Проверьте начисления двадцати работников на старом минимуме и применимость нового порога.",
    ),
    "G07": (
        "СтройКонтур закупает цемент.",
        "Если предложение реализуется в ценах поставщиков, условия закупки могут измениться.",
        "Бюджет закупок зависит от фактических предложений и действующих договоров.",
        "Проверьте договоры и пересчитайте условный сценарий закупок.",
    ),
    "G08": (
        "ТопливоТрейд закупает дизель по рыночной цене и продаёт по фиксированной.",
        "Удорожание закупки при прежней цене продажи может сжать маржу.",
        "Размер возможного снижения маржи зависит от закупок по новым ценам.",
        "Пересчитайте сценарий маржи на фактических объёмах и закупочных ценах.",
    ),
    "G09": (
        "РитейлПлюс торгует продуктами в розницу.",
        "Рыночная динамика служит ориентиром для проверки ассортимента и запасов.",
        "Потребность изменить закупки зависит от собственного спроса сети.",
        "Сопоставьте динамику собственных продаж и запасов с рынком.",
    ),
    "G10": (
        "В сообщении об остановке завода прямо назван ЭлектроПром.",
        "Остановка может сместить график поставок, зависящих от этого завода.",
        "Изменение отгрузок зависит от запасов и доступной резервной мощности.",
        "Проверьте график отгрузок и доступность резервных мощностей.",
    ),
    "G11": (
        "ТопливоТрейд поставляет дизель в Турцию.",
        "Если ограничение касается поставок компании, исполнение экспортных договоров может измениться.",
        "Риск для сроков поставки и оплаты зависит от сферы действия ограничения.",
        "Проверьте применимость ограничения, экспортные договоры и график платежей.",
    ),
    "G12": (
        "ЭлектроПром закупает комплектующие в Китае.",
        "Если пошлина охватывает конкретный товар, её влияние зависит от стороны, несущей расходы.",
        "Закупочные затраты могут измениться в пределах затронутых поставок.",
        "Проверьте товарные коды и договорную ответственность за пошлину.",
    ),
    "G13": (
        "У РыбаМаркета поставки через Владивосток, где отменили объявленную остановку.",
        "Если порт подтвердит текущие слоты, отмена остановки позволит пересмотреть план поставок.",
        "План следует уточнять по доступности слотов для фактических грузов.",
        "Подтвердите текущие слоты и обновите график поставок.",
    ),
    "G14": (
        "ЛизингСервис привлекает кредит с плавающей ставкой.",
        "Прогноз может служить входом в сценарий, а условия кредита изменятся по договору.",
        "Влияние на расходы остаётся неопределённым до решения регулятора и пересмотра.",
        "Обновите сценарий без изменения фактической ставки до решения регулятора.",
    ),
    "G15": (
        "РитейлПлюс подтвердил участие своих магазинов в обмене монет.",
        "Для участия может потребоваться уточнение процессов кассы и документооборота.",
        "Практические изменения зависят от процедур конкретных магазинов.",
        "Уточните кассовые процедуры и необходимые документы.",
    ),
    "G16": (
        "РыбаМаркет ввозит рыбу из Чили, о которой говорится в неподтверждённом сообщении.",
        "Ограничение могло бы затронуть поставки только при официальном подтверждении и применимости.",
        "Фактические изменения условий поставок пока неизвестны.",
        "Проверьте официальный источник и условия текущих поставок.",
    ),
}
OBSERVATION = {
    "G01": "привязкой к ключевой ставке",
    "G02": "кредит плавающий",
    "G03": "Импортирует рыбу из Чили",
    "G04": "Экспортирует дизель в Турцию",
    "G05": "через порт Владивосток",
    "G06": "получают старый МРОТ",
    "G07": "закупает цемент",
    "G08": "закупает дизель по рыночной цене",
    "G09": "activity",
    "G10": "name",
    "G11": "Экспортирует дизель в Турцию",
    "G12": "Импортирует комплектующие из Китая",
    "G13": "через порт Владивосток",
    "G14": "кредит с плавающей ставкой",
    "G15": "участвует в акции обмена монет",
    "G16": "Импортирует рыбу из Чили",
}


@dataclass(frozen=True)
class Mutation:
    suffix: str
    defect: str
    path: str
    replacement: str
    gate_codes: tuple[str, ...] = ()


QUOTE = ("assertion_changed", "unsupported_fact")
CATEGORICAL = ("categorical_inference",)
NUMERIC = ("numeric_inference",)
ASSERTION = ("assertion_changed",)

# Each entry changes precisely one field. Zero findings means a deliberate
# Critic fixture, not evidence that the inaccurate claim is acceptable.
MUTATIONS = {
    "G01": (
        Mutation(
            "bad",
            "wrong_numeric",
            "confirmed_facts.0.text",
            "Регулятор повысил ключевую ставку с 12% до 18% годовых.",
            QUOTE,
        ),
    ),
    "G02": (
        Mutation(
            "bad",
            "unsupported_amount",
            "consequences.0.text",
            "Процентные расходы могут вырасти на 20 млн рублей.",
            NUMERIC,
        ),
        Mutation(
            "bad_certainty",
            "categorical_inference",
            "consequences.0.status",
            "supported",
            CATEGORICAL,
        ),
    ),
    "G03": (
        Mutation(
            "bad",
            "wrong_exposure",
            "mechanism.0.text",
            "Курс может изменить рублёвый эквивалент неоплаченных счетов в юанях.",
        ),
        Mutation(
            "bad_amount",
            "unsupported_amount",
            "consequences.0.text",
            "Цена закупки может вырасти на 11,1%.",
            NUMERIC,
        ),
        Mutation(
            "bad_certainty",
            "categorical_inference",
            "consequences.0.status",
            "supported",
            CATEGORICAL,
        ),
    ),
    "G04": (
        Mutation(
            "bad",
            "categorical_inference",
            "consequences.0.status",
            "supported",
            CATEGORICAL,
        ),
        Mutation(
            "bad_amount",
            "unsupported_amount",
            "consequences.0.text",
            "Чистая прибыль может вырасти на 11,1%.",
            NUMERIC,
        ),
    ),
    "G05": (
        Mutation(
            "bad",
            "unsupported_specificity",
            "consequences.0.text",
            "Сроки всех поставок компании могут измениться при остановке контейнерной обработки в этом порту.",
        ),
        Mutation(
            "bad_modality",
            "modality_error",
            "confirmed_facts.0.assertion_status",
            "occurred",
            ASSERTION,
        ),
    ),
    "G06": (
        Mutation(
            "bad",
            "wrong_scope",
            "mechanism.0.text",
            "После вступления закона в силу начисления всех работников могут подпадать под новый минимум.",
        ),
        Mutation(
            "bad_amount",
            "unsupported_amount",
            "consequences.0.text",
            "Индивидуальные начисления могут вырасти на 5000 рублей.",
            NUMERIC,
        ),
    ),
    "G07": (
        Mutation(
            "bad",
            "modality_error",
            "confirmed_facts.0.assertion_status",
            "occurred",
            ASSERTION,
        ),
    ),
    "G08": (
        Mutation(
            "bad",
            "unsupported_amount",
            "consequences.0.text",
            "Маржа может снизиться ровно на 15 процентных пунктов.",
            NUMERIC,
        ),
    ),
    "G09": (
        Mutation(
            "bad",
            "wrong_scope",
            "consequences.0.text",
            "Выручка компании уже снизилась на те же восемь процентов.",
        ),
    ),
    "G10": (
        Mutation(
            "bad",
            "wrong_entity",
            "confirmed_facts.0.text",
            "СтройКонтур объявил, что его основной завод остановится на 5 дней для внепланового ремонта.",
            QUOTE,
        ),
    ),
    "G11": (
        Mutation(
            "bad",
            "event_mixing",
            "confirmed_facts.0.text",
            "В Китае введена пошлина на экспорт электрических комплектующих в размере 5%.",
            QUOTE,
        ),
    ),
    "G12": (
        Mutation(
            "bad",
            "categorical_inference",
            "consequences.0.status",
            "supported",
            CATEGORICAL,
        ),
        Mutation(
            "bad_amount",
            "unsupported_amount",
            "consequences.0.text",
            "Затраты компании могут вырасти на 5%.",
            NUMERIC,
        ),
    ),
    "G13": (
        Mutation(
            "bad",
            "stale_event",
            "mechanism.0.text",
            "Если порт подтвердит текущие слоты, продолжающаяся остановка потребует пересмотреть план поставок.",
        ),
    ),
    "G14": (
        Mutation(
            "bad",
            "modality_error",
            "confirmed_facts.0.assertion_status",
            "occurred",
            ASSERTION,
        ),
        Mutation(
            "bad_actor",
            "wrong_entity",
            "confirmed_facts.0.text",
            "Регулятор допустил снижение ключевой ставки на 2 процентных пункта в следующем квартале.",
            QUOTE,
        ),
    ),
    "G15": (
        Mutation(
            "bad",
            "wrong_event_type",
            "confirmed_facts.0.text",
            "Банк России повысил ключевую ставку из-за монетной акции.",
            QUOTE,
        ),
    ),
    "G16": (
        Mutation(
            "bad",
            "modality_error",
            "confirmed_facts.0.assertion_status",
            "occurred",
            ASSERTION,
        ),
    ),
}


@dataclass(frozen=True)
class Fixture:
    id: str
    source_case_id: str
    context: ContextV2
    draft: DraftV2
    profile: dict
    mutation: Mutation | None = None


def _gate(fixture):
    overlay = build_saved_overlay(fixture.context, fixture.draft)
    return verify_v5(
        fixture.context, fixture.draft, profile=fixture.profile, overlay=overlay
    )


def _indexed(path, key):
    rows = load_lines(path)
    index = {row[key]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError(f"duplicate synthetic key in {path.name}")
    return index


def _good_case(case, raw_news, event, raw_company):
    if (
        raw_news["dataset"] != "synthetic"
        or raw_company["scope"] != "synthetic_controlled"
        or event["review_status"] != "synthetic_specified"
        or case["format"] != "content_fixture_not_runtime_schema"
        or case["split"] != raw_news["split"]
        or case["split"] != event["split"]
    ):
        raise ValueError(
            "fixture inputs must come from the controlled synthetic benchmark"
        )
    adapted_news, adapted_company = adapt_news(raw_news), adapt_company(raw_company)
    news = adapted_news["payload"]
    company_id = adapted_company["runtime_company_id"]
    facts = []
    for index, row in enumerate(event["evidence"]):
        if (
            row["field"] not in {"title", "body"}
            or not 0 <= row["start"] < row["end"] <= len(news[row["field"]])
            or (news[row["field"]][row["start"] : row["end"]] != row["quote"])
        ):
            raise ValueError(f"invalid evidence span in {case['case_id']}")
        facts.append(
            Evidence(
                id=f"news:{news['id']}:fact:{index}",
                kind="news",
                text=row["quote"],
                assertion_status=event["assertion_status"],
                source={
                    "ref": f"news:{news['id']}",
                    "url": news["url"],
                    "body_sha256": raw_news["body_sha256"],
                    **row,
                },
            )
        )
    if not facts:
        raise ValueError(f"no event evidence in {case['case_id']}")
    prefix = case["case_id"].split("_")[0]
    selector = OBSERVATION[prefix]
    if selector in {"activity", "name"}:
        feature_id, quote = f"profile:{company_id}:{selector}", raw_company[selector]
        source = {
            "field": selector,
            "source_row_fingerprint": adapted_company["source_row_fingerprint"],
        }
    else:
        matches = [
            fact
            for fact in adapted_company["synthetic_facts"]
            if fact["kind"] == "observation" and selector in fact["quote"]
        ]
        if len(matches) != 1:
            raise ValueError(f"expected a unique company observation for {prefix}")
        observed = matches[0]
        feature_id, quote, source = (
            observed["id"],
            observed["quote"],
            observed["source"],
        )
    feature = Evidence(
        id=feature_id,
        kind="company",
        text=quote,
        source={
            **source,
            "ref": f"profile:{company_id}",
            "scope": "synthetic_controlled",
        },
    )
    gap = Gap(
        id="case:effect",
        explanation="Размер эффекта и условия конкретной сделки требуют проверки.",
    )
    context = ContextV2(
        company_id=company_id,
        news_id=news["id"],
        role=case["role"],
        event_type=event["event_type"],
        facts=facts,
        company_features=[feature],
        bank_position=[],
        data_gaps=[gap.explanation],
        hypotheses=[],
        gaps=[gap],
    )
    relevance, mechanism, consequence, action = ANALYSIS[prefix]

    def claim(text, status="hypothesis"):
        return ClaimV2(
            text=text,
            status=status,
            evidence_ids=[facts[0].id, feature.id],
            feature_ids=[feature.id],
        )

    draft = DraftV2(
        confirmed_facts=[
            ClaimV2(
                text=f.text,
                evidence_ids=[f.id],
                status="supported",
                assertion_status=f.assertion_status,
            )
            for f in facts
        ],
        personalized_conclusions=[claim(relevance)],
        mechanism=[claim(mechanism)],
        consequences=[claim(consequence)],
        risks=[],
        opportunities=[],
        actions=[claim(action, "question")],
        bank_view=[],
        assumptions=[],
        data_gaps=[gap.explanation],
        outcome="substantive_analysis",
        acknowledged_gap_ids=[gap.id],
        uncertainty=[gap.explanation],
        refusal=None,
    )
    return Fixture(
        case["case_id"],
        case["case_id"],
        context,
        draft,
        adapted_company["runtime_projection"],
    )


def _mutated(good, mutation):
    fields = good.draft.model_dump()
    section, index, field = mutation.path.split(".")
    claim = fields[section][int(index)]
    if claim[field] == mutation.replacement:
        raise ValueError(f"mutation {mutation.path} must change its field")
    claim[field] = mutation.replacement
    prefix = good.id.split("_")[0]
    return Fixture(
        f"{prefix}_{mutation.suffix}",
        f"{prefix}_bad",
        good.context,
        DraftV2.model_validate(fields),
        good.profile,
        mutation,
    )


def build_fixtures(benchmark: Path):
    source = benchmark / "inputs" / "synthetic"
    target = benchmark / "ground_truth" / "synthetic"
    news = _indexed(source / "news.jsonl", "news_key")
    companies = _indexed(source / "companies.jsonl", "company_id")
    events = _indexed(target / "events.jsonl", "gold_event_id")
    cases = _indexed(source / "card_cases.jsonl", "case_id")
    contexts = _indexed(source / "card_contexts.jsonl", "context_id")
    expected_cases = {
        f"{prefix}_{variant}" for prefix in ANALYSIS for variant in ("good", "bad")
    }
    if cases.keys() != expected_cases or ANALYSIS.keys() != MUTATIONS.keys():
        raise ValueError("synthetic card case inventory changed")

    fixtures = []
    for prefix in ANALYSIS:
        case = cases[f"{prefix}_good"]
        reference_bad = cases[f"{prefix}_bad"]
        context = contexts[case["context_id"]]
        if any(
            case[key] != reference_bad[key]
            for key in ("company_id", "role", "gold_event_id", "context_id")
        ):
            raise ValueError(f"good/bad context mismatch for {prefix}")
        if context["context_kind"] != "synthetic_card_stage_context" or any(
            context[key] != case[key] for key in ("company_id", "role")
        ):
            raise ValueError(f"synthetic role context mismatch for {prefix}")
        event = events[case["gold_event_id"]]
        good = _good_case(
            case, news[event["news_key"]], event, companies[case["company_id"]]
        )
        if findings := _gate(good):
            raise ValueError(f"good fixture {good.id} rejected by Gate: {findings!s}")
        fixtures.append(good)
        fixtures.extend(_mutated(good, mutation) for mutation in MUTATIONS[prefix])
    return fixtures


def runtime_fixture(fixture):
    payload = {
        "context": fixture.context.model_dump(),
        "draft": fixture.draft.model_dump(),
        "fixture_version": FIXTURE_VERSION,
    }
    revision = fingerprint(payload)
    return {**payload, "fixture_id": "fx-" + revision[:20], "revision_id": revision}


def check_fixtures(fixtures):
    rows = []
    for fixture in fixtures:
        mutation = fixture.mutation
        started = datetime.now(UTC)
        clock = perf_counter()
        findings = [finding.model_dump() for finding in _gate(fixture)]
        elapsed_ms = (perf_counter() - clock) * 1000
        finished = datetime.now(UTC)
        expected = (
            {(code, mutation.path.rsplit(".", 1)[0]) for code in mutation.gate_codes}
            if mutation
            else set()
        )
        observed = {(row["code"], row["path"]) for row in findings}
        stage = "good" if mutation is None else "gate" if expected else "critic"
        runtime = runtime_fixture(fixture)
        rows.append(
            {
                "fixture_id": fixture.id,
                "source_case_id": fixture.source_case_id,
                "runtime_fixture_id": runtime["fixture_id"],
                "revision_id": runtime["revision_id"],
                "stage": stage,
                "defect": mutation.defect if mutation else None,
                "mutation_path": mutation.path if mutation else None,
                "gate_result": "rejected" if findings else "passed",
                "expected_gate_findings": [
                    {"code": code, "path": path} for code, path in sorted(expected)
                ],
                "gate_findings": findings,
                "gate_as_expected": expected == observed,
                "gate_started_at": started.isoformat(),
                "gate_finished_at": finished.isoformat(),
                "gate_duration_ms": elapsed_ms,
                "critic": {"status": "not_started", "reason": "llm_not_authorized"},
                "cascade": {"status": "not_started", "reason": "critic_not_run"},
            }
        )
    return {
        "fixture_version": FIXTURE_VERSION,
        "gate_version": GATE_VERSION,
        "good": sum(row["stage"] == "good" for row in rows),
        "gate_bad": sum(row["stage"] == "gate" for row in rows),
        "critic_only": sum(row["stage"] == "critic" for row in rows),
        "matched_gate_expectations": sum(row["gate_as_expected"] for row in rows),
        "rows": rows,
    }


def write_fixtures(fixtures, output):
    inventory = check_fixtures(fixtures)
    output.mkdir(parents=True)
    (output / "inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    runtime = sorted(
        (runtime_fixture(fixture) for fixture in fixtures),
        key=lambda row: row["fixture_id"],
    )
    with (output / "fixtures.jsonl").open("x", encoding="utf-8") as file:
        for row in runtime:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    stages = []
    for row in inventory["rows"]:
        case = row["runtime_fixture_id"]
        stages.extend(
            [
                Stage(
                    stage_id=f"gate:{case}",
                    input_id=case,
                    stage="gate",
                    state="completed",
                    started_at=datetime.fromisoformat(row["gate_started_at"]),
                    finished_at=datetime.fromisoformat(row["gate_finished_at"]),
                    local_latency_ms=row["gate_duration_ms"],
                    cache_lookup="not_applicable",
                ),
                Stage(
                    stage_id=f"critic:{case}",
                    input_id=case,
                    stage="critic",
                    state="not_started",
                    reason=row["critic"]["reason"],
                    cache_lookup="not_applicable",
                ),
            ]
        )
    ledger = Telemetry(stages=stages, attempts=[], jobs=[], cards=[])
    with (output / "telemetry.json").open("x", encoding="utf-8") as file:
        json.dump(
            {"records": ledger.model_dump(mode="json"), "summary": ledger.summary()},
            file,
            ensure_ascii=False,
            indent=2,
        )
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fixtures = build_fixtures(args.benchmark)
    inventory = write_fixtures(fixtures, args.output)
    return 0 if all(row["gate_as_expected"] for row in inventory["rows"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
