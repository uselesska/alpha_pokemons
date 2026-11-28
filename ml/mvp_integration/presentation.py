"""Lossless presentation of validated claims; editorial fields need review.

No LLM calls, new economic claims, inferred exposure, or generated probabilities.
"""

import json
import re
from datetime import UTC, datetime
from functools import cache
from urllib.parse import quote

from radar_ai.schemas.insight import FEATURE_REF_PATTERN, Insight

from ml.alfa_research import ROOT, VERSION, VERSION_V2
from ml.alfa_research.curated import VERSION as CURATED_VERSION
from ml.business_analysis_v1.contracts import ContextV2, DraftV2
from ml.fulltext_recommendations import validate_candidate
from ml.semantic_feed_v1.semantic import fingerprint


def feature_ref(column):
    if re.fullmatch(FEATURE_REF_PATTERN, column):
        return column
    return f"profile_field:{quote(column, safe='')}"


@cache
def bank_catalog():
    catalog = ROOT / "data/alfa-research/catalog.json"
    if not catalog.exists():
        return {}
    return {
        item["id"]: item
        for item in json.loads(catalog.read_text(encoding="utf-8"))["items"]
    }


def bank_review_method(source):
    version = source.get("context_version")
    if version == CURATED_VERSION:
        return "manual_transcription"
    if version == VERSION:
        return "ocr_visual_comparison"
    if version == VERSION_V2:
        return "ocr_ai_visual_comparison"
    return None


def present(candidate, item, *, ratings, created_at=None):
    validate_candidate(candidate, item)
    payload = candidate["ml_payload"]
    analysis = payload["business_analysis"]
    if analysis["findings"] or analysis["critic"] != {
        "findings": [],
        "decision": "accept_for_review",
    }:
        raise ValueError("candidate_not_validated")
    context = ContextV2.model_validate(analysis["context"])
    draft = DraftV2.model_validate(analysis["draft"])
    if draft.outcome != "substantive_analysis" or payload.get("published") is not False:
        raise ValueError("candidate_not_reviewable")
    if payload["input_fingerprint"] != fingerprint(item.model_dump(exclude={"job_id"})):
        raise ValueError("candidate_input_mismatch")
    key = fingerprint(candidate)[:24]
    features = {feature.id: feature for feature in context.company_features}
    feature_refs = {
        ident: feature_ref(feature.source["column"])
        for ident, feature in features.items()
    }
    evidence = {fact.id: fact for fact in context.facts}
    evidence.update({bank.id: bank for bank in context.bank_position})
    evidence.update(features)

    def claim(value, *, kind="ai_inference"):
        if any(ref not in evidence for ref in value.evidence_ids):
            raise ValueError("unknown_evidence")
        if any(ref not in features for ref in value.feature_ids):
            raise ValueError("unknown_feature")
        source_ids = []
        citations = []
        for ref in dict.fromkeys(value.evidence_ids):
            entry = evidence[ref]
            source_id = entry.source["ref"] if entry.kind == "news" else ref
            source_ids.append(source_id)
            if entry.kind in ("news", "bank"):
                citations.append({"source_id": source_id, "quote": entry.text})
        return {
            "kind": kind,
            "text": value.text,
            "source_ids": list(dict.fromkeys([*source_ids, *value.feature_ids])),
            "citations": citations,
            "feature_refs": [feature_refs[ref] for ref in value.feature_ids],
        }

    sources = [
        {
            "id": "news:" + item.news.id,
            "type": "news",
            "title": item.news.title,
            "url": item.news.url,
            "published_at": item.news.published_at,
            "publisher": item.news.source_id,
        }
    ]
    for ident, feature in features.items():
        sources.append(
            {
                "id": ident,
                "type": "profile",
                "title": feature.source["column"],
                "excerpt": feature.text,
            }
        )
    catalog_sources = {source["id"]: source for source in candidate["sources"]}
    for bank in context.bank_position:
        if bank.id not in catalog_sources:
            continue
        source = catalog_sources[bank.id]
        doc_id = source["document_id"]
        meta = bank_catalog().get(doc_id, {})
        sources.append(
            {
                "id": bank.id,
                "type": "alfa",
                "title": meta.get("title") or source.get("title") or doc_id,
                "publisher": "Альфа-Банк",
                "url": meta.get("url"),
                "bank_document": {
                    "id": doc_id,
                    "date": source["date"],
                    "page": source["page"],
                    "review_method": bank_review_method(source),
                    "assertion_status": bank.assertion_status
                    if bank.assertion_status in {"occurred", "forecast", "opinion"}
                    else None,
                },
                "excerpt": bank.text,
                "stale": source["stale"],
                "published_at": source["date"] + "T00:00:00+00:00"
                if len(source["date"]) == 10
                else None,
            }
        )
    facts = [claim(value, kind="fact") for value in draft.confirmed_facts]
    # All prose comes from previously validated claims. No truncation or paraphrase.
    why = [
        claim(value)
        for value in draft.personalized_conclusions
        + draft.mechanism
        + draft.consequences
    ]
    risks = [
        dict(claim(value), level=ratings["consequence_level"], horizon=None)
        for value in draft.risks
    ]
    opportunities = [
        dict(claim(value), level=ratings["consequence_level"], horizon=None)
        for value in draft.opportunities
    ]
    actions = [
        dict(
            claim(value),
            action_type={"action": "step", "question": "question"}.get(value.status, "scenario"),
            bank_product=None,
        )
        for value in draft.actions
    ]
    gaps = list(
        dict.fromkeys(
            draft.assumptions
            + draft.data_gaps
            + draft.uncertainty
            + [
                ratings.get("assessment", {}).get(
                    "limitation",
                    "Оценки влияния и релевантности заданы редакционно для демонстрации и не являются вероятностями или оценкой размера эффекта.",
                ),
                "Источник новости закреплён на исторической версии; эта карточка не описывает текущую рыночную ситуацию.",
            ]
        )
    )
    if draft.bank_view:
        gaps.append(
            "Позиция банка приведена на дату исторического документа; это не текущий прогноз банка."
        )
    result = Insight.model_validate(
        {
            "id": "ins_ml_" + key,
            "company_id": item.company_id,
            "role": item.role,
            "created_at": created_at or datetime.now(UTC),
            "headline": item.news.title,
            "impact": ratings["impact"],
            "event": {
                "title": item.news.title,
                "event_type": payload["event"]["event_type"],
                "published_at": item.news.published_at,
                "facts": facts,
            },
            "relevance": {
                "score": ratings["relevance_score"],
                "matched_features": [
                    {"ref": feature_refs[ident], "label": feature.text, "weight": None}
                    for ident, feature in features.items()
                ],
                "explanation": draft.personalized_conclusions[0].text,
                **(
                    {"assessment": ratings["assessment"]}
                    if "assessment" in ratings
                    else {}
                ),
            },
            "why_it_matters": why,
            "risks": risks,
            "opportunities": opportunities,
            "actions": actions,
            "bank_view": [claim(value, kind="alfa_view") for value in draft.bank_view],
            "sources": sources,
            "confidence": ratings["confidence"],
            "data_gaps": gaps,
            "trace_id": "tr_ml_" + key,
        }
    )
    return result.model_dump(mode="json")
