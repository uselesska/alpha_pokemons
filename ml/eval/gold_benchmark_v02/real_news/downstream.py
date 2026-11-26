import json
import re
from collections import Counter
from datetime import date
from itertools import groupby

from ml.eval.discovery_v3.rules import REGIONAL_CONFIG, score_event
from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    assess_event,
    features,
)
from ml.fulltext_recommendations.contracts import Input, News
from ml.mvp_integration.corpus_events import build
from ml.night_event_corpus.event_matching.matching import make_report
from ml.night_event_corpus.event_matching.review import ReviewError, review_pair
from ml.semantic_feed_v1.semantic import fingerprint

from .shared_cards import event_card, role_cards
from .worker import INPUTS, ROOT, DispatchError, now, read, rows, write

ROLES = ("owner", "ceo", "cfo", "chief_accountant", "treasurer")


def corpus(run):
    records, observations = {}, []
    for path in sorted((ROOT / "extractions").glob("*.json")):
        data = read(path)
        source = run.news[data["news_id"]]
        news = News.model_validate(source.model_dump())
        for record in data["events"]:
            raw = record["payload"]
            event = build(raw, news, record["key"])
            if event is None:
                raise ValueError("validated_corpus_event_not_convertible")
            ident = event["event_id"]
            records[ident] = (event, news)
            observations.append(
                {
                    "event_id": ident,
                    "version": 1,
                    **{
                        name: raw[name]
                        for name in (
                            "category",
                            "subject",
                            "modality",
                            "event_date_text",
                        )
                    },
                    "sources": [
                        {
                            "source_news_id": news.id,
                            "news_version_id": data["version"],
                            "published_at": news.published_at,
                            "date_guessed": news.date_guessed,
                            "evidence": raw["facts"],
                        }
                    ],
                }
            )
    return records, observations


def group_events(run, observations):
    run.phase = "event_grouping"
    output = ROOT / "event-grouping.json"
    rules = make_report(observations)
    pending = sum(
        row["decision"] == "uncertain" or row["decision"] == "possible_correction"
        for row in rules["decisions"]
    )
    run.summary.update(
        group_candidates=len(rules["decisions"]),
        group_review_upper_bound=pending,
        group_reviews_done=0,
    )
    run.progress()
    if output.exists():
        result = read(output)
    else:

        def review(left, right, reason):
            run.checkpoint()
            scope = [left["event_id"], right["event_id"]]
            file = ROOT / "group-reviews" / (fingerprint(scope) + ".json")
            if file.exists():
                result = read(file)
            else:

                def call(request):
                    stage = "grouping_" + request["stage"]
                    payload = {
                        key: value
                        for key, value in request.items()
                        if key
                        not in {
                            "stage",
                            "prompt_version",
                            "connect_timeout",
                            "read_timeout",
                        }
                    }
                    try:
                        return json.loads(run.gateway.submit(stage, scope, payload))
                    except (DispatchError, ValueError):
                        raise ReviewError("group_gateway_or_invalid_json") from None

                result = review_pair(left, right, call, escalate_reason=reason)
                for attempt in result.get("attempts", []):
                    if attempt["stage"] == "glm_high":
                        attempt["stage"] = "glm_low_recheck"
                    attempt["reasoning_effort"] = "low"
                    attempt["max_tokens"] = 20000
                write(file, result)
            run.summary["group_reviews_done"] += 1
            run.progress()
            return result

        result = make_report(observations, review=review)
        write(output, result)
    run.summary["group_reviews_done"] = len(
        list((ROOT / "group-reviews").glob("*.json"))
    )
    run.summary.update(
        group_proposals=len(result["groups"]), group_decisions=result["counts"]
    )
    run.progress()
    return result


class Inference:
    def __init__(self, gateway, scope):
        self.gateway, self.scope = gateway, scope

    def complete(self, request):
        stage = (
            "semantic_recheck"
            if request["model"].startswith("deepseek/")
            else "semantic"
        )
        return self.gateway.submit(stage, self.scope, request)


def item(run, news, profile, role, number):
    uid = profile["company_id"]
    return Input(
        schema_version="recommendation-input/1",
        job_id=number,
        company_id=uid,
        role=role,
        pipeline_version=PREPARED_PIPELINE_VERSION,
        news_input_version_id=run.versions[news.id]["news_version_id"],
        company_profile_version_id=run.profile_versions[uid],
        profile_schema_version="1.0",
        news=news,
        company_profile=profile,
    )


def discover(run, records, profiles, grouping):
    run.phase = "discovery"
    grouped_members = {
        row["event_id"]
        for group in grouping["groups"]
        if group["eligible_for_apply"] and not group["requires_manual_review"]
        for row in group["members"][1:]
    }
    queue = []
    skipped = 0
    count = Counter()
    path = ROOT / "discovery.jsonl"
    tmp = path.with_suffix(".tmp")
    run.summary.update(
        discovery_pairs_done=0,
        discovery_routes=count,
        discovery_pairs_total=(len(records) - len(grouped_members)) * len(profiles),
    )
    with tmp.open("w", encoding="utf-8") as file:
        for ident, (event, news) in records.items():
            run.checkpoint()
            if ident in grouped_members:
                skipped += 1
                continue
            for uid, profile in profiles.items():
                result = score_event(news, event, profile, REGIONAL_CONFIG)
                route = result["route"]
                count[route] += 1
                file.write(
                    json.dumps(
                        {
                            "event_id": ident,
                            "news_id": news.id,
                            "company_id": uid,
                            **result,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                if route in {"high", "review"}:
                    queue.append((ident, uid, route))
            run.summary["discovery_pairs_done"] = sum(count.values())
            run.progress()
    tmp.replace(path)
    run.summary.update(
        discovery_pairs_total=sum(count.values()),
        events_folded_by_automatic_grouping=skipped,
        semantic_pairs_total=len(queue),
    )
    return queue


def semantic(run, queue, records, profiles, profile_features):
    run.phase = "semantic"
    walk = []
    counts = Counter()
    run.summary.update(semantic_pairs_done=0, semantic_status=counts, role_jobs_total=0)
    run.progress()
    for number, (event_id, uid, route) in enumerate(queue, 1):
        run.checkpoint()
        event, news = records[event_id]
        scope = [event_id, uid]
        path = ROOT / "semantic" / f"{number:06}.json"
        if path.exists():
            result = read(path)
            if result["event_id"] != event_id or result["company_id"] != uid:
                raise ValueError("semantic_checkpoint_identity_changed")
        else:
            inference = Inference(run.gateway, scope)
            identity = {
                "event_id": event_id,
                "news_id": news.id,
                "company_id": uid,
                "route": route,
            }
            try:
                assessment = assess_event(
                    item(run, news, profiles[uid], ROLES[0], number),
                    event,
                    profile_features[uid],
                    inference,
                )
                decision, _trace, _errors = assessment
                result = {
                    **identity,
                    "assessment": assessment,
                    "status": decision["result"]["decision"]
                    if decision
                    else "failed_validation",
                }
            except (DispatchError, ValueError, TypeError) as exc:
                result = {
                    **identity,
                    "status": "failed",
                    "error": str(exc)
                    if isinstance(exc, DispatchError)
                    else type(exc).__name__,
                }
            write(path, result)
        counts[result["status"]] += 1
        if result["status"] in ("direct", "supported_conditional"):
            walk.extend(
                (event_id, uid, role, tuple(result["assessment"])) for role in ROLES
            )
        run.summary.update(semantic_pairs_done=number, role_jobs_total=len(walk))
        run.progress()
    return walk


def is_historical(event, as_of):
    """Use an explicit date on a scheduled event, never a guessed news date."""
    if event["assertion_status"] != "announced":
        return False
    value = event["temporal_status"]
    match = re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])-([0-2]\d|3[01])\b", value)
    if match:
        try:
            return date.fromisoformat(match[0]) < as_of
        except ValueError:
            return False
    months = [
        "января",
        "февраля",
        "марта",
        "апреля",
        "мая",
        "июня",
        "июля",
        "августа",
        "сентября",
        "октября",
        "ноября",
        "декабря",
    ]
    match = re.search(
        r"\b([0-3]?\d)\s+(" + "|".join(months) + r")\s+(20\d{2})\b", value.lower()
    )
    if not match:
        return False
    try:
        return date(int(match[3]), months.index(match[2]) + 1, int(match[1])) < as_of
    except ValueError:
        return False


def cards(run, queue, records):
    unique_events = list(dict.fromkeys(row[0] for row in queue))
    run.phase = "shared_event_cards"
    run.summary.update(
        shared_events_total=len(unique_events),
        shared_events_done=0,
        shared_events_approved=0,
        shared_status=Counter(),
    )
    run.progress()
    shared_cards = {}
    for number, ident in enumerate(unique_events, 1):
        run.checkpoint()
        path = ROOT / "shared" / (fingerprint(ident) + ".json")
        if path.exists():
            saved = read(path)
        else:
            result = event_card(records[ident][0], run.gateway.submit)
            saved = {"event_id": ident, **result}
            write(path, saved)
        if saved["event_id"] != ident:
            raise ValueError("shared_checkpoint_identity_changed")
        if saved["status"] == "candidate":
            shared_cards[ident] = saved
        run.summary["shared_status"][saved["status"]] += 1
        run.summary.update(
            shared_events_done=number, shared_events_approved=len(shared_cards)
        )
        run.progress()

    run.phase = "role_cards"
    counts, revisions, reasons = Counter(), Counter(), Counter()
    index = []
    run.summary.update(
        role_jobs_done=0,
        role_status=counts,
        role_revisions=revisions,
        role_reasons=reasons,
        typed_cards=0,
        conditional_cards=0,
        historical_cards=0,
        role_bundles_done=0,
        role_bundles_total=len({row[:2] for row in queue}),
    )
    run.progress()

    def progress(step, attempt):
        run.checkpoint()
        run.summary.update(card_step=step, role_attempt=attempt + 1)
        run.progress()

    for identity, jobs in groupby(queue, key=lambda row: row[:2]):
        run.checkpoint()
        ident, uid = identity
        event, news = records[ident]
        group = list(jobs)
        roles = [row[2] for row in group]
        path = ROOT / "role-bundles" / (fingerprint(identity) + ".json")
        if path.exists():
            saved = read(path)
        else:
            shared = shared_cards.get(ident)
            if shared is None:
                outcomes = {
                    role: {
                        "status": "blocked_by_shared_card",
                        "reason": "shared_not_approved",
                    }
                    for role in roles
                }
            else:
                try:
                    outcomes = role_cards(
                        shared,
                        group[0][3],
                        roles,
                        run.gateway.submit,
                        historical=is_historical(event, run.as_of),
                        progress=progress,
                    )
                except (KeyError, ValueError, TypeError) as exc:
                    outcomes = {
                        role: {"status": "failed", "reason": type(exc).__name__}
                        for role in roles
                    }
            run.checkpoint()
            saved = {
                "event_id": ident,
                "news_id": news.id,
                "company_id": uid,
                "roles": outcomes,
            }
            write(path, saved)
        if (saved["event_id"], saved["company_id"]) != identity or set(
            saved["roles"]
        ) != set(roles):
            raise ValueError("role_checkpoint_identity_changed")
        for role, result in saved["roles"].items():
            counts[result["status"]] += 1
            if result.get("reason"):
                reasons[result["status"] + ":" + result["reason"]] += 1
            if result.get("revised"):
                revisions[result["status"]] += 1
            if result.get("card"):
                card = result["card"]
                run.summary["typed_cards"] += 1
                run.summary["conditional_cards"] += (
                    card["relation"] == "supported_conditional"
                )
                run.summary["historical_cards"] += card["historical"]
            index.append(
                {
                    "event_id": ident,
                    "news_id": news.id,
                    "company_id": uid,
                    "role": role,
                    "status": result["status"],
                    "artifact": str(path.relative_to(ROOT)),
                    "feed_card": "card" in result,
                }
            )
        run.summary.update(role_jobs_done=len(index), card_step="saved")
        run.summary["role_bundles_done"] += 1
        run.progress()
    write(ROOT / "cards-index.json", index)


def process(run):
    records, observations = corpus(run)
    profiles = {row["company_id"]: row for row in run.profile_rows}
    run.profile_versions = {}
    for version in rows(INPUTS / "profile_versions.jsonl"):
        uid = version["company_id"]
        if fingerprint(profiles[uid]) != version["profile_fingerprint"]:
            raise ValueError("profile_fingerprint_changed")
        run.profile_versions[uid] = version["profile_version_id"]
    assert set(profiles) == set(run.profile_versions)
    profile_features = {uid: features(profile) for uid, profile in profiles.items()}
    write(ROOT / "observations.json", observations)
    grouping = group_events(run, observations)
    queue = discover(run, records, profiles, grouping)
    role_jobs = semantic(run, queue, records, profiles, profile_features)
    cards(run, role_jobs, records)
    run.checkpoint()
    write(
        ROOT / "completion.json",
        {
            "finished_at": now(),
            "summary": run.summary,
            "gateway": run.gateway.stats,
            "by_model": run.gateway.by_model,
        },
    )
