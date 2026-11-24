"""Bounded diagnostic experiment, separate from the disabled production gateway.

Only use after explicit approval of unknown cost. Five attempts total, no retries,
4096 output tokens per attempt, ten minute dispatch deadline, private local journal.
This does not change LivePolicy, start workers, or write to PostgreSQL.
"""

import argparse
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from ml.eval.impact_metrics import execution_metrics, proposal_metrics
from ml.event_impact_v1.contracts import CorpusEvent, fingerprint
from ml.event_impact_v1.discovery import discover
from ml.event_impact_v1.light.engine import request_for, validate_response
from ml.event_impact_v1.light.gateway import provider_content
from ml.event_impact_v1.light.guided import response_format
from ml.event_impact_v1.light.journal import LightBlocked
from ml.event_impact_v1.light.merge import combine

BASE = "https://alfahack-gateway26.ru/v1"


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def run(
    inputs,
    directory,
    key_file,
    authorization,
    *,
    prompt_version="event-impact-light/1",
    max_events=5,
    transport=None,
    portfolio=None,
    max_tokens=4096,
):
    if not authorization.strip():
        raise ValueError("explicit_authorization_required")
    events = [CorpusEvent.model_validate(row) for row in json.loads(inputs.read_text())]
    if not 1 <= len(events) <= min(max_events, 10) or len(
        {e.event_id for e in events}
    ) != len(events):
        raise ValueError("distinct_events_within_authorized_limit_required")
    requests = [
        request_for(
            e,
            mode="live",
            provider_id=BASE,
            max_tokens=max_tokens,
            prompt_version=prompt_version,
            portfolio=portfolio,
        )
        for e in events
    ]
    directory.mkdir(mode=0o700, exist_ok=False)
    os.chmod(directory, 0o700)
    deadline = datetime.now(UTC) + timedelta(minutes=10)
    save(
        directory / "authorization.json",
        {
            "authorization": authorization,
            "max_attempts": len(events),
            "max_tokens": max_tokens,
            "deadline": deadline.isoformat(),
            "prices": "unknown_explicitly_accepted",
            "inputs_hash": fingerprint([e.model_dump() for e in events]),
            "request_keys": [r["request_key"] for r in requests],
            "production_enabled": False,
            "prompt_version": prompt_version,
        },
    )
    key = key_file.read_text().strip()
    if not key:
        raise ValueError("empty_api_key")
    summary = []
    light_results = []
    with httpx.Client(
        follow_redirects=False, transport=transport or httpx.HTTPTransport(retries=0)
    ) as client:
        for number, (event, request) in enumerate(zip(events, requests), 1):
            remaining = (deadline - datetime.now(UTC)).total_seconds()
            if remaining < 2:
                break
            path = directory / f"attempt-{number}.json"
            # Persist an unknown-spend marker BEFORE dispatch; never auto replay.
            state = {
                "event_id": event.event_id,
                "request": request,
                "status": "dispatch_reserved_unknown_spend",
                "attempt": number,
            }
            with path.open("x") as handle:
                json.dump(state, handle, ensure_ascii=False)
            body = {
                "model": request["model"],
                **request["generation"],
                "stream": False,
                "response_format": request.get("response_format")
                or response_format(request),
                "messages": [
                    {"role": "system", "content": request["system"]},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "schema": request["response_schema"],
                                "event": request["input"],
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            }
            started = time.perf_counter()
            try:
                response = client.post(
                    BASE + "/chat/completions",
                    json=body,
                    headers={"Authorization": "Bearer " + key},
                    timeout=httpx.Timeout(min(90, remaining - 1), connect=10),
                )
                state["http_status"] = response.status_code
                if response.status_code != 200:
                    state["status"] = "http_error_unknown_spend"
                else:
                    data = response.json()
                    state.update(
                        response=data,
                        status="response_received",
                        response_hash=fingerprint(data),
                    )
                    save(path, state)
                    raw = provider_content(data)
                    rules = discover(event)
                    light = validate_response(
                        event,
                        request,
                        raw,
                        receipt_ref="live:" + request["request_key"],
                    )
                    light_results.append(light)
                    state.update(
                        rules=rules.model_dump(),
                        light=light.model_dump(),
                        combined=combine(rules, light).model_dump(),
                        status="evaluated",
                    )
            except (httpx.HTTPError, LightBlocked, ValueError, TypeError) as exc:
                # Never echo response/header/credential text; never retry.
                state["error_type"] = type(exc).__name__
            state["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            save(path, state)
            result = {
                "attempt": number,
                "event_id": event.event_id,
                "status": state["status"],
                "http_status": state.get("http_status"),
                "seconds": state["elapsed_seconds"],
                "rules_hypotheses": len(state.get("rules", {}).get("hypotheses", [])),
                "light_hypotheses": len(state.get("light", {}).get("hypotheses", [])),
                "light_status": state.get("light", {}).get("status"),
                "usage": state.get("response", {}).get("usage"),
            }
            summary.append(result)
            save(
                directory / "summary.json",
                {
                    "attempts": summary,
                    "cost_rub": None,
                    "independent_quality_review": False,
                    "execution_metrics": execution_metrics(summary),
                    "proposal_metrics": proposal_metrics(light_results),
                },
            )
            save(
                directory / "light-results.json",
                [light.model_dump() for light in light_results],
            )
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if state.get("http_status") in {400, 401, 403, 404, 422, 429}:
                break  # No repeated dispatch after auth/schema/quota failure.


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--authorization", required=True)
    parser.add_argument("--allow-unknown-price", action="store_true", required=True)
    parser.add_argument(
        "--prompt-version",
        choices=[
            "event-impact-light/1",
            "event-impact-light/2",
            "event-impact-light/3",
            "event-impact-light/4",
            "event-impact-light/5",
        ],
        default="event-impact-light/1",
    )
    args = parser.parse_args()
    run(
        args.inputs,
        args.output,
        args.key_file,
        args.authorization,
        prompt_version=args.prompt_version,
    )
