"""Explicit two-call exception granted by user; no retries or bulk live mode."""

import json
import os
import subprocess
from pathlib import Path

import httpx
from pydantic import ValidationError

from ml.news_events_v1.pipeline import write_json

from .contracts import Context, Draft, SemanticReview
from .engine import MODEL, PROMPT_VERSION, request, verify
from .research_ledger import Ledger


def main():
    common = Path(
        subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True,
        ).strip()
    )
    storage = common.parent / "ml/.scratch/ml-quality-research"
    key = os.environ.get("NEWS_EVENTS_API_KEY")
    if not key:
        for line in (
            (common.parent / ".env").read_text(encoding="utf-8-sig").splitlines()
        ):
            name, sep, value = line.partition("=")
            if sep and name.strip() == "NEWS_EVENTS_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise SystemExit("missing_api_key; no dispatch")
    ledger = Ledger(storage / "ledger.sqlite3")
    ledger.authorize_two_unknown_cost_attempts()
    frozen = json.loads((storage / "frozen-cases-v1.json").read_text(encoding="utf-8"))
    case = next(c for c in frozen["cases"] if c["case_id"] == "quality-03")
    context = Context.model_validate(case["context"])
    results = []
    draft = None
    with httpx.Client(
        timeout=90, follow_redirects=False, transport=httpx.HTTPTransport(retries=0)
    ) as client:
        for stage in ("Analyst", "Critic"):
            body = request(
                "analysis" if stage == "Analyst" else "critic", context, draft
            )
            attempt = ledger.reserve(
                run_id="ml032-smoke-20261023",
                bucket="smoke",
                model=MODEL,
                prompt_version=PROMPT_VERSION,
                case_id=case["case_id"],
                stage=stage,
            )
            trace_path = storage / f"attempt-{attempt:03}.json"
            trace = {
                "attempt": attempt,
                "stage": stage,
                "case_id": case["case_id"],
                "request": body,
                "monetary_control": "unknown_cost_user_exception",
                "cost_rub": None,
            }
            status, reason, usage = "unknown_spent", None, None
            try:
                response = client.post(
                    "https://changellenge.up.railway.app/v1/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {key}"},
                )
                trace["http_status"] = response.status_code
                if response.status_code != 200:
                    status, reason = "http_error", f"http_{response.status_code}"
                else:
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    trace["response"] = content.replace(key, "[REDACTED]")
                    raw_usage = data.get("usage") or {}
                    usage = {
                        k: raw_usage[k]
                        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if type(raw_usage.get(k)) is int and raw_usage[k] >= 0
                    }
                    trace["usage"] = usage
                    if stage == "Analyst":
                        draft = Draft.model_validate_json(content)
                        trace["deterministic_findings"] = [
                            f.model_dump() for f in verify(context, draft)
                        ]
                    else:
                        trace["semantic_review"] = SemanticReview.model_validate_json(
                            content
                        ).model_dump()
                    status = "ok"
            except httpx.TimeoutException:
                status, reason = "timeout", "timeout"
            except httpx.HTTPError:
                status, reason = "http_error", "transport_error"
            except (ValueError, KeyError, TypeError, IndexError, ValidationError):
                status, reason = "invalid_response", "schema_or_envelope"
            trace.update(status=status, reason=reason)
            write_json(trace_path, trace)
            ledger.finish(
                attempt,
                status=status,
                usage=usage,
                reason=reason,
                trace=str(trace_path.relative_to(common.parent)),
            )
            results.append(
                {
                    "attempt": attempt,
                    "stage": stage,
                    "status": status,
                    "reason": reason,
                    "usage": usage,
                    "trace": str(trace_path.relative_to(common.parent)),
                }
            )
            if status != "ok":
                break
    summary = {
        "results": results,
        "budget": ledger.balance(),
        "cost_rub": None,
        "case_id": case["case_id"],
        "monetary_control": "unknown_cost_user_exception",
    }
    write_json(storage / "smoke-summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
