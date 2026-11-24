"""Prepare and run a paired, diagnostic test using the existing main Semantic.

Four real company/event pairs, same facts/profiles/model in both arms. Only the
untrusted Light candidates differ. No extraction, Analyst, publication or DB writes.
No automatic revisions/retries. This is not an independent gold evaluation.
"""

import argparse
import json
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from ml.eval.impact_metrics import execution_metrics
from ml.eval.scripts.run_light_pilot import save
from ml.event_impact_v1.contracts import CorpusEvent, fingerprint
from ml.event_impact_v1.light.gateway import provider_content
from ml.event_impact_v1.light.journal import LightBlocked
from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    assessment_request,
    discover,
    features,
    semantic_context,
)
from ml.fulltext_recommendations.contracts import Input, News
from ml.semantic_feed_v1.semantic import MODEL
from ml.semantic_feed_v1.semantic_validation_v2 import validate_result_v2

BASE = "https://alfahack-gateway26.ru/v1"


def bind_missing_identity(raw, context):
    """Offline diagnostic binding only; never fix a decision or an exposure.

    Require three matching identities before filling company_id from the paired
    request. Existing conflicting IDs or human-review claims always fail closed.
    Original response remains immutable; caller records this separate transform.
    """
    data = json.loads(raw)
    if any(data.get(k) != context[k] for k in ('pair_id','event_id','event_modality')):
        raise ValueError('cannot_bind_mismatched_semantic_identity')
    if data.get('company_id',context['company_id']) != context['company_id']:
        raise ValueError('conflicting_company_identity')
    if data.get('independent_human',False) is not False:
        raise ValueError('model_cannot_claim_independent_human_review')
    patch = {}
    for key,value in (('company_id',context['company_id']),('independent_human',False)):
        if key not in data:
            data[key] = patch[key] = value
    return json.dumps(data,ensure_ascii=False),patch


def paired_requests(baseline, with_light):
    without_research = {k: v for k, v in with_light.items() if k != "impact_research"}
    if baseline != without_research:
        raise ValueError("ab_facts_or_profile_differ")
    a = assessment_request({**baseline, "impact_research": []})
    b = assessment_request(with_light)
    # Same system prompt in both arms: don't credit generic new instructions to Light.
    a["messages"][0]["content"] = b["messages"][0]["content"]
    return a, b


def paired_outcomes(cases, attempts):
    observed = {(r["case_id"], r["arm"]): r for r in attempts}
    accepted = {"direct", "supported_conditional"}
    semantic = accepted | {"no_match", "thematic_needs_evidence"}
    pairs = []
    for case in cases:
        a = observed.get((case["case_id"], "baseline"), {}).get("decision")
        b = observed.get((case["case_id"], "with_light"), {}).get("decision")
        comparable = a in semantic and b in semantic
        pairs.append(
            {
                "case_id": case["case_id"],
                "baseline": a,
                "with_light": b,
                "comparable": comparable,
                "semantic_addition": b in accepted and a not in accepted
                if comparable
                else None,
                "semantic_loss": a in accepted and b not in accepted
                if comparable
                else None,
                "baseline_shortlisted": bool(case["baseline_shortlist_reasons"]),
            }
        )
    return {
        "pairs": pairs,
        "planned_pairs": len(cases),
        "comparable_pairs": sum(r["comparable"] for r in pairs),
        "semantic_additions_in_test_pool": sum(
            r["semantic_addition"] is True for r in pairs
        ),
        "semantic_losses_in_test_pool": sum(r["semantic_loss"] is True for r in pairs),
        "product_recall_or_ranking_gain": None,
        "independent_quality_verified": False,
    }


def prepare(root, profiles_path, database, output):
    corpus = {
        e.event_id: e
        for e in map(
            CorpusEvent.model_validate,
            json.loads((root / "inputs.private.json").read_text()),
        )
    }
    reviewed = json.loads((root / "live-v3/validation-3.1.private.json").read_text())
    hypotheses = {
        row["light"]["event_id"]: row["light"]["hypotheses"]
        for row in reviewed["records"]
    }
    profiles = {
        p["company_id"]: p
        for p in map(json.loads, profiles_path.read_text().splitlines())
    }
    old = {}
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    for (raw,) in connection.execute(
        "SELECT record FROM items WHERE run_id='corpus-ml063a-final' AND record IS NOT NULL"
    ):
        record = json.loads(raw)
        for event in record.get("events", []):
            old[event["event_id"]] = (record, event)
    connection.close()
    pairs = [
        ("real_cbr_saved_output_2", "U_107248"),
        ("real_cbr_saved_output_2", "U_399189"),
        ("interfax_bd5a72587c3e:4b9ff5f714f3a2ec", "U_12750"),
        ("interfax_bd5a72587c3e:4b9ff5f714f3a2ec", "U_44792"),
    ]
    cases = []
    for number, (event_id, uid) in enumerate(pairs, 1):
        source_event = corpus[event_id]
        if event_id in old:
            record, event = old[event_id]
            news = News.model_validate(record["news"])
            version_id = record["news_input_version_id"]
            projection = "original_saved_fulltext_record"
        else:
            ref = source_event.source_refs[0]
            source = ref.source.model_dump()
            news = News.model_validate(
                {
                    **source,
                    "schema_version": "news-fulltext/1",
                    "id": source["source_id"] + "_" + fingerprint(source["url"])[:12],
                    "categories": [],
                    "text_origin": "article",
                }
            )
            version_id = ref.news_version_id
            event = {
                "event_id": event_id,
                "event_type": source_event.payload.category,
                "assertion_status": source_event.payload.modality,
                "status": "ok",
                "facts": [
                    {
                        **f.model_dump(),
                        "assertion_status": source_event.payload.modality,
                    }
                    for f in source_event.payload.facts
                ],
                "information_gaps": source_event.payload.uncertainty,
                "jurisdiction": "Not supplied in night payload; do not infer company jurisdiction.",
                "subject": source_event.payload.subject,
                "temporal_status": source_event.payload.event_date_text
                or "Not supplied",
                "source_version": ref.input_hash,
            }
            projection = (
                "night_fields_projected_for_existing_semantic_not_a_new_extraction"
            )
        item = Input.model_validate(
            {
                "schema_version": "recommendation-input/1",
                "job_id": number,
                "company_id": uid,
                "role": "cfo",
                "pipeline_version": PREPARED_PIPELINE_VERSION,
                "news_input_version_id": version_id,
                "company_profile_version_id": 1,
                "profile_schema_version": "1.0",
                "company_profile": profiles[uid],
                "news": news.model_dump(),
            }
        )
        observed = features(item.company_profile)
        baseline = semantic_context(item, event, observed)
        with_light = semantic_context(
            item, event, observed, impact_hypotheses=hypotheses[event_id]
        )
        baseline_request, light_request = paired_requests(baseline, with_light)
        cases.append(
            {
                "case_id": f"pair-{number}",
                "company_id": uid,
                "event_id": event_id,
                "profile_fingerprint": fingerprint(profiles[uid]),
                "projection": projection,
                "baseline_shortlist_reasons": discover(
                    profiles[uid], news, version="fulltext-discovery/2"
                ),
                "baseline": baseline_request,
                "with_light": light_request,
            }
        )
    manifest = {
        "schema_version": "semantic-light-ab/1",
        "cases": cases,
        "max_attempts": 8,
        "model": MODEL,
        "max_tokens_per_attempt": 6000,
        "no_retries_or_revisions": True,
        "independent_review": False,
        "policy": "Existing Semantic plus identical research-handling instructions in both arms; only impact_research differs. Not a production feed A/B.",
        "selection": "Diagnostic, non-random. Negative controls test absent named exposure and wholesale-vs-production; not a representative quality sample.",
        "source_inputs_fingerprint": fingerprint(
            [e.model_dump() for e in corpus.values()]
        ),
    }
    manifest["manifest_fingerprint"] = fingerprint(manifest)
    with output.open("x") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    return manifest


def run(manifest, output, key_file, authorization, *, transport=None):
    digest = manifest["manifest_fingerprint"]
    if (
        fingerprint({k: v for k, v in manifest.items() if k != "manifest_fingerprint"})
        != digest
    ):
        raise ValueError("manifest_integrity_error")
    if not authorization.strip() or len(manifest["cases"]) != 4:
        raise ValueError("explicit_authorization_and_four_pairs_required")
    requests = [
        (case["case_id"], arm, case[arm])
        for i, case in enumerate(manifest["cases"])
        for arm in (
            ("baseline", "with_light") if i % 2 == 0 else ("with_light", "baseline")
        )
    ]
    if len(requests) > 8 or any(
        body.get("model") != MODEL or body.get("max_tokens") != 6000
        for _, _, body in requests
    ):
        raise ValueError("request_limits_or_model_mismatch")
    output.mkdir(mode=0o700, exist_ok=False)
    deadline = datetime.now(UTC) + timedelta(minutes=15)
    save(
        output / "authorization.json",
        {
            "authorization": authorization,
            "manifest_fingerprint": digest,
            "max_attempts": 8,
            "prices": "unknown_explicitly_accepted",
            "deadline": deadline.isoformat(),
        },
    )
    key = key_file.read_text().strip()
    if not key:
        raise ValueError("empty_api_key")
    attempts = []
    with httpx.Client(
        transport=transport or httpx.HTTPTransport(retries=0), follow_redirects=False
    ) as client:
        for index, (case_id, arm, body) in enumerate(requests, 1):
            remaining = (deadline - datetime.now(UTC)).total_seconds()
            if remaining <= 2:
                break
            path = output / f"attempt-{index}.json"
            state = {
                "case_id": case_id,
                "arm": arm,
                "request": body,
                "request_fingerprint": fingerprint(body),
                "status": "reserved_unknown_spend",
            }
            with path.open("x") as handle:
                json.dump(state, handle, ensure_ascii=False)
            started = time.perf_counter()
            try:
                response = client.post(
                    BASE + "/chat/completions",
                    json=body,
                    headers={"Authorization": "Bearer " + key},
                    timeout=httpx.Timeout(min(90, remaining - 1), connect=10),
                )
                state["http_status"] = response.status_code
                if response.status_code == 200:
                    data = response.json()
                    state.update(
                        response=data,
                        response_fingerprint=fingerprint(data),
                        status="response_received",
                    )
                    save(path, state)
                    raw = provider_content(data)
                    context = json.loads(body["messages"][1]["content"])
                    state["validation"] = validate_result_v2(raw, context)
                    state["status"] = "validated"
                else:
                    state["status"] = "http_error_unknown_spend"
            except (httpx.HTTPError, LightBlocked, ValueError, TypeError) as exc:
                state["error_type"] = type(exc).__name__
            state["seconds"] = round(time.perf_counter() - started, 3)
            save(path, state)
            row = {
                "case_id": case_id,
                "arm": arm,
                "status": state["status"],
                "http_status": state.get("http_status"),
                "seconds": state["seconds"],
                "usage": state.get("response", {}).get("usage"),
                "decision": (state.get("validation", {}).get("result") or {}).get(
                    "decision"
                ),
            }
            attempts.append(row)
            save(
                output / "summary.json",
                {
                    "manifest_fingerprint": digest,
                    "attempts": attempts,
                    "execution_metrics": execution_metrics(attempts),
                    "paired_outcomes": paired_outcomes(manifest["cases"], attempts),
                    "independent_quality_verified": False,
                },
            )
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if state.get("http_status") in {400, 401, 403, 404, 422, 429}:
                break


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["prepare", "run"])
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument(
        "--root", type=Path, default=Path("ml/.scratch/impact-real-pilot-20261124")
    )
    p.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    p.add_argument(
        "--database",
        type=Path,
        default=Path("ml/.scratch/ml063a-event-corpus/corpus.sqlite3"),
    )
    p.add_argument("--output", type=Path)
    p.add_argument("--key-file", type=Path)
    p.add_argument("--authorization")
    p.add_argument("--allow-unknown-price", action="store_true")
    args = p.parse_args()
    if args.mode == "prepare":
        m = prepare(args.root, args.profiles, args.database, args.manifest)
        print(
            json.dumps(
                {
                    "pairs": len(m["cases"]),
                    "max_requests": 8,
                    "manifest_fingerprint": m["manifest_fingerprint"],
                }
            )
        )
    else:
        if not all(
            [args.output, args.key_file, args.authorization, args.allow_unknown_price]
        ):
            p.error(
                "explicit output/key-file/authorization/allow-unknown-price required"
            )
        run(
            json.loads(args.manifest.read_text()),
            args.output,
            args.key_file,
            args.authorization,
        )
