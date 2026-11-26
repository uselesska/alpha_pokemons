"""Source-bound applicability tasks with server-rendered, conditional wording."""

from ml.semantic_feed_v1.semantic import fingerprint

from .explicit_scope import exact_scope
from .shared_cards import _ask

VERSION = "applicability-check/3"
ACTIVITY_FIELD = "raw.MAINOKVED_NAME"
# These templates only express how to verify an unknown. They make no new claims.
TASKS = {
    "stock_or_lot": (
        "Если компания работает с товаром из источника",
        "Сверьте наименование, категорию и указанный идентификатор с остатками, закупками и журналом отгрузок.",
    ),
    "product_scope": (
        "Если ассортимент или работы компании включают товар из источника",
        "Сопоставьте ассортимент или спецификации с категорией и характеристиками в источнике. Зафиксируйте позиции, попадающие в его область.",
    ),
    "trade_codes": (
        "Если у компании есть поставки, подпадающие под условия источника",
        "Сопоставьте коды товаров и направление поставок из деклараций с перечнем и территорией действия меры. Отдельно проверьте дату оформления партии.",
    ),
    "project_scope": (
        "Если есть действующий проект с объектами из источника",
        "Проверьте реестр проектов, назначение объектов и применённую редакцию требований. Уточните, какие проекты нужно пересмотреть.",
    ),
    "business_process": (
        "Если в деятельности компании есть описанный в источнике процесс",
        "Сверьте фактический процесс с условиями в источнике. Зафиксируйте, какие операции подпадают под указанные требования.",
    ),
    "platform_scope": (
        "Если компания использует описанную площадку и схему работы",
        "Проверьте действующую оферту или настройки поставок. Сопоставьте товары и операции с указанной в источнике областью действия.",
    ),
    "procurement_status": (
        "Если компания участвует в закупках на условиях источника",
        "Проверьте карточку процедуры и договор. Сверьте роль участника, режим закупки и ключевые даты.",
    ),
    "route_scope": (
        "Если у компании есть рейсы или поставки по указанному направлению",
        "Сопоставьте маршруты и время рейсов с участками и сроками в источнике. Проверьте, где требуется изменение плана.",
    ),
}
SPECIFIC_CHECKS = {
    "stock_or_lot",
    "product_scope",
    "trade_codes",
    "project_scope",
    "platform_scope",
}
DRAFT_KEYS = {"status", "task", "fact", "anchor", "activity", "regional"}
REVIEW_KEYS = {"status", "role", "subject", "geography", "check"}


def _has_literal(quote, fragment):
    return (
        isinstance(fragment, str)
        and 10 <= len(fragment) <= 320
        and fragment.strip() == fragment
        and quote.count(fragment) == 1
    )


def _verified_inputs(event, news, observed):
    if (
        event["news_id"] != news.id
        or event["url"] != news.url
        or event["source_version"] != fingerprint(news.model_dump())
    ):
        raise ValueError("source_identity_mismatch")
    sources = {"title": news.title, "body": news.body}
    refs = {}
    suffix = event["event_id"].rsplit(":", 1)[-1]
    for i, fact in enumerate(event["facts"]):
        source = sources.get(fact["field"])
        start, end = fact["start"], fact["end"]
        if (
            source is None
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(source)
            or source[start:end] != fact["quote"]
        ):
            raise ValueError("source_evidence_mismatch")
        refs[f"e{i}"] = {**fact, "id": f"news:{news.id}:{suffix}:fact:{i}"}
    activities = {
        f"a{i}": feature
        for i, feature in enumerate(observed)
        if feature["path"] == ACTIVITY_FIELD
        and feature.get("observed_active") is not False
    }
    return refs, activities


def prepare_check(event, news, observed, complete, scope, *, as_of):
    """Return one review-only task or a named reason for deferral.

    The only model-authored text permitted into a task is an exact substring
    of a verified event quote. Observed activity is a separate, sourced field.
    """
    try:
        refs, activities = _verified_inputs(event, news, observed)
    except ValueError as exc:
        return {"status": "gate_reject", "reason": str(exc)}
    if not refs or not activities:
        return {"status": "reserve", "reason": "missing_event_or_activity"}
    key = [VERSION, *scope]
    witness = exact_scope(event, news.url, refs, activities)
    if witness:
        return _render(event, news, key, witness, refs, activities, witness["rule"])
    context = {
        "facts": {key: fact["quote"] for key, fact in refs.items()},
        "observed_activity": {key: row["value"] for key, row in activities.items()},
        "modality": event["assertion_status"],
        "event_date_text": event.get("temporal_status"),
        "tasks": list(TASKS),
        "as_of": as_of,
        "source_date": news.published_at,
        "has_observed_operating_geography": False,
    }
    draft = _ask(
        complete,
        "typed_check_plan",
        key,
        'Return {"status":"candidate","task":"one supplied task key",'
        '"fact":"one exact fact alias","anchor":"exact contiguous 10–320 characters from that fact",'
        '"activity":"one exact observed activity alias","regional":true or false} '
        'or {"status":"reserve"}. Select a useful verification question only when the observed '
        "company activity is itself an affected actor, product class or operation, not a supplier "
        "or customer in a different role. A specific lot, exact stock, project, declaration or "
        "platform configuration may remain unknown. Use regional=true only when the company operation "
        "must take place in named service cities, a physical site or a specific route for the scope to apply. "
        "The country of origin of goods, the direction of a tariff measure, the address of the announcing "
        "factory, and the regulator's city are not operating-location requirements. A broad national rule "
        "with an unknown operating address uses regional=false. "
        "Use trade_codes only when the source identifies a product and a trade measure. A relevant "
        "observed product class can warrant checking exact codes and direction in a declaration. "
        "No company prose, conclusions, assumed contracts or actual import/export claims.",
        context,
    )
    if draft == {"status": "reserve"}:
        return {"status": "reserve", "reason": "no_grounded_question"}
    if (
        set(draft) != DRAFT_KEYS
        or draft.get("status") != "candidate"
        or not isinstance(draft["task"], str)
        or draft["task"] not in TASKS
        or not isinstance(draft["fact"], str)
        or draft["fact"] not in refs
        or not isinstance(draft["activity"], str)
        or draft["activity"] not in activities
        or type(draft["regional"]) is not bool
        or not _has_literal(refs[draft["fact"]]["quote"], draft["anchor"])
    ):
        return {"status": "gate_reject", "reason": "invalid_contract_or_anchor"}
    if draft["regional"] or draft["task"] == "route_scope":
        return {"status": "reserve", "reason": "operating_geography_unobserved"}
    review = _ask(
        complete,
        "typed_check_critic",
        key,
        'Compare against the whole original evidence. Return {"status":"approve|reject",'
        '"role":"exact|adjacent|unknown","subject":"exact|concrete_subscope|adjacent|unknown",'
        '"geography":"not_required|observed|unknown","check":"specific|generic|contradicted"}. '
        "An exact role is the actual affected operator or an observed business in the same relevant "
        "product class. A wholesaler is not automatically the operator regulated at its customers. "
        "Concrete_subscope is only for a precise item/lot/project/platform/SKU or code within an "
        "already observed relevant product class or role. Evaluate the base activity separately from "
        "unproven specific exposure. A company observed to directly sell the exact affected type of "
        "goods can check platform enrolment or a covered SKU. Unknown platform enrolment does not "
        "make that same product class adjacent. For a newly available product, an observed distributor "
        "of that product class can verify specifications without having an existing supplier contract. "
        "Adjacency still applies to an incompatible operation, unrelated end product, or an industry "
        "whose observed activity gives no basis to handle that product class. "
        "Geography evaluates a necessary named site, service city, subnational area or physical route. "
        "If the operation or product rule is general across Russia, use geography=not_required "
        "even when the company operating address is unknown. A country of origin of goods or a trade "
        "direction is a condition to verify in the declaration, not a local operating area. "
        "If a named location or physical route is required and not observed, use geography=unknown. "
        "Reject an already completed action if it cannot support a useful current check.",
        {**context, "proposal": draft},
    )
    if (
        set(review) != REVIEW_KEYS
        or review["status"] != "approve"
        or review["role"] != "exact"
        or review["check"] != "specific"
        or review["geography"] != "not_required"
        or not (
            review["subject"] == "exact"
            or review["subject"] == "concrete_subscope"
            and draft["task"] in SPECIFIC_CHECKS
        )
    ):
        return {
            "status": "critic_reject",
            "reason": "role_scope_or_check_unverified",
            "review": review,
        }
    return _render(event, news, key, draft, refs, activities, "reviewed_scope")


def prepare_exact_check(event, news, observed, scope):
    """Test a pre-approved exact-scope rule without model inference."""
    try:
        refs, activities = _verified_inputs(event, news, observed)
    except ValueError as exc:
        return {"status": "gate_reject", "reason": str(exc)}
    witness = exact_scope(event, news.url, refs, activities)
    if witness is None:
        return {"status": "reserve", "reason": "no_exact_scope"}
    return _render(
        event, news, [VERSION, *scope], witness, refs, activities, witness["rule"]
    )


def _render(event, news, key, draft, refs, activities, selection_rule):
    fact, feature = refs[draft["fact"]], activities[draft["activity"]]
    condition, action = TASKS[draft["task"]]
    quote_start = fact["start"] + fact["quote"].index(draft["anchor"])
    card = {
        "schema_version": VERSION,
        "id": fingerprint(key),
        "event_id": event["event_id"],
        "news_id": event["news_id"],
        "kind": "applicability_check",
        "condition": condition,
        "action": action,
        "task": draft["task"],
        "selection_rule": selection_rule,
        "modality": event["assertion_status"],
        "source_url": event["url"],
        "source_title": news.title,
        "source_published_at": news.published_at,
        "evidence": {
            "id": fact["id"],
            "field": fact["field"],
            "quote": draft["anchor"],
            "start": quote_start,
            "end": quote_start + len(draft["anchor"]),
        },
        "observed_activity": {"id": feature["id"], "value": feature["value"]},
    }
    return {"status": "candidate", "card": card}
