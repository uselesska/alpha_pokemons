"""Narrow, evidence-bound second pass for rejected Semantic pairs."""

import re

VERSION = "semantic-rule-recheck/1"
MODEL = "deepseek/deepseek-v4.1-flash"
REJECTED = {"no_match", "thematic_needs_evidence"}
INSTRUCTION = (
    "Дополнительная проверка отклонённой пары по узкому правилу. "
    "Предыдущий вердикт и совпадение правила не доказывают применимость. "
    "Проверь, дают ли перечисленные факт события и признаки компании конкретное "
    "действие для планирования. При наличии основания верни supported_conditional "
    "с точными ссылками из правила и явно укажи неизвестные условия. Для МРОТ "
    "приведи ссылки и на численность, и на регион регистрации. "
    "Не утверждай долг, низкие зарплаты, фактическое изменение расходов или "
    "размер эффекта. Прогноз остаётся прогнозом, сохранение ставки не означает "
    "рост расходов. Если оснований всё ещё недостаточно, оставь пару отклонённой."
)

WORKFORCE = {"16-100", "101-250", "Более 251"}
REGIONS = {"Москва", "Санкт-Петербург", "Вологодская область"}
RATE = re.compile(r"\bключев\w+\s+ставк", re.IGNORECASE)
WAGE = re.compile(r"\bмрот\b|минимальн\w+\s+размер\s+оплат\w+\s+труд", re.IGNORECASE)
ADOPTED = re.compile(
    r"(?:госдума|государственная дума).{0,80}(?:принял[аои]?|одобрил[аои]?)",
    re.IGNORECASE,
)
AMOUNT = re.compile(r"\d[\d \u00a0\u202f]{3,}\s*(?:руб|₽)", re.IGNORECASE)
NEGATED = re.compile(
    r"\b(?:не\s+(?:принял\w*|одобрил\w*)|отменил\w*|опроверг\w*|отклонил\w*)",
    re.IGNORECASE,
)


def review_suggestion(context):
    """Return a review action. It cannot change a Semantic verdict."""
    if context["event_status"] == "insufficient_data":
        return None
    facts = context["event_facts"]
    company = context["company_features"]
    modality = context["event_modality"]
    if context["event_type"] == "key_rate" and modality in {
        "occurred",
        "announced",
        "forecast",
    }:
        refs = [
            row["id"]
            for row in facts
            if RATE.search(row["quote"]) and not NEGATED.search(row["quote"])
        ]
        products = [
            row["id"]
            for row in company
            if row["path"] in {"raw.CL_PRODUCT_LOA_MARK", "raw.CL_PRODUCT_LEA_MARK"}
            and row.get("observed_active") is True
        ]
        if refs and products:
            return {
                "status": "review_required",
                "kind": "financing_terms",
                "event_refs": refs,
                "feature_refs": products,
                "action": "Проверить условия новых или пересматриваемых договоров и привязку к ставке.",
            }
    if context["event_type"] == "regulation" and modality in {"occurred", "announced"}:
        refs = [
            row["id"]
            for row in facts
            if all(pattern.search(row["quote"]) for pattern in (WAGE, ADOPTED, AMOUNT))
            and not NEGATED.search(row["quote"])
        ]
        staff = [
            row["id"]
            for row in company
            if row["path"]
            in {
                "raw.AMOUNT_WORKERS_FNS_GRADATION",
                "raw.AMOUNT_WORKERS_SPARK_GRADATION",
            }
            and row["value"] in WORKFORCE
        ]
        regions = [
            row["id"]
            for row in company
            if row["path"] == "raw.REGION" and row["value"] in REGIONS
        ]
        if refs and staff and regions:
            return {
                "status": "review_required",
                "kind": "minimum_wage_applicability",
                "event_refs": refs,
                "feature_refs": staff + regions,
                "action": "Проверить дату вступления, применимость нормы по месту работы и затронутые уровни зарплат.",
            }
    return None


def cites_rule_evidence(result, rule, context):
    """Require the second verdict to refer to the facts that triggered the rule."""
    if not set(rule["event_refs"]).intersection(result["event_evidence_refs"]):
        return False
    refs = set(rule["feature_refs"]).intersection(result["company_feature_refs"])
    if rule["kind"] == "financing_terms":
        return bool(refs)
    paths = {f["path"] for f in context["company_features"] if f["id"] in refs}
    return "raw.REGION" in paths and bool(
        paths.intersection(
            {"raw.AMOUNT_WORKERS_FNS_GRADATION", "raw.AMOUNT_WORKERS_SPARK_GRADATION"}
        )
    )
