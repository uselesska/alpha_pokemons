# News → Events v1

NE-06 update: full offline audit is in docs/ne06-results.md. Acceptance on saved outputs stays 17/30; no new Gemma-quality PASS. ProcessingError.reason adds safe diagnostic detail while str(error) retains its code. Numeric schema now declares the existing digit-only rule. CLI and experiment logs expose reasons; no quote repair, prompt promotion or extra live allowance.

NE-05 update: prompts/extract-v3.txt is a development candidate, not the production default. See docs/ne05-results.md for the fixed 30-attempt comparison and frozen control results. Production remains extract/2; output reliability is not ready for autonomous enrichment. Do not rerun the paid evaluation runner with reset storage: NE-05's allowance is exhausted.

Standalone annotation of one publication. No database connection, queue worker or company-profile loading. All source data remain unchanged. Python 3.13; Pydantic/httpx are the same dependencies used by the team Python backend.

From checkout root, using the local environment created during implementation:

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest ml/news_events_v1/tests -q
ml/.scratch/venv/Scripts/ruff.exe check ml/news_events_v1
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 inspect data/news-snapshot/news.jsonl
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 run data/news-snapshot/news.jsonl ml/.scratch/baseline.jsonl --limit 5
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 evaluate ml/.scratch/evaluation.json
```

Outputs must be new paths; rerunning a command does not overwrite prior output. `run` uses the keyword baseline unless `--live` is explicitly set. A fresh checkout needs Python 3.13 and a local virtualenv; install `requirements.txt`. Tested dependency versions are in `requirements-tested.txt`. No credentials are needed for offline commands.

Public Python interface:

```python
from pathlib import Path
from ml.news_events_v1.pipeline import read_snapshot, baseline, to_annotation

news, duplicates = read_snapshot(Path("data/news-snapshot/news.jsonl"))
event = baseline(news[0])  # deterministic comparison only
row = to_annotation(event)  # plain dictionary matching SQL columns
```

For the validated model path use `Extractor(storage, run_id=..., http=fake_http)` offline, or `live=True` with `NEWS_EVENTS_API_KEY` set securely in the environment. Always close a live extractor in `finally`. Live CLI example, **not executed as part of this delivery**:

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 run data/news-snapshot/news.jsonl ml/.scratch/live.jsonl --live --run-id smoke-01 --limit 5
```

The run ledger counts at most five physical attempts, including retries and fallback. Reuse the same run ID after restart. Do not create another run ID to bypass a consumed budget. Request counts do not establish RUB costs or coordinate team spending. Put an empty `STOP` file in storage (`ml/.scratch/news-events` by default) to prevent the next request; it cannot recall a request already in flight. Cache reads remain available. A crashed reservation may leave a `.lock`; inspect the run state and verify no process is active before removing that task-owned lock. Run sequentially; this is not a concurrent worker.

Success telemetry contains model/gateway, tokens when supplied, attempts, latency and unknown cost. Failed attempts are counted in the ledger; their token usage is unknown and absent from success telemetry, not zero. No raw provider errors or authorization headers are logged. News text and results in the local cache are not secrets storage; do not put credentials in news inputs.

Validated output is extractive. Category and modality are still model judgments: matching a quote does not independently prove either judgment or the publisher's truth. Tags use a deliberately small explicit dictionary with evidence; unsupported locations/industries remain unindexed. The JSON Schema is generated from Extraction; changing it changes the cache key. Gateway structured-output compatibility remains UNVERIFIED until a live smoke test.

See [spec](docs/spec.md), [backend handoff](docs/backend-handoff.md), [evaluation](eval/README.md) and [verification](docs/verification.md).
