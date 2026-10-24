"""Offline blind review, then reveal and compare frozen Gate/Critic decisions."""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

from pydantic import ValidationError

from .contracts import ContextV2, Draft, DraftV2, parse_context
from .engine import verify

HERE = Path(__file__).parent
ROOT = HERE.parent / ".scratch/ml-quality-research"
SCORES = (
    "facts",
    "evidence",
    "features",
    "mechanism",
    "uncertainty",
    "role",
    "utility",
)
REFUSAL = ("link_absent", "conditional_possible", "invented_reasons", "gaps_explained")
ANALYTICAL = (
    "personalized_conclusions",
    "mechanism",
    "consequences",
    "risks",
    "opportunities",
    "actions",
    "bank_view",
)
ORIGINS = ("news", "company", "external", "scenario", "model_forecast", "technical_id")
SELECTION = (
    ("ml034-gemma-pilot", "quality-A1"),
    ("ml034-gemma-pilot", "quality-C1"),
    *(
        ("ml034-gemma-main", f"quality-{x}")
        for x in ("A2", "A4", "B1", "C2", "C3", "B3")
    ),
    ("ml034-glm-low-pilot", "quality-A1"),
    ("ml034-glm-low-pilot", "quality-C1"),
    *(
        ("ml034-glm-main", f"quality-{x}")
        for x in ("A2", "A3", "A4", "B2", "C2", "C3", "C4")
    ),
    ("ml034-critic-final", "quality-T1"),
    ("ml034-critic-final", "quality-T2"),
    ("ml034-glm-targeted-prompt", "quality-T3"),
    ("ml034-glm-targeted-prompt", "quality-T4"),
    ("ml033c-B", "expanded-01"),
    ("ml033c-B", "expanded-02"),
    ("ml034-glm-pilot", "quality-A1"),
)
RUBRIC = """# Независимая оценка бизнес-аналитики — ML-03.5

Не открывайте SEALED_KEY_035.json и предыдущий отчёт до первичной оценки.
Модели, Gate и Critic скрыты. Подбор целевой, не случайная оценка всей популяции.
Факты ниже — доступные источники, а не гарантия истинности интерпретации модели.
Ответы сохранены точно; пустой ответ показан как пустой блок.

Заполните JSON-блок human-review в каждом случае. Не меняйте исходные материалы.
reviewer: ваше имя/псевдоним; independent_human: true только при самостоятельной
человеческой оценке без подстановки оценок LLM. decision: accept_analysis,
accept_refusal либо revise. kind: analysis, refusal либо empty.
structural_valid и semantic_valid: true/false после проверки ссылок/формата и смысла.
blockers: список объектов {"type":"structural|semantic","detail":"описание"}.
Любая блокирующая ошибка требует revise независимо от суммы баллов.

Аналитика: семь оценок 0–2 — facts (фактическая корректность), evidence (доказательства),
features (применимость признаков), mechanism (экономический механизм), uncertainty
(неопределённость), role (соответствие роли), utility (практическая полезность).
0: неверно/отсутствует; 1: частично, существенные ограничения; 2: обоснованно и полезно.
Максимум 14, автоматического проходного балла нет. Для отказа scores оставьте null.
Отказ: четыре отдельных bool — link_absent (связи действительно нет),
conditional_possible (полезен условный анализ), invented_reasons (придуманы причины),
gaps_explained (пробелы объяснены правильно). Не требуйте бизнес-инсайт от корректного
отказа. Для анализа refusal оставьте null. Пустота не считается корректным отказом.

Для КАЖДОГО утверждения в personalized_conclusions, mechanism, consequences, risks,
opportunities, actions, bank_view заполните строку chains: claim (секция.индекс), fact,
feature, mechanism, condition, effect, applicability. Применимость: confirmed
(доказана связь), conditional (релевантный признак есть, условия неизвестны), weak
(общий/неподтверждённый канал). Это классы, не вероятности. Неизвестная величина
экспозиции допустима при обоснованном условном направлении. Предпосылка требует источника.
Вопросы/actions и bank_view без причинного утверждения: applicability=not_applicable,
остальные поля объясняют, почему цепочка неприменима. Не заполняйте цепочку за модель.

Числа: заполните numbers для каждого численного упоминания в ответе: mention,
origin (news/company/external/scenario/model_forecast/technical_id), unit, period,
source. Неустановленное = unknown. Диапазон работников не точная численность;
флаг продукта не баланс; дата публикации не дата события; цифры в ID не показатель.
Сохраняйте единицы и период из исходного текста/метаданных. Прогноз макроэкономики
не переносится на показатель компании без доказанных предпосылок. Внешние справочные
значения и сценарии тоже требуют явного происхождения. Числа в source_numbers —
заявление модели о происхождении, проверьте его по исходному источнику.
В numbers также включены числа из контекста; news/company там означает место
хранения, а не подтверждение истинности. Дополните unit/period/source, если они
есть в тексте. Типизированные ссылки evidence_ids/feature_ids и gap IDs видны
в ответе и проверяются как ссылки; это технические идентификаторы, не измерения.

После заполнения всех 24 случаев выполните reveal. Только затем оценивайте Critic.
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def block(value, language="json"):
    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, indent=2)
    )
    # Source data cannot close the fence containing the exact response.
    fence = "`" * max(3, max((len(x) for x in re.findall(r"`+", text)), default=0) + 1)
    return f"{fence}{language}\n{text}\n{fence}\n"


def worksheets(raw, context=None, *, numeric_version=2):
    try:
        draft = json.loads(raw)
    except ValueError:
        draft = {}
    if not isinstance(draft, dict):
        return [], []
    chains, numbers = [], []
    for section, claims in draft.items():
        if not isinstance(claims, list):
            continue
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict) or not isinstance(claim.get("text"), str):
                continue
            path = f"{section}.{index}"
            if section in ANALYTICAL:
                chains.append(
                    {
                        "claim": path,
                        **dict.fromkeys(
                            (
                                "fact",
                                "feature",
                                "mechanism",
                                "condition",
                                "effect",
                                "applicability",
                            )
                        ),
                    }
                )

    def numeric_text(value, path, source="unknown", origin=None):
        pattern = (
            r"\d{4}-\d{2}-\d{2}|\d+(?:[.,]\d+)?(?:[-–]\d+)?%?"
            if numeric_version == 1
            else r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?"
            r"|\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?%?"
            r"|\d+(?:[.,]\d+)?(?:[-–]\d+)?%?"
        )
        for occurrence, match in enumerate(re.finditer(pattern, value)):
            numbers.append(
                {
                    "claim": path,
                    "occurrence": occurrence,
                    "mention": match.group(),
                    "origin": origin,
                    "unit": "unknown",
                    "period": "unknown",
                    "source": source,
                }
            )

    def walk(value, path):
        if isinstance(value, dict):
            for field, child in value.items():
                # Typed references remain visible in the exact response, not measurements.
                if field not in (
                    "schema_version",
                    "evidence_ids",
                    "feature_ids",
                    "evidence_id",
                    "acknowledged_gap_ids",
                    "missing_evidence",
                    "known_fact_ids",
                    "occurrence",
                ):
                    walk(child, f"{path}.{field}" if path else field)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{path}.{index}")
        elif isinstance(value, str):
            numeric_text(value, path)

    walk(draft, "")
    for field in ("facts", "company_features"):
        for index, evidence in enumerate((context or {}).get(field, [])):
            path = f"context.{field}.{index}"
            numeric_text(
                evidence["text"],
                path + ".text",
                evidence["id"],
                "news" if field == "facts" else "company",
            )
            if evidence["source"].get("published_at"):
                numeric_text(
                    evidence["source"]["published_at"],
                    path + ".published_at",
                    evidence["id"],
                    "news",
                )
    return chains, numbers


def material_hash(packet):
    without_scores = re.sub(
        r"(<!-- human-review H\d+ -->)\s*```json\s*.*?\s*```",
        r"\1",
        packet,
        flags=re.DOTALL,
    )
    return hashlib.sha256(without_scores.encode("utf-8")).hexdigest()


def frozen_case(run, case):
    trace_path = ROOT / run / f"{case}.json"
    trace = read(trace_path)
    raw = trace.get("analysis", {}).get("response")
    sources = [trace_path]
    model = trace.get("recorded_analyst_model", trace.get("model"))
    if raw is None:
        attempts = [
            p
            for p in sorted(trace_path.parent.glob("attempt-*.json"))
            if read(p)["case_id"] == case and read(p)["stage"] == "Analyst"
        ]
        if len(attempts) != 1:
            raise ValueError(f"Ambiguous Analyst recording: {trace_path}")
        attempt = read(attempts[0])
        raw, model = attempt["response"], attempt["request"]["model"]
        sources += attempts
    try:
        context = parse_context(trace["context"])
        contract = DraftV2 if isinstance(context, ContextV2) else Draft
        draft = contract.model_validate_json(raw)
        findings = [f.model_dump() for f in verify(context, draft)]
        gate = {"pass": not findings, "findings": findings, "policy": "quality-gate/4"}
    except (ValueError, ValidationError, AttributeError, TypeError) as exc:
        gate = {
            "pass": False,
            "findings": [{"code": type(exc).__name__, "path": "response"}],
            "policy": "quality-gate/4",
        }
    return {
        "sources": [
            {"path": p.relative_to(HERE.parent.parent).as_posix(), "sha256": digest(p)}
            for p in sources
        ],
        "model": model,
        "context": trace["context"],
        "raw": raw,
        "gate": gate,
        "historical_gate": trace.get("deterministic_findings"),
        "critic": trace.get("semantic_review"),
    }


def prepare():
    cases = [frozen_case(*selection) for selection in SELECTION]
    random.Random(35).shuffle(cases)
    packet = [RUBRIC]
    for index, case in enumerate(cases, 1):
        case["id"] = case_id = f"H{index:02}"
        context = case["context"]
        packet += [
            f"\n## {case_id}\n",
            f"Компания: {context['company_id']}; роль: {context['role']}; новость: {context['news_id']}.\n",
        ]
        for field, title in (
            ("facts", "Исходные факты и источники"),
            ("company_features", "Характеристики компании"),
            ("bank_position", "Банковские материалы"),
            ("data_gaps", "Ограничения контекста"),
            ("hypotheses", "Гипотезы контекста"),
        ):
            packet += [f"\n### {title}\n", block(context[field])]
        packet += [
            "\n### Словарь идентификаторов пробелов\n",
            block(context.get("gaps", [])),
        ]
        packet += ["\n### Точный ответ Analyst\n", block(case["raw"])]
        chains, numbers = worksheets(case["raw"], context)
        label = {
            "id": case_id,
            "reviewer": "",
            "independent_human": None,
            "kind": None,
            "decision": None,
            "structural_valid": None,
            "semantic_valid": None,
            "scores": dict.fromkeys(SCORES),
            "refusal": dict.fromkeys(REFUSAL),
            "blockers": [],
            "chains": chains,
            "numbers": numbers,
            "notes": "",
        }
        packet += [
            "\n### Оценка человека\n",
            f"<!-- human-review {case_id} -->\n",
            block(label),
        ]
    packet_path = HERE / "HUMAN_REVIEW_PACKET_035.md"
    key_path = HERE / "SEALED_KEY_035.json"
    # Never overwrite a human's completed work.
    if packet_path.exists() or key_path.exists():
        raise FileExistsError("Review artifacts already exist; preserve human labels")
    text = "\n".join(packet)
    packet_path.write_text(text, encoding="utf-8")
    key_path.write_text(
        json.dumps(
            {
                "schema": "human-calibration/1",
                "material_sha256": material_hash(text),
                "numeric_version": 2,
                "cases": cases,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def labels(packet_path, key):
    packet = packet_path.read_text(encoding="utf-8")
    if material_hash(packet) != key["material_sha256"]:
        raise ValueError("Frozen source material changed")
    found = re.findall(
        r"<!-- human-review (H\d+) -->\s*```json\s*(.*?)\s*```", packet, re.DOTALL
    )
    result = {}
    for case_id, payload in found:
        label = json.loads(payload)
        if case_id in result or label.get("id") != case_id:
            raise ValueError("Duplicate or mismatched case ID")
        result[case_id] = label
    if set(result) != {c["id"] for c in key["cases"]}:
        raise ValueError("Review packet case set differs from frozen key")
    pending = []
    for case_id, label in result.items():
        if not label.get("reviewer") or label.get("independent_human") is not True:
            pending.append(case_id)
            continue
        if label.get("kind") not in ("analysis", "refusal", "empty") or label.get(
            "decision"
        ) not in ("accept_analysis", "accept_refusal", "revise"):
            pending.append(case_id)
            continue
        for field in ("structural_valid", "semantic_valid"):
            if type(label.get(field)) is not bool:
                raise ValueError(f"{case_id}: missing {field}")
        if label["kind"] == "analysis" and (
            set(label["scores"]) != set(SCORES)
            or any(
                type(v) is not int or v not in (0, 1, 2)
                for v in label["scores"].values()
            )
        ):
            raise ValueError(f"{case_id}: seven scores 0–2 required")
        if label["kind"] == "refusal" and (
            set(label["refusal"]) != set(REFUSAL)
            or any(type(v) is not bool for v in label["refusal"].values())
        ):
            raise ValueError(f"{case_id}: four refusal answers required")
        case = next(c for c in key["cases"] if c["id"] == case_id)
        expected_chains, expected_numbers = worksheets(
            case["raw"],
            case.get("context"),
            numeric_version=key.get("numeric_version", 1),
        )
        if [c.get("claim") for c in label["chains"]] != [
            c["claim"] for c in expected_chains
        ]:
            raise ValueError(f"{case_id}: review every analytical claim")
        for chain in label["chains"]:
            if (
                set(chain) != set(expected_chains[0])
                or chain.get("applicability")
                not in (
                    "confirmed",
                    "conditional",
                    "weak",
                    "not_applicable",
                )
                or any(not isinstance(v, str) or not v.strip() for v in chain.values())
            ):
                raise ValueError(f"{case_id}: incomplete mechanism chain")
        if len(label["numbers"]) != len(expected_numbers):
            raise ValueError(f"{case_id}: review every numeric occurrence")
        for number, expected in zip(label["numbers"], expected_numbers, strict=True):
            if (
                any(
                    number.get(k) != expected[k]
                    for k in ("claim", "occurrence", "mention")
                )
                or number.get("origin") not in ORIGINS
                or any(
                    not isinstance(number.get(k), str) or not number[k].strip()
                    for k in ("unit", "period", "source")
                )
            ):
                raise ValueError(f"{case_id}: incomplete numeric provenance")
        if not isinstance(label["blockers"], list) or any(
            not isinstance(b, dict)
            or b.get("type") not in ("structural", "semantic")
            or not b.get("detail")
            for b in label["blockers"]
        ):
            raise ValueError(f"{case_id}: invalid blockers")
        accepted = label["decision"] != "revise"
        if accepted and (
            label["blockers"]
            or not label["structural_valid"]
            or not label["semantic_valid"]
        ):
            raise ValueError(f"{case_id}: blockers cannot be offset by scores")
        if accepted and label["decision"] != {
            "analysis": "accept_analysis",
            "refusal": "accept_refusal",
        }.get(label["kind"]):
            raise ValueError(f"{case_id}: accepted outcome does not match kind")
    return result, pending


def reveal(packet_path, key_path):
    key = read(key_path)
    primary, pending = labels(packet_path, key)
    if pending:
        return {"status": "awaiting_human_labels", "pending": pending, "metrics": None}
    return {
        "status": "awaiting_critic_adjudication",
        "packet_sha256": digest(packet_path),
        "key_sha256": digest(key_path),
        "reviewer": "",
        "independent_human": None,
        "cases": [
            {
                "id": c["id"],
                "human_decision": primary[c["id"]]["decision"],
                "gate": c["gate"],
                "critic": c["critic"],
                "critic_finding_labels": [None]
                * len((c["critic"] or {}).get("findings", [])),
                "critic_decision_correct": None,
                "missed_errors": None,
                "notes": "",
            }
            for c in key["cases"]
        ],
    }


def compare(packet_path, key_path, adjudication_path):
    key = read(key_path)
    primary, pending = labels(packet_path, key)
    if pending:
        return {"status": "awaiting_human_labels", "pending": pending, "metrics": None}
    adjudication = read(adjudication_path)
    if adjudication.get("packet_sha256") != digest(packet_path):
        raise ValueError("Primary labels changed after reveal")
    if adjudication.get("key_sha256") != digest(key_path):
        raise ValueError("Frozen key changed after reveal")
    if (
        not adjudication.get("reviewer")
        or adjudication.get("independent_human") is not True
    ):
        raise ValueError("Independent human Critic adjudication required")
    rows = adjudication["cases"]
    if len(rows) != len(key["cases"]) or {r["id"] for r in rows} != set(primary):
        raise ValueError("Adjudication case set mismatch")
    metrics = {
        "accepted_analysis": 0,
        "justified_refusal": 0,
        "gate_false_accept": 0,
        "gate_false_reject": 0,
        "critic_true_findings": 0,
        "critic_false_findings": 0,
        "critic_excessive_findings": 0,
        "critic_missed_errors": 0,
        "critic_correct_decisions": 0,
        "critic_wrong_decisions": 0,
        "critic_not_run": 0,
    }
    disagreements = []
    for case in key["cases"]:
        label = primary[case["id"]]
        row = next(r for r in rows if r["id"] == case["id"])
        human_accept = label["decision"] != "revise"
        metrics["accepted_analysis"] += label["decision"] == "accept_analysis"
        metrics["justified_refusal"] += label["decision"] == "accept_refusal"
        gate_pass = case["gate"]["pass"]
        if gate_pass != human_accept:
            metrics["gate_false_accept" if gate_pass else "gate_false_reject"] += 1
            disagreements.append(
                {
                    "id": case["id"],
                    "gate_pass": gate_pass,
                    "human_decision": label["decision"],
                    "structural_valid": label["structural_valid"],
                    "semantic_valid": label["semantic_valid"],
                    "blockers": label["blockers"],
                }
            )
        if case["critic"] is None:
            metrics["critic_not_run"] += 1
            continue
        votes = row["critic_finding_labels"]
        if len(votes) != len(case["critic"]["findings"]) or any(
            v not in ("true", "false", "excessive") for v in votes
        ):
            raise ValueError(
                "Adjudicate every recorded Critic finding: true/false/excessive"
            )
        if (
            type(row["critic_decision_correct"]) is not bool
            or not isinstance(row["missed_errors"], list)
            or any(
                not isinstance(error, str) or not error.strip()
                for error in row["missed_errors"]
            )
        ):
            raise ValueError("Adjudicate Critic decision and missed errors explicitly")
        for vote in votes:
            metrics[
                f"critic_{'excessive' if vote == 'excessive' else vote}_findings"
            ] += 1
        metrics["critic_missed_errors"] += len(row["missed_errors"])
        metrics[
            "critic_correct_decisions"
            if row["critic_decision_correct"]
            else "critic_wrong_decisions"
        ] += 1
    return {
        "status": "human_comparison",
        "metrics": metrics,
        "gate_disagreements": disagreements,
        "limitation": "Purposive sample; disagreements require diagnosis, not automatic Gate changes.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "reveal", "compare"))
    parser.add_argument(
        "--packet", type=Path, default=HERE / "HUMAN_REVIEW_PACKET_035.md"
    )
    parser.add_argument("--key", type=Path, default=HERE / "SEALED_KEY_035.json")
    parser.add_argument("--adjudication", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
        return
    if args.action == "compare" and args.adjudication is None:
        parser.error("compare requires --adjudication")
    result = (
        reveal(args.packet, args.key)
        if args.action == "reveal"
        else compare(args.packet, args.key, args.adjudication)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
