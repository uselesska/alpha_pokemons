"""Loopback inspector. Explicit actions only; no LLM calls on page load."""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .inspector import clean
from .pipeline import Pipeline


def make_handler(pipeline):
    from ml.semantic_feed_v1.service import SemanticService

    semantic = SemanticService(pipeline)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data, content_type="application/json; charset=utf-8"):
            body = (
                data
                if isinstance(data, bytes)
                else json.dumps(clean(data), ensure_ascii=False).encode()
            )
            self.send_response(status)
            for key, value in {
                "Content-Type": content_type,
                "Content-Length": str(len(body)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, post=False):
            host = f"127.0.0.1:{self.server.server_port}"
            origin = self.headers.get("Origin")
            return self.headers.get("Host") == host and (
                origin == f"http://{host}"
                if post
                else origin in (None, f"http://{host}")
            )

        def do_GET(self):
            if not self.allowed():
                return self.reply(403, {"error": "loopback origin required"})
            path = urlsplit(self.path).path
            files = {
                "/": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
                "/semantic.js": ("semantic.js", "text/javascript"),
            }
            try:
                if path in files:
                    name, mime = files[path]
                    return self.reply(
                        200,
                        Path(__file__).with_name(name).read_bytes(),
                        mime + "; charset=utf-8",
                    )
                if path == "/api/catalog":
                    return self.reply(200, pipeline.catalog())
                if path == "/api/corpora":
                    return self.reply(200, pipeline.corpora())
                if path == "/api/semantic/history":
                    return self.reply(200, semantic.history())
                if path == "/api/semantic/feed":
                    from ml.semantic_feed_v1.personalized import compose_feed

                    query = parse_qs(urlsplit(self.path).query)
                    return self.reply(
                        200,
                        compose_feed(
                            semantic.load(query["run_id"][0]),
                            role=query.get("role", ["cfo"])[0],
                            version=query.get("version", ["validated-v2"])[0],
                        ),
                    )
                if path.startswith("/api/semantic/run/"):
                    return self.reply(
                        200, semantic.load(path.removeprefix("/api/semantic/run/"))
                    )
                if path == "/api/comparison":
                    from ml.event_corpus_v1.report import open_corpus

                    results = []
                    paired = parse_qs(urlsplit(self.path).query).get("set") == [
                        "paired150"
                    ]
                    names = (
                        {
                            "benchmark-paired150-gemma",
                            "benchmark-paired150-glm-portable",
                        }
                        if paired
                        else {"benchmark-gemma", "benchmark-glm", "benchmark-qwen"}
                    )
                    for item in pipeline.corpora():
                        if item["name"] not in names:
                            continue
                        corpus = open_corpus(item["name"])
                        records = [
                            json.loads(line)
                            for line in (corpus.path / "records.jsonl")
                            .read_text(encoding="utf-8")
                            .splitlines()
                        ]
                        results.append(
                            {
                                "name": item["name"],
                                "config": item["config"],
                                "rows": [
                                    {
                                        "news_id": r["news_id"],
                                        "status": r["status"],
                                        "event_type": (
                                            r["events"] or [r.get("abstention") or {}]
                                        )[0].get("event_type"),
                                        "assertion_status": (
                                            r["events"] or [r.get("abstention") or {}]
                                        )[0].get("assertion_status"),
                                        "source": r["source"],
                                        "events": r["events"],
                                        "error": r.get("error"),
                                    }
                                    for r in records
                                ],
                            }
                        )
                    return self.reply(200, results)
                if path.startswith("/api/run/"):
                    return self.reply(
                        200, pipeline.load(path.removeprefix("/api/run/"))
                    )
                if path.startswith("/api/company/"):
                    return self.reply(
                        200,
                        pipeline.profiles[unquote(path.removeprefix("/api/company/"))],
                    )
            except (ValueError, KeyError, OSError):
                return self.reply(404, {"error": "not found"})
            return self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.allowed(post=True):
                return self.reply(403, {"error": "loopback origin required"})
            acquired = False
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if (
                    not 0 < length <= 131072
                    or self.headers.get("Content-Type") != "application/json"
                ):
                    raise ValueError("JSON body <=131072 bytes required")
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise TypeError("object required")
                if data.get("mode") == "live" and data.get("confirm_live") is not True:
                    raise ValueError("explicit Live consent required")
                if self.path not in (
                    "/api/run",
                    "/api/analyze",
                    "/api/compose",
                    "/api/corpus",
                    "/api/semantic/discover",
                    "/api/semantic/review",
                ):
                    return self.reply(404, {"error": "not found"})
                if not pipeline.run_lock.acquire(blocking=False):
                    return self.reply(
                        409,
                        {
                            "error": "Another pipeline action is running; no inference dispatched"
                        },
                    )
                acquired = True
                if self.path == "/api/semantic/discover":
                    return self.reply(
                        200, semantic.discovery(data["name"], data["company_id"])
                    )
                if self.path == "/api/semantic/review":
                    run = semantic.prepare(data["run_id"], data["pair_ids"])

                    def semantic_work():
                        try:
                            if data.get("mode") == "live":
                                import os

                                import httpx

                                from ml.semantic_feed_v1.runner import ControlledRunner
                                from ml.semantic_feed_v1.service import STORAGE

                                with httpx.Client(
                                    timeout=httpx.Timeout(600, connect=30),
                                    follow_redirects=False,
                                ) as client:
                                    runner = ControlledRunner(
                                        client=client,
                                        key=os.environ.get("NEWS_EVENTS_API_KEY", ""),
                                        ledger=Path(
                                            "ml/.scratch/ml-quality-research/ledger.sqlite3"
                                        ),
                                        output=STORAGE / "attempts" / run["run_id"],
                                        live=True,
                                        sequential_pilot=True,
                                        max_attempts=len(data["pair_ids"]),
                                    )

                                    def complete(body, pair_id):
                                        observations = json.loads(
                                            (
                                                STORAGE
                                                / "continuation-20261024/contract-observations.json"
                                            ).read_text(encoding="utf-8")
                                        )
                                        runner.preflight(max_tokens=None)
                                        runner.supported_reasoning = tuple(observations)
                                        return runner.complete(body, pair_id)

                                    semantic.process(
                                        run,
                                        data["pair_ids"],
                                        live=True,
                                        complete=complete,
                                    )
                                    run["usage"] = runner.telemetry()
                                    semantic.save(run)
                            else:
                                semantic.process(run, data["pair_ids"])
                        except Exception:  # noqa: BLE001 -- Persist safe background status.
                            run["state"] = "error"
                            run["errors"].append(
                                "verification_unavailable; Gateway pricing/capability preflight required"
                            )
                            semantic.save(run)
                        finally:
                            pipeline.run_lock.release()

                    threading.Thread(target=semantic_work, daemon=True).start()
                    acquired = False
                    return self.reply(202, {"run_id": run["run_id"]})
                if self.path == "/api/corpus":
                    return self.reply(
                        200,
                        pipeline.corpus_trace(
                            data["name"],
                            data["company_id"],
                            data["role"],
                            data.get("matcher_version", "economic/2"),
                        ),
                    )
                if self.path == "/api/compose":
                    return self.reply(
                        200,
                        pipeline.recompose(
                            data["run_id"], data["company_id"], data["role"]
                        ),
                    )
                if self.path == "/api/run":
                    trace = pipeline.new(
                        pipeline.select(data),
                        data["company_id"],
                        data["role"],
                        data["mode"],
                        data.get("selection", "manual"),
                        data.get("matcher_version", "baseline"),
                    )

                    def task():
                        pipeline.execute(trace)
                else:
                    trace = pipeline.load(data["run_id"])
                    if trace["state"] != "complete" or not any(
                        p["id"] == data["pair_id"] and p["accepted"]
                        for p in trace["pairs"]
                    ):
                        raise ValueError("completed run and accepted pair required")
                    trace["state"] = "analyzing"
                    pipeline.save(trace)

                    def task():
                        pipeline.analyze(
                            trace, data["pair_id"], live=data.get("mode") == "live"
                        )
                        trace["state"] = "complete"
                        pipeline.save(trace)

                def work():
                    try:
                        task()
                    except Exception as exc:  # noqa: BLE001 -- Persist background failure without exposing provider text.
                        trace["state"] = "error"
                        trace["errors"].append(
                            {"code": type(exc).__name__, "stage": "orchestration"}
                        )
                        pipeline.save(trace)
                    finally:
                        pipeline.run_lock.release()

                threading.Thread(target=work, daemon=True).start()
                acquired = False
                return self.reply(202, {"run_id": trace["run_id"]})
            except (ValueError, KeyError, TypeError, OSError):
                return self.reply(
                    400,
                    {
                        "error": "Invalid request or unavailable local data; no secret/provider exception text exposed"
                    },
                )
            finally:
                if acquired:
                    pipeline.run_lock.release()

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(
        ("127.0.0.1", args.port), make_handler(Pipeline())
    ) as server:
        print(f"ML Pipeline Inspector: http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
