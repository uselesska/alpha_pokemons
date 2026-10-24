# ML-04.1 — persistent NewsEvent corpus

Local files only. No Backend, team Frontend, database or new dependency. Live calls are opt-in. The current extractor returns **0..1 Event per publication**; records use an `events` array to allow a future contract migration.

## Commands (PowerShell, repository root)

```powershell
Set-Location C:\folder\Python\alpha_pokemons
# Current user scope: fill577 news that have no GLM answer; preserve previous150.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1 --name snapshot-glm-4k --model z-ai/glm-5.3-flash --reasoning-effort low --portable-numbers --max-tokens 4000 --ids ml/event_corpus_v1/glm-remaining577.json --import-saved --dry-run
# Explicit resume; completed successes, abstentions and failures are cached.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1 --name snapshot-glm-4k --model z-ai/glm-5.3-flash --reasoning-effort low --portable-numbers --max-tokens 4000 --ids ml/event_corpus_v1/glm-remaining577.json --import-saved --live
# Refresh combined727-source GLM view, offline. Settings remain attached to each record.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1.collection --name snapshot-glm --members benchmark-paired150-glm-portable snapshot-glm-4k
# Full GLM quality/inventory and Matching for115 companies, offline.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1.report --names snapshot-glm --matching --output ml/event_corpus_v1/results-glm.json
# Reproduce historical benchmark/partial Gemma reports and unchanged Matching, offline.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1.report --names benchmark-gemma benchmark-glm benchmark-qwen original-gemma-extract2 snapshot-gemma-v3 --matching
# Separate paired150 results; semantics scored only on36 existing labels.
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1.report --names benchmark-paired150-gemma benchmark-paired150-glm-portable benchmark-paired150-deepseek-8k --labels ml/event_corpus_v1/paired150.json --output ml/event_corpus_v1/results-paired150.json --matching
# Existing Inspector. Corpus replay does not use the Live mode control.
& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1 --port 8765
```

Open `http://127.0.0.1:8765` (our verification instance uses8871). Select an **Event Corpus**, company and role, then **Matching из корпуса**. This recomputes Matching for all115 profiles and composes the selected company's feed. Choose the original36 Gemma/GLM/Qwen or paired150 Gemma/GLM comparison. Configuration is available in each comparison row's details. Corpus progress refreshes every ten seconds without inference. Event filters distinguish errors and `insufficient_data`. The ordinary Local Run still uses the existing keyword baseline; ordinary Live Run still uses extract/2. Neither is the persistent corpus runner.

Latest user scope: cancel DeepSeek and fill the remaining snapshot with GLM at a4000-token upper output limit. The existing150 GLM2000 records are retained, and only577 new sources use GLM4000, low reasoning and portable schema. The read-only `snapshot-glm` collection combines those disjoint cohorts; per-record settings/raw/provenance remain intact. It cannot dispatch inference. Refresh the collection after a batch/resume to update its manifest; the running member corpus shows current progress.

Earlier Gemma stopped at354 completed plus one uncertain attempt. DeepSeek8000 stopped at15 completed plus one uncertain attempt; its three earlier2000-token diagnostics are separate. Do not resume either paid experiment without new user instruction. Paired150 reuses150 paid Gemma responses; only36 sources have AI-assisted semantic labels,114 remain unlabeled. These historical comparisons measure operational configurations with different output/reasoning/schema settings, not pure model ability under identical settings.

Do not start another Live process during an active batch. The corpus runner and Inspector share an OS process lock. A second writer fails before inference; the OS releases the lock on abrupt process exit. Persistent `.guard` files are **not** evidence that a writer is still active; do not delete them while a process is running.

## Storage and reuse

`ml/.scratch/event-corpus/<name>/` contains immutable `config.json`, immutable `records/<cache-key>.json`, pre-dispatch `reservations/`, an atomically replaced `records.jsonl` and `manifest.json`. These are local ignored artifacts. Keep this directory and the referenced raw API records when moving/backing up the corpus. A Git checkout alone does not contain paid responses.

The cache key includes the entire source, exact request (model, prompt text, generation settings and schema), prompt/model/validator versions and explicit revision. Input/model/prompt/schema/validator changes invalidate reuse. The separate gazetteer version regenerates quote-backed features from retained facts without paid extraction. Statuses: `extracted`, `insufficient_data`, `extraction_failed`, `needs_reprocessing` (no completed record for the current configuration).

Failed records are cached too. A normal resume never retries them. If interrupted after reservation, the record remains `unknown_spent` and cannot trigger another paid request. Original raw API envelopes and actual token/cost/latency telemetry are in `ml/.scratch/ml-quality-research/ml041-*/attempt-*.json`; the shared SQLite ledger reserves attempts before dispatch. Missing cost remains unknown. Provider-reported cost currency is not assumed to be RUB.

Explicitly recover an interrupted save from an **exact** saved response, offline:

```powershell
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1 --name snapshot-gemma-v3 --import-saved --recover-saved --reprocess-reason 'recover saved response after interruption'
```

For a deliberate new extraction, create a JSON file inside `ml/` containing `{"news_ids":["actual_snapshot_id"]}`. Use a new corpus name/revision and a reason; previous records remain intact:

```powershell
& ml/.scratch/venv/Scripts/python.exe -m ml.event_corpus_v1 --name reviewed-reprocess-v2 --model z-ai/glm-5.3-flash --reasoning-effort low --portable-numbers --max-tokens 4000 --revision 2 --reprocess-reason 'reviewed extraction defect' --ids ml/.scratch/reprocess-ids.json --dry-run
# Add --live only with authorization for those new attempts.
```

The runner does not change extraction settings on failures, retry, switch providers/models, or automatically continue after a budget reset. `/key/info` is checked before and after every physical attempt. Balance must be strictly greater than 70; unavailable statistics stop the run. On startup, Gateway also checks current model discovery and key permissions. A stopped process is resumed only by another explicit invocation.

## Verification

```powershell
& ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/event_corpus_v1 ml/workflow_inspector_v1 ml/news_events_v1 ml/company_event_matching_v1 ml/business_analysis_v1 -q
& ml/.scratch/venv/Scripts/python.exe -m ruff check ml/event_corpus_v1 ml/workflow_inspector_v1 ml/news_events_v1 ml/business_analysis_v1/live_smoke.py
& ml/.scratch/venv/Scripts/python.exe -m ruff format --check ml/event_corpus_v1 ml/workflow_inspector_v1 ml/news_events_v1/contracts.py ml/business_analysis_v1/live_smoke.py
node --check ml/workflow_inspector_v1/app.js
git diff --check
```

See [REPORT.md](REPORT.md), [audit.json](audit.json), frozen [benchmark.json](benchmark.json) and measured [results.json](results.json). Benchmark labels are AI-assisted development labels, with three user-confirmed examples; they are not an independent human gold set.
