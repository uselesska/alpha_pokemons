"""Optional enrichment; all Light failures leave the standalone rule artifact intact."""

from pydantic import ValidationError

from ml.eval.impact_metrics import proposal_metrics

from ..contracts import CorpusEvent, fingerprint
from ..discovery import discover
from .engine import pending_result, request_for, validate_response
from .gateway import Receipt
from .journal import LightBlocked
from .merge import combine


class Replay:
    def __init__(self, entries, *, journal=None):
        self.responses = {}
        self.journal = journal
        for row in entries:
            key = row["request_key"]
            response = row["response"]
            if key in self.responses and fingerprint(response) != fingerprint(
                self.responses[key]
            ):
                raise ValueError("conflicting_replay_responses")
            self.responses[key] = response

    def __call__(self, request):
        if request["execution_mode"] != "fixture_replay":
            raise ValueError("replay_requires_fixture_mode")
        if request["request_key"] not in self.responses:
            raise LightBlocked("replay_missing", "pending")
        response = self.responses[request["request_key"]]
        if self.journal:
            response = self.journal.replay(request, response)
        return Receipt(response, "fixture_replay:" + request["request_key"])


def analyze(
    event,
    *,
    infer=None,
    model="google/gemma-4-26b-a4b-it",
    mode="fixture_replay",
    provider_id="fixture-replay",
    max_tokens=4096,
    prompt_version="event-impact-light/1",
):
    rules = discover(event)
    request = request_for(
        event,
        model=model,
        mode=mode,
        provider_id=provider_id,
        max_tokens=max_tokens,
        prompt_version=prompt_version,
    )
    if infer is None:
        light = pending_result(
            event,
            request,
            status="disabled",
            reason="light_not_enabled",
            mode="disabled",
        )
    elif rules.status == "needs_review":
        light = pending_result(
            event, request, status="needs_review", reason="upstream_integrity_review"
        )
    else:
        try:
            receipt = infer(request)
            light = validate_response(
                event, request, receipt.response, receipt_ref=receipt.ref
            )
        except LightBlocked as exc:
            light = pending_result(event, request, status=exc.status, reason=exc.reason)
        except (ValidationError, ValueError, TypeError):
            light = pending_result(
                event,
                request,
                status="failed",
                reason="invalid_light_request_or_response",
            )
        except Exception:  # noqa: BLE001 -- isolate enrichment failures; never echo provider/key text
            light = pending_result(
                event, request, status="failed", reason="light_technical_error"
            )
    return rules, light, combine(rules, light)


def process_records(
    records,
    *,
    infer=None,
    persist=None,
    limit=1000,
    prompt_version="event-impact-light/1",
    judgments=(),
):
    result = []
    counts = {
        key: 0
        for key in (
            "complete",
            "partial",
            "failed",
            "pending",
            "disabled",
            "needs_review",
            "invalid",
        )
    }
    limited = False
    light_results = []
    for number, raw in enumerate(records, 1):
        if len(result) >= limit:
            limited = True
            break
        try:
            if isinstance(raw, dict) and "error" in raw:
                raise ValueError("source_integrity_error")
            event = CorpusEvent.model_validate(raw)
            rules, light, combined = analyze(
                event, infer=infer, prompt_version=prompt_version
            )
            if persist:
                persist(rules, light, combined)
            counts[light.status] += 1
            light_results.append(light)
            result.append(
                {
                    "record": number,
                    "rules": rules.model_dump(),
                    "light": light.model_dump(),
                    "combined": combined.model_dump(),
                }
            )
        except (ValueError, TypeError, ValidationError):
            counts["invalid"] += 1
            result.append(
                {
                    "record": number,
                    "status": "invalid",
                    "reason": "invalid_event_or_evidence",
                }
            )
    return {
        "schema_version": "impact-light-report/1",
        "execution_mode": "fixture_replay" if infer else "disabled",
        "llm_requests": 0 if infer is None or isinstance(infer, Replay) else None,
        "metrics": proposal_metrics(light_results, judgments),
        "counts": counts,
        "limit_reached": limited,
        "records": result,
    }
