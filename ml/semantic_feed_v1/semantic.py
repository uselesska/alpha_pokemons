"""Opt-in semantic/1: grounded context, versioned requests and immutable replay."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from ml.company_event_matching_v1.matching import checked
from ml.company_profiles_v1.contracts import PRODUCT_FIELDS, validate
from ml.news_events_v1.contracts import Assertion, NewsEvent, NewsSnapshot, Strict

VERSION = "semantic/1"
PROMPT_VERSION = "semantic-prompt/1"
SCHEMA_VERSION = "semantic-decision/1"
MODEL = "z-ai/glm-5.3-flash"
PROMPT = Path(__file__).with_name("semantic-prompt-v1.txt").read_text(encoding="utf-8")


class Decision(Strict):
    schema_version: Literal["semantic-decision/1"]
    pair_id: str
    event_id: str
    company_id: str
    decision: Literal[
        "direct",
        "supported_conditional",
        "thematic_needs_evidence",
        "no_match",
        "verification_unavailable",
    ]
    event_modality: Assertion
    event_evidence_refs: list[str]
    company_feature_refs: list[str]
    economic_bridge: str = Field(min_length=1, max_length=4000)
    realization_conditions: list[str]
    missing_evidence: list[str]
    unsupported_premises: list[str]
    short_rationale: str = Field(min_length=1, max_length=4000)
    reviewer_status: Literal["ai_assisted_pending_review"]
    independent_human: Literal[False]


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def build_context(profile, event, news, discovery):
    event = NewsEvent.model_validate(event.model_dump())
    news = NewsSnapshot.model_validate(news.model_dump())
    validate(profile)
    checked(event, news)
    if (
        profile["raw"]["SYNTHETIC_U"] != profile["company_id"]
        or profile["quality"]["raw_id_conflict"]
    ):
        raise ValueError("company identity conflict")
    uid = profile["company_id"]
    if (
        discovery.get("company_id", uid) != uid
        or discovery.get("news_id", news.id) != news.id
    ):
        raise ValueError("discovery identity mismatch")
    event_id = discovery.get("event_id", event.news_id)
    if event_id != event.news_id:
        raise ValueError("discovery event identity mismatch")
    fields = [
        "MAINOKVED_CODE",
        "MAINOKVED_NAME",
        "REGION",
        "CITY",
        "FTS_FLAG",
        "FTS_COUNTRY_NAME",
        "AMOUNT_WORKERS_FNS_GRADATION",
        "AMOUNT_WORKERS_SPARK_GRADATION",
        *PRODUCT_FIELDS,
    ]
    features = []
    identity_source = profile["provenance"]["raw"]["SYNTHETIC_U"]
    for field in fields:
        source = profile["provenance"]["raw"][field]
        if source["column"] != field or any(
            source[key] != identity_source[key]
            for key in ("file", "sha256", "source_row")
        ):
            raise ValueError("profile provenance column mismatch")
        if profile["raw"][field].strip():
            features.append(
                {
                    "id": f"profile:{uid}:raw.{field}",
                    "value": profile["raw"][field],
                    "path": "raw." + field,
                    "source": source,
                    "observed_active": (
                        profile["raw"][field] in ("1", "1.0")
                        if field in PRODUCT_FIELDS + ["FTS_FLAG"]
                        else None
                    ),
                }
            )
    facts = [
        {
            "id": f"news:{news.id}:fact:{i}",
            **f.model_dump(),
            "source_ref": event.source_ref,
            "url": news.url,
        }
        for i, f in enumerate(event.facts)
    ]
    excerpts = [
        {
            "id": f"news:{news.id}:{field}",
            "field": field,
            "quote": getattr(news, field),
            "source_ref": event.source_ref,
            "url": news.url,
        }
        for field in ("title", "lead")
        if getattr(news, field)
    ]
    return {
        "schema_version": "semantic-context/1",
        "pair_id": f"{uid}:{event_id}",
        "company_id": uid,
        "event_id": event_id,
        "news_id": news.id,
        "event_type": event.event_type,
        "event_modality": event.assertion_status,
        "event_status": event.status,
        "event_facts": facts,
        "source_excerpts": excerpts,
        "source": {
            "url": news.url,
            "source_id": news.source_id,
            "published_at": news.published_at,
            "date_guessed": news.date_guessed,
        },
        "company_features": features,
        "limitations": event.information_gaps + profile["data_gaps"],
        "discovery": discovery,
        "event_fingerprint": fingerprint(event.model_dump()),
        "profile_fingerprint": fingerprint(profile),
    }


def request(context, *, model=MODEL, reasoning_effort=None, max_tokens=None):
    if (
        not isinstance(model, str)
        or not model
        or (max_tokens is not None and (type(max_tokens) is not int or max_tokens < 1))
    ):
        raise ValueError("invalid generation settings")
    body = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "semantic_decision",
                "strict": True,
                "schema": Decision.model_json_schema(),
            },
        },
    }
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    if reasoning_effort is not None:
        if not isinstance(reasoning_effort, str) or not reasoning_effort:
            raise ValueError("invalid reasoning setting")
        body["reasoning_effort"] = reasoning_effort
    return body


def validate_result(raw, context):
    result = Decision.model_validate_json(raw).model_dump()
    for key in ("pair_id", "event_id", "company_id", "event_modality"):
        if result[key] != context[key]:
            raise ValueError("semantic identity or modality mismatch")
    allowed_news = {
        f["id"] for f in context["event_facts"] + context["source_excerpts"]
    }
    allowed_company = {f["id"] for f in context["company_features"]}
    if (
        not set(result["event_evidence_refs"]) <= allowed_news
        or not set(result["company_feature_refs"]) <= allowed_company
    ):
        raise ValueError("semantic evidence reference mismatch")
    accepted = result["decision"] in ("direct", "supported_conditional")
    if accepted:
        inactive_refs = {
            feature["id"]
            for feature in context["company_features"]
            if feature["observed_active"] is False
        }
        if inactive_refs.intersection(result["company_feature_refs"]):
            raise ValueError("inactive company flag is not observed exposure")
        fact_ids = {f["id"] for f in context["event_facts"]}
        if (
            not fact_ids.intersection(result["event_evidence_refs"])
            or not result["company_feature_refs"]
            or result["unsupported_premises"]
        ):
            raise ValueError("unsupported semantic bridge")
        if context["event_status"] == "insufficient_data":
            raise ValueError("insufficient event evidence")
        if (
            result["decision"] == "supported_conditional"
            and not result["realization_conditions"]
        ):
            raise ValueError("conditional realization conditions required")
        if result["decision"] == "direct" and (
            result["realization_conditions"]
            or result["missing_evidence"]
            or context["event_modality"] not in ("occurred", "announced")
        ):
            raise ValueError("direct applicability not established")
    return result


def write_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)


def review(
    profile,
    event,
    news,
    discovery,
    *,
    storage,
    complete=None,
    live=False,
    model=MODEL,
    reasoning_effort=None,
    max_tokens=None,
):
    context = build_context(profile, event, news, discovery)
    body = request(
        context, model=model, reasoning_effort=reasoning_effort, max_tokens=max_tokens
    )
    identity = {
        "context": context,
        "request": body,
        "matcher_version": VERSION,
        "prompt_version": PROMPT_VERSION,
        "schema_version": SCHEMA_VERSION,
    }
    key = fingerprint(identity)
    path = Path(storage) / "cache" / f"{key}.json"
    if path.exists():
        trace = json.loads(path.read_text(encoding="utf-8"))
        if trace["identity"] != identity or trace["cache_key"] != key:
            raise ValueError("semantic cache identity mismatch")
        if trace["raw_fingerprint"] != fingerprint(trace["raw_response"]):
            raise ValueError("semantic raw response mismatch")
        decision = (
            validate_result(trace["raw_response"], context)
            if not trace["error"]
            else None
        )
        if decision != trace["result"]:
            raise ValueError("semantic cache result mismatch")
        return {**trace, "cache_hit": True}
    if not live or complete is None:
        return {
            "cache_key": key,
            "cache_hit": False,
            "identity": identity,
            "context": context,
            "result": None,
            "error": "verification_unavailable",
            "status": "cache_miss_offline",
        }
    raw = complete(body, context["pair_id"])
    trace = {
        "cache_key": key,
        "cache_hit": False,
        "identity": identity,
        "context": context,
        "raw_response": raw,
        "raw_fingerprint": fingerprint(raw),
        "result": None,
        "error": None,
        "matcher_version": VERSION,
    }
    try:
        trace["result"] = validate_result(raw, context)
    except ValueError:
        trace["error"] = "verification_unavailable"
    write_new(path, trace)
    return trace
