"""Sequential, opt-in live adapter for the existing analysis engine."""

import argparse
import json
import math
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from .contracts import parse_context
from .engine import MODEL, PROMPT_VERSION, PROMPT_VERSION_V2, input_fingerprint, run
from .research_ledger import Ledger

ROOT = Path("ml/.scratch/ml-quality-research")
BASE = "https://changellenge.up.railway.app"


def smoke_client(*, transport=None):
    return httpx.Client(timeout=90, follow_redirects=False, transport=transport)


def api_key():
    key = os.environ.get("NEWS_EVENTS_API_KEY")
    if not key and Path(".env").exists():
        for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "NEWS_EVENTS_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise ValueError("missing API key")
    return key


class Live:
    def __init__(self, client, key, ledger, output):
        self.client, self.ledger, self.output = client, ledger, output
        self.headers = {"Authorization": "Bearer " + key}
        self.budgets = []
        self.stopped = False
        self.reset_at = None

    def balance(self):
        try:
            response = self.client.get(BASE + "/key/info", headers=self.headers)
            response.raise_for_status()
            info = response.json()["info"]
            self.allowed_models = info.get("models")
            reset = info.get("budget_reset_at")
            if self.reset_at is not None and reset != self.reset_at:
                self.stopped = True
                raise ValueError("budget reset; explicit new run required")
            self.reset_at = reset
            spend, cap = info["spend"], info["max_budget"]
            # Gateway floating-point cancellation can report a tiny negative zero.
            if type(spend) in (int, float) and -1e-10 < spend < 0:
                spend = 0.0
            if any(
                type(v) not in (int, float) or not math.isfinite(v) or v < 0
                for v in (spend, cap)
            ):
                raise ValueError("invalid budget")
            entry = {
                k: info.get(k)
                for k in ("spend", "max_budget", "budget_reset_at", "budget_duration")
            }
            entry.update(remaining=cap - spend, timestamp=datetime.now(UTC).isoformat())
            self.budgets.append(entry)
            self.save_budgets()
            return cap - spend
        except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
            self.stopped = True
            raise ValueError("gateway_balance_unavailable") from None

    def save_budgets(self):
        (self.output / "budgets.json").write_text(
            json.dumps(self.budgets, indent=2), encoding="utf-8"
        )

    def complete(self, body, case_id, *, prompt_version=None):
        if self.stopped:
            raise ValueError("research_stopped")
        remaining = self.balance()
        if remaining <= 70:
            self.stopped = True
            raise ValueError("gateway_balance_exhausted")
        stage = (
            "Analyst"
            if body["response_format"]["json_schema"]["name"] == "analysis"
            else "Critic"
        )
        attempt = self.ledger.reserve(
            run_id=self.output.name,
            bucket=stage.lower(),
            model=body["model"],
            prompt_version=prompt_version
            or (
                PROMPT_VERSION_V2
                if json.loads(body["messages"][1]["content"])["context"][
                    "schema_version"
                ]
                == "evidence-context/2"
                else PROMPT_VERSION
            ),
            case_id=case_id,
            stage=stage,
            gateway_remaining=remaining,
        )
        path = self.output / f"attempt-{attempt:04}.json"
        record = {
            "attempt_id": attempt,
            "case_id": case_id,
            "stage": stage,
            "origin": "live_llm",
            "request": body,
            "status": "unknown_spent",
        }
        path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        status, usage, result = "unknown_spent", None, None
        started = time.perf_counter()
        try:
            response = self.client.post(
                BASE + "/v1/chat/completions", headers=self.headers, json=body
            )
            record["http_status"] = response.status_code
            response.raise_for_status()
            payload = response.json()
            record["raw_api_response"] = payload
            usage = payload.get("usage")
            result = payload["choices"][0]["message"]["content"]
            record.update(
                response=result,
                finish_reason=payload["choices"][0].get("finish_reason"),
                usage=usage,
                returned_model=payload.get("model"),
                system_fingerprint=payload.get("system_fingerprint"),
            )
            status = "ok" if isinstance(result, str) else "invalid_response"
        except httpx.TimeoutException:
            status = "timeout"
        except httpx.HTTPError:
            status = "http_error"
        except (ValueError, KeyError, IndexError, TypeError):
            status = "invalid_response"
        finally:
            record["status"] = status
            record["latency_seconds"] = time.perf_counter() - started
            path.write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            self.ledger.finish(attempt, status=status, usage=usage, trace=str(path))
            if self.balance() <= 70:
                self.stopped = True
        if status != "ok":
            raise ValueError(status)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--model",
        choices=(MODEL, "z-ai/glm-5.3-flash", "qwen/qwen3.6-35b-a3b"),
        default=MODEL,
    )
    parser.add_argument("--cases", type=Path, default=ROOT / "frozen-cases-v1.json")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--ids", nargs="+", required=True)
    parser.add_argument("--analyst-recordings", type=Path, nargs="+")
    args = parser.parse_args()
    if not args.live:
        parser.error("live dispatch requires --live")
    if Path(args.run_id).name != args.run_id or args.run_id in (".", ".."):
        parser.error("run-id must be a directory name")
    output = ROOT / args.run_id
    output.mkdir(exist_ok=False)
    bundle = json.loads(args.cases.read_text(encoding="utf-8"))
    selected = {c["case_id"]: c for c in bundle["cases"]}
    contexts = [(cid, parse_context(selected[cid]["context"])) for cid in args.ids]
    with smoke_client() as client:
        live = Live(client, api_key(), Ledger(ROOT / "ledger.sqlite3"), output)
        live.balance()
        for cid, context in contexts:
            try:
                recording = None
                if args.analyst_recordings:
                    candidates = [
                        d / f"{cid}.json"
                        for d in args.analyst_recordings
                        if (d / f"{cid}.json").exists()
                    ]
                    planned = selected[cid].get("recording")
                    if planned:
                        candidates = [
                            p
                            for p in candidates
                            if p.resolve() == Path(planned).resolve()
                        ]
                    if len(candidates) != 1:
                        raise ValueError(
                            "missing or ambiguous Analyst recording; specify exact recording in case plan"
                        )
                    source = candidates[0]
                    recording = json.loads(source.read_text(encoding="utf-8"))
                    if recording["context"] != context.model_dump():
                        raise ValueError("recorded context mismatch")

                def complete(body, cid=cid, recording=recording):
                    if (
                        recording
                        and body["response_format"]["json_schema"]["name"] == "analysis"
                    ):
                        return recording["analysis"]["response"]
                    return live.complete(body, cid)

                trace = run(
                    context,
                    complete,
                    model=recording["model"] if recording else args.model,
                    critic_model=args.model,
                )
                trace["response_origin"] = (
                    "live_critic_recorded_analyst" if recording else "live_llm"
                )
                if recording:
                    trace["analysis"] = recording["analysis"]
                    trace["recorded_analyst"] = recording["analysis"]
                    trace["recorded_analyst_model"] = recording["model"]
                    analyst_version = recording.get(
                        "analyst_prompt_version",
                        recording.get(
                            "recorded_analyst_prompt_version",
                            recording["prompt_version"],
                        ),
                    )
                    trace["analyst_prompt_version"] = analyst_version
                    trace["critic_prompt_version"] = (
                        PROMPT_VERSION_V2
                        if context.schema_version == "evidence-context/2"
                        else PROMPT_VERSION
                    )
                    trace["recorded_analyst_prompt_version"] = analyst_version
            except ValueError as exc:
                trace = {
                    "response_origin": "live_llm",
                    "error_type": type(exc).__name__,
                    "model": args.model,
                    "prompt_version": PROMPT_VERSION_V2
                    if context.schema_version == "evidence-context/2"
                    else PROMPT_VERSION,
                    "input_fingerprint": input_fingerprint(context),
                    "context": context.model_dump(),
                }
            (output / f"{cid}.json").write_text(
                json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(cid, trace.get("verification_status", "error"), flush=True)
            if live.stopped:
                break


if __name__ == "__main__":
    main()
