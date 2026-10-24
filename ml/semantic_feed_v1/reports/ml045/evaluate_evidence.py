"""Offline, AI-assisted evidence decomposition; never an inference dispatcher.

Run from repository root with --output pointing at a new directory. Historical
responses, profiles, source files and benchmark reports are read-only inputs.
"""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from ml.company_event_matching_v1.evaluate_quality import load
from ml.semantic_feed_v1.discovery import discover
from ml.semantic_feed_v1.reports.ml044.audit import CONTINUATION, ROOT, read, sha
from ml.semantic_feed_v1.semantic_validation_v2 import revalidate_trace

HERE = Path(__file__).parent
SHOWCASE = ("U_27148", "U_19717", "U_111822")

# These are explicit post-hoc AI-assisted case judgments, not a classifier or gold.
TOPICS = {
    "vedomosti_economics_d6fac97d8f54": "global_oil_demand_forecast",
    "lenta_economics_23a2c828480f": "us_gasoline_price_promise",
    "lenta_economics_50d9455eb1c3": "conditional_oil_price_forecast",
    "vedomosti_economics_c2b3109dc4bd": "russian_minimum_wage",
    "vedomosti_economics_3df4d6cbe7d2": "russian_minimum_wage",
    "lenta_economics_c488525b324c": "russian_minimum_wage",
    "prime_a561f7468df2": "us_unemployment_claims",
    "cbr_events_215d3dba6fb0": "cbr_summary_publication",
    "vedomosti_economics_977c79c1df95": "public_interest_in_key_rate",
    "lenta_economics_a0faa2e36a60": "russian_business_rate_expectations",
    "vedomosti_economics_79cada459a67": "conditional_monetary_easing",
    "vedomosti_economics_0542fcdfb6db": "cbr_pause_consensus_forecast",
    "lenta_economics_f3f87595fbc2": "turkish_policy_rate",
    "lenta_economics_f4d0150d0da1": "us_emergency_heating_diesel",
    "vedomosti_economics_3e4996ab3495": "gold_miner_tax_proposal",
    "vedomosti_economics_9a9dfb0a96df": "aggregate_customs_revenue_forecast",
    "lenta_economics_50cf5e5b20c8": "russian_retail_store_closures",
    "prime_955710943f21": "mmk_corporate_earnings",
    "prime_ecab2d8990bf": "australian_meta_litigation",
    "lenta_economics_55b628550e5e": "eurozone_inflation_forecast",
    "lenta_economics_44ad8aeab2bc": "fish_product_substitution",
    "vedomosti_economics_978db84a88c9": "agro_exporter_carrier_tax",
    "vedomosti_economics_2f842b1eeaa6": "school_construction_budget_proposal",
    "prime_c296ae16c87e": "yuan_ruble_move",
    "prime_724b17866430": "eu_new_car_sales",
    "cbr_press_a7804e384dbe": "critical_infrastructure_credit_relief",
}
SOURCE_INSUFFICIENT = {
    "cbr_summary_publication",
    "public_interest_in_key_rate",
    "russian_business_rate_expectations",
    "conditional_oil_price_forecast",
    "aggregate_customs_revenue_forecast",
}
FOREIGN_SCOPE = {
    "us_gasoline_price_promise",
    "us_unemployment_claims",
    "turkish_policy_rate",
    "us_emergency_heating_diesel",
    "australian_meta_litigation",
    "eurozone_inflation_forecast",
    "eu_new_car_sales",
}
NEEDED = {
    "russian_minimum_wage": "Current workforce, affected pay bands and applicable enacted wage rule; employer planning principal already observed.",
    "cbr_summary_publication": "Substantive rate/forward-guidance passage; company's current rate-linked leasing/financing terms.",
    "public_interest_in_key_rate": "A substantive policy/demand mechanism beyond public interest; actual company financing terms.",
    "russian_business_rate_expectations": "Survey/source scope and period; actual rate-sensitive financing/deposit balances and repricing terms.",
    "conditional_monetary_easing": "Observed relevant financing exposure and terms; actual policy outcome remains a realization condition.",
    "cbr_pause_consensus_forecast": "Confirmed debt/project financing and repricing/currency terms, not an inferred developer debt book.",
    "conditional_oil_price_forecast": "The actual forecast condition, commodity contract/grade and company procurement exposure.",
    "us_emergency_heating_diesel": "Heating-diesel assortment, US contract/route/price-benchmark exposure; US FTS alone is insufficient.",
    "turkish_policy_rate": "TRY/Turkish-jurisdiction debt or deposit contracts and repricing terms; Turkey FTS alone is insufficient.",
    "fish_product_substitution": "Actual whole-fish versus processed-fish assortment, turnover share and customer procurement response.",
    "agro_exporter_carrier_tax": "Confirmed agricultural-export direction and foreign-carrier contracts/tax-case subject status.",
    "school_construction_budget_proposal": "School/public-procurement bids, qualifications or contracts and geographic/program eligibility.",
    "yuan_ruble_move": "CNY settlement/contracts, direction, balances or pricing exposure; China FTS is not currency evidence.",
    "eu_new_car_sales": "Actual EU vehicle-market revenue/customers or a verified EU-demand transmission contract.",
    "critical_infrastructure_credit_relief": "Qualifying protection-project/asset status and targeted borrowing or a verified contractor contract.",
    "aggregate_customs_revenue_forecast": "Specific fee/tariff instrument and covered transactions, plus company import/transaction evidence.",
    "russian_retail_store_closures": "Named affected chains/regions and actual customer/lease/supply exposure.",
    "global_oil_demand_forecast": "Company-specific oil contract/pricing exposure and a verified demand-to-price transmission mechanism.",
    "us_gasoline_price_promise": "Actual gasoline/US-market contract exposure and realized or clearly scoped forecast price mechanism.",
    "us_unemployment_claims": "Verified US workforce/customers or a concrete transmitted financing/demand channel.",
    "gold_miner_tax_proposal": "Confirmed gold-mining taxable subject or verified gold-value-chain contract.",
    "mmk_corporate_earnings": "A verified commercial/ownership relationship to MMK and an actual price/supply mechanism.",
    "australian_meta_litigation": "Verified Meta-platform contract dependency or actual party/jurisdiction exposure.",
    "eurozone_inflation_forecast": "Confirmed eurozone price-index contract/customer exposure; FTS geography alone is insufficient.",
}


def decision(result):
    return (result or {}).get("decision", "verification_unavailable")


def classify(trace, overlay):
    """Explicit diagnostics keep source absence, economic refusal and errors apart."""
    context, raw = trace["context"], json.loads(trace["raw_response"])
    topic = TOPICS[context["event_id"]]
    supported = decision(overlay["result"]) == "supported_conditional"
    issues = []
    if topic in SOURCE_INSUFFICIENT:
        issues += ["event_insufficient_information"]
    if topic in FOREIGN_SCOPE:
        issues += ["company_jurisdiction_exposure_unconfirmed"]
    if not supported:
        issues += ["principal_company_exposure_missing"]
    if raw["decision"] == "thematic_needs_evidence":
        issues += ["thematic_without_established_channel"]
    if supported and trace["result"] is None:
        issues += ["validator_false_block_ai_assisted"]
    if overlay["result"] is None and topic != "cbr_summary_publication":
        issues += ["model_reference_error"]
    if topic == "cbr_summary_publication":
        issues += ["model_unsupported_principal_premise"]
    if raw["decision"] == "no_match":
        issues += ["no_observed_economic_relationship"]
    # Exact facts below identify a concrete unsupported model explanation, not
    # merely an unknown realization condition or an invalid reference.
    if topic == "fish_product_substitution" and context["company_id"] == "U_102920":
        issues += ["model_unsourced_country_to_goods_narrative"]
    if topic == "agro_exporter_carrier_tax" and context["company_id"] == "U_34911":
        issues += ["model_unsourced_regional_export_narrative"]
    return {
        "topic_family": topic,
        "issues": issues,
        "source_context_limited": not any(
            x["field"] in ("lead", "body") for x in context["source_excerpts"]
        ),
        "principal_exposure_missing": not supported,
        "event_extraction_loss": "not_proven_without_richer_same_identity_source",
        "required_evidence": NEEDED[topic],
        "reviewer_status": "posthoc_ai_assisted_pending_human_review",
        "independent_human": False,
    }


def summarize(rows):
    return {
        "pairs": len(rows),
        "unique_events": len({r["event_id"] for r in rows}),
        "companies": len({r["company_id"] for r in rows}),
        "subject_families": len({r["diagnostic"]["topic_family"] for r in rows}),
        "event_types": dict(Counter(r["event_type"] for r in rows)),
        "raw_decisions": dict(Counter(r["raw_decision"] for r in rows)),
        "v1": dict(Counter(r["v1_decision"] for r in rows)),
        "v2": dict(Counter(r["v2_decision"] for r in rows)),
        "issues": dict(Counter(k for r in rows for k in r["diagnostic"]["issues"])),
        "source_context_limited": sum(r["diagnostic"]["source_context_limited"] for r in rows),
        "event_information_obstructs_mechanism": sum(
            "event_insufficient_information" in r["diagnostic"]["issues"] for r in rows
        ),
        "principal_exposure_missing": sum(r["diagnostic"]["principal_exposure_missing"] for r in rows),
        "v1_validation_failures": sum(r["v1_decision"] == "verification_unavailable" for r in rows),
        "v2_validation_failures": sum(r["v2_decision"] == "verification_unavailable" for r in rows),
    }


def evaluate():
    news, events, profiles = load()
    companies = {p["company_id"]: p for p in profiles}
    event_map = {e.news_id: e for e in events}
    discovery = {
        pair["pair_id"]: pair
        for profile in profiles
        for pair in discover(profile, events, news)
    }
    holdout_keys = {
        r["cache_key"] for r in read(CONTINUATION / "holdout/manifest.json")["results"]
    }
    rows = []
    all_traces = [read(p) for p in sorted((CONTINUATION / "cache").glob("*.json"))]
    for trace in all_traces:
        overlay = revalidate_trace(trace)
        context = trace["context"]
        rows.append({
            "pair_id": context["pair_id"],
            "company_id": context["company_id"],
            "event_id": context["event_id"],
            "event_type": context["event_type"],
            "split": "observed_holdout" if trace["cache_key"] in holdout_keys else "development",
            "reasoning": trace["identity"]["request"].get("reasoning_effort"),
            "cache_key": trace["cache_key"],
            "source_cache_sha256": sha(CONTINUATION / "cache" / (trace["cache_key"] + ".json")),
            "discovery_member": context["pair_id"] in discovery,
            "raw_decision": json.loads(trace["raw_response"])["decision"],
            "v1_decision": decision(trace["result"]),
            "v2_decision": decision(overlay["result"]),
            "v1_error": trace["error"],
            "v2_error": overlay["error"],
            "raw_unsupported_premises": json.loads(trace["raw_response"])["unsupported_premises"],
            "diagnostic": classify(trace, overlay),
            "source_urls": sorted({s["url"] for s in context["source_excerpts"]}),
        })
    # Low/high are repeated observations, never sixty independent pairs.
    primary = [r for r in rows if r["reasoning"] == "high"]
    assert len(primary) == len({r["pair_id"] for r in primary}) == 36
    assert len(rows) == 60
    diagnostics = {r["pair_id"]: r for r in primary}
    traces = {t["context"]["pair_id"]: t for t in all_traces if t["identity"]["request"].get("reasoning_effort") == "high"}
    fish_profiles = [p for p in profiles if "рыб" in p["raw"]["MAINOKVED_NAME"].casefold()]
    extra_pairs = [(p["company_id"], eid, "plausible_thematic_missing_fish_lexicon") for p in fish_profiles for eid in ("lenta_economics_44ad8aeab2bc", "lenta_economics_b45b206a2de2")]
    extra_pairs += [
        ("U_44245", "prime_724b17866430", "industry_adjacent_but_eu_exposure_unproven"),
        ("U_20244", "prime_c296ae16c87e", "china_is_not_cny_exposure_do_not_broaden_blindly"),
        ("U_111822", "vedomosti_economics_eb1cd6b442aa", "school_repair_lexical_gap_eligibility_unknown"),
        ("U_111822", "lenta_economics_44ad8aeab2bc", "negative_observed_construction_vs_fish"),
        ("U_44245", "vedomosti_economics_978db84a88c9", "negative_observed_cars_vs_agro_export_tax"),
    ]
    audit_pairs = []
    for cid, eid, hypothesis in extra_pairs:
        pair_id = f"{cid}:{eid}"
        p, event = companies[cid], event_map[eid]
        audit_pairs.append({
            "pair_id": pair_id,
            "company_id": cid,
            "event_id": eid,
            "source_url": news[eid].url,
            "title": news[eid].title,
            "lead": news[eid].lead,
            "company_activity": p["raw"]["MAINOKVED_NAME"],
            "company_activity_provenance": p["provenance"]["raw"]["MAINOKVED_NAME"],
            "event_facts": [f.model_dump() for f in event.facts],
            "discovery_member": pair_id in discovery,
            "diagnostic_hypothesis": hypothesis,
            "saved_semantic_decision": diagnostics.get(pair_id, {}).get("v2_decision", "not_inferred"),
            "human_decision": None,
            "independent_human": False,
        })
    registry = []
    for row in sorted(primary, key=lambda r: r["pair_id"]):
        c = traces[row["pair_id"]]["context"]
        registry.append({
            "pair_id": row["pair_id"],
            "company_id": row["company_id"],
            "event_id": row["event_id"],
            "topic_family": row["diagnostic"]["topic_family"],
            "observed_company_facts": c["company_features"],
            "observed_event_facts": c["event_facts"],
            "principal_exposure_required": row["diagnostic"]["required_evidence"],
            "source_availability": {
                "local_profile": "existing_115_profile_with_raw_provenance",
                "article": "title_only" if row["diagnostic"]["source_context_limited"] else "title_and_lead_not_fulltext",
                "principal_company_documents": "not_present_for_anonymous_company_id",
                "authorized_next_source": "team/company-supplied_assortment_contract_or_eligibility_record_with_provenance; no_deanonymization",
            },
            "result": row["v2_decision"],
            "new_company_evidence": [],
            "reviewer_status": "ai_assisted_pending_human_review",
        })
    packet, key = [], []
    # Deterministic mixed saved/development/outside-pool sample, no model answer in facts.
    ids = sorted(r["pair_id"] for r in primary if r["split"] == "observed_holdout")
    ids += ["U_27148:lenta_economics_f4d0150d0da1", "U_19717:lenta_economics_f3f87595fbc2", "U_3263:cbr_events_215d3dba6fb0", "U_102920:vedomosti_economics_3df4d6cbe7d2"]
    ids += [r["pair_id"] for r in audit_pairs if r["pair_id"] not in ids][:4]
    for pair_id in ids:
        cid, eid = pair_id.split(":", 1)
        case_id = "R-" + hashlib.sha256(pair_id.encode()).hexdigest()[:8]
        p, event = companies[cid], event_map[eid]
        fields = ("MAINOKVED_CODE", "MAINOKVED_NAME", "REGION", "CITY", "FTS_FLAG", "FTS_COUNTRY_NAME", "AMOUNT_WORKERS_FNS_GRADATION", "CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK", "CL_PRODUCT_DEP_MARK")
        packet.append({
            "review_case_id": case_id,
            "company_id": cid,
            "event_id": eid,
            "source": news[eid].model_dump(mode="json"),
            "event_facts": [f.model_dump() for f in event.facts],
            "company_facts": [{"path": "raw." + field, "value": p["raw"][field], "provenance": p["provenance"]["raw"][field]} for field in fields],
            "input_limits": ["Registered activity is not a product/contract book", "FTS does not establish direction/goods/currency", "Product flags do not establish balances/rates", "Current workforce and profile observation date unknown"],
            "human_decision": None,
            "human_principal_exposure": None,
            "human_required_evidence": None,
            "human_reviewer": None,
        })
        key.append({"review_case_id": case_id, "pair_id": pair_id, "model_and_ai_diagnostic": diagnostics.get(pair_id), "discovery_member": pair_id in discovery, "human_label": None})
    with gzip.open(ROOT / "ml/.scratch/ml042/decisions.jsonl.gz", "rt", encoding="utf-8") as f:
        economic = [json.loads(line) for line in f]
    profile_audit = {
        "profiles": len(profiles),
        "raw_fields": sorted(set().union(*(set(p["raw"]) for p in profiles))),
        "raw_field_nonempty_counts": {k: sum(bool(p["raw"].get(k, "").strip()) for p in profiles) for k in profiles[0]["raw"]},
        "all_raw_fields_have_provenance": all(set(p["raw"]) <= set(p["provenance"]["raw"]) for p in profiles),
        "source_hashes": sorted({v["sha256"] for p in profiles for v in p["provenance"]["raw"].values()}),
        "new_verified_principal_exposure_facts": 0,
        "reason": "All available 24 raw company columns already occur in frozen profiles. Payment/group aggregates do not establish contract purpose, currency, pay bands or legal eligibility. Checked-in synthetic CSV has a different source hash and cannot enrich these real profiles.",
    }
    return {
        "version": "ml045-offline-evidence-evaluation/1",
        "live_calls": 0,
        "independent_human": False,
        "human_labels_completed": 0,
        "scope": "Observed post-hoc AI-assisted diagnostics, no precision/recall claim and no frozen benchmark rewrite.",
        "corpus": {"news": len(news), "events": len(events), "profiles": len(profiles), "discovery_pairs": len(discovery), "economic_matrix_pairs": len(economic), "economic_accepted": sum(r["decision"]["accepted"] for r in economic)},
        "all_60_saved_observations": summarize(rows),
        "primary_36_unique_high_pairs": summarize(primary),
        "development_24_high": summarize([r for r in primary if r["split"] == "development"]),
        "observed_holdout_12": summarize([r for r in primary if r["split"] == "observed_holdout"]),
        "demonstration_companies": {cid: {"activity": companies[cid]["raw"]["MAINOKVED_NAME"], "discovery_candidates": sum(p["company_id"] == cid for p in discovery.values()), "assessed": [r for r in primary if r["company_id"] == cid], "new_supported_cards": 0} for cid in SHOWCASE},
        "rows": rows,
        "discovery_audit": audit_pairs,
        "profile_audit": profile_audit,
        "evidence_gap_registry": registry,
        "blind_review_packet": packet,
        "separate_answer_key": key,
        "human_packet_instructions": "Review facts first without opening answer-key.json. Record independent applicability, principal exposure and missing evidence. Existing holdout already observed by model authors; this is a new human-review queue, not an unseen model benchmark.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    result = evaluate()
    for filename, payload in (
        ("evidence-evaluation.json", result),
        ("blind-review-packet.json", result["blind_review_packet"]),
        ("answer-key.json", result["separate_answer_key"]),
        ("evidence-gap-registry.json", result["evidence_gap_registry"]),
    ):
        with (args.output / filename).open("x", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
    print(json.dumps(result["primary_36_unique_high_pairs"], ensure_ascii=False))


if __name__ == "__main__":
    main()
