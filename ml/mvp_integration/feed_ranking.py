"""Reading priority from validated event, company and role evidence."""

VERSION = "reading-order/2"
REGULATORS = {"cbr_press", "cbr_events"}
FINANCING = {"CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK"}
INDUSTRY = {"MAINOKVED_CODE", "MAINOKVED_NAME"}
MODALITY = {"occurred": 16, "announced": 10, "proposed": 4, "forecast": 3, "opinion": 1}
ROLE_EVENTS = {
    "cfo": {"key_rate", "inflation", "labour_market"},
    "treasurer": {"key_rate", "currency"},
    "chief_accountant": {"regulation", "labour_market"},
    "ceo": {"regulation", "logistics", "corporate"},
    "owner": {"regulation", "corporate"},
}


def ranking_for(candidate, item):
    payload = candidate["ml_payload"]
    semantic = payload["semantic"]["result"]
    event = payload["event"]
    analysis = payload["business_analysis"]
    refs = set(semantic["company_feature_refs"])
    raw = item.company_profile["raw"]
    prefix = f"profile:{item.company_id}:raw."
    fields = {ref.removeprefix(prefix) for ref in refs if ref.startswith(prefix)}
    modality = event["assertion_status"]
    event_type = event["event_type"]
    exposure = 3 if fields & INDUSTRY else 0
    if event_type == "key_rate" and any(
        raw.get(field) in ("1", "1.0") for field in fields & FINANCING
    ):
        # A product flag supports a check of terms. It supplies no rate-reset date,
        # loan balance or evidence that a particular contract will reprice.
        exposure = 9 if modality in {"occurred", "announced"} else 4
    fact_ids = {
        fact["id"] for fact in analysis["context"]["facts"] if fact["kind"] == "news"
    }
    role_action = event_type in ROLE_EVENTS.get(item.role, ()) and any(
        refs.intersection(action["feature_ids"])
        and fact_ids.intersection(action["evidence_ids"])
        for action in analysis["draft"]["actions"]
    )
    components = {
        "company_match": {"direct": 36, "supported_conditional": 24}[
            semantic["decision"]
        ],
        "modality": MODALITY.get(modality, 0),
        "source": 4 if item.news.source_id in REGULATORS else 0,
        "company_evidence": exposure,
        "role_action": 4 if role_action else 0,
    }
    return {
        "version": VERSION,
        "score": sum(components.values()),
        "components": components,
    }
