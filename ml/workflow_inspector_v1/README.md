# ML-04 - Visual Pipeline Inspector

ML-04.2: [economic matching report](../company_event_matching_v1/ML042_REPORT.md). Choose `snapshot-glm` → Matcher `Economic v2` or `Baseline v1` → **Matching из корпуса** for all 727 saved records, 424 Events and 48,760 pairs without extraction. `Пары компании` exposes all Events for one company; `Маршрут одной новости` exposes all 115 company decisions. Pagination is 150 rows. Four applicability levels, reasons, economic bridge, missing conditions, CSV provenance and selected-company baseline/new card counts are shown. Matcher selection applies to the next run/corpus load; the loaded version is shown separately. Baseline is comparison only; weak pairs are blocked before paid analysis. Historical recordings remain viewable.

For a separate instance use `& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1 --port 8872` and open http://127.0.0.1:8872. Paid corpus/raw files and backup remain local under ignored `ml/.scratch/`; portable unit fixtures are tracked. See the report for backup verification/restore instructions and exact evaluation commands.

Local website: http://127.0.0.1:8765. No team Backend, frontend build or new dependency.

## Windows / PowerShell

Existing environment, from repository root:

```powershell
Set-Location C:\folder\Python\alpha_pokemons
& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1
```

Fresh setup (Python 3.11+):

```powershell
py -m venv ml/.scratch/venv
& ml/.scratch/venv/Scripts/python.exe -m pip install -r ml/news_events_v1/requirements.txt
& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1
```

Open: `Start-Process http://127.0.0.1:8765`. Stop: Ctrl+C in the server terminal.

## Inspect actual Live results

1. Open recording `35a69f9396c6459cb1a9e7538c52cdbe`: ten real Gemma extraction calls, five events and five extraction failures. U_1595 Analyst was blocked by Gate4.
2. Open `2fe81ae577df42d9b76f182180a5fca0`: the same real Live events recomposed for U_10529. Its key-rate card has a new real Analyst7 / Gate4 / Critic7 result: accept_for_review.
3. Click a card lineage button. Inspector tabs expose Context, Draft, Gate, Critic and raw. News, Events, Pairs and Ranking navigation expose intermediate objects. Decision filter exposes rejected pairs and failures.
4. To make NEW calls choose Live, check consent and run. Analyst is a separate explicit action on a selected pair. Set NEWS_EVENTS_API_KEY in environment or local .env. Key never reaches browser/trace.

Default Local uses the existing keyword baseline without inference. Replay requires exact input, dataset fingerprint and version matches. Portable real recordings in fixtures/demo-recordings.json.gz work without prior ignored .scratch. Loading a recording makes no inference. Company/role recomposition reuses events and marks inherited stages as replayed. Role changes Analyst context; separate role feed ranking is unavailable.

Choose the news count from 1 to the snapshot size (currently 727). The demo selection takes its original ten first, then remaining snapshot IDs in sorted order. Seed selection samples the requested count reproducibly. Manual selection processes all checked news; the old ten-item cap is removed. Default remains ten.

Live runs sequentially, without retry/fallback. Request-count limit removed per user instruction; shared ledger still reserves before dispatch. Gateway remaining balance >70 and monetary-control availability checks remain.

Traces: ml/.scratch/visual-pipeline/<run_id>.json. Raw Gateway requests/responses: ml/.scratch/ml-quality-research/ml04-*/attempt-*.json. Header export downloads the full trace. These are local research artifacts containing source data and requests.

```powershell
& ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/workflow_inspector_v1 -q
& ml/.scratch/venv/Scripts/ruff.exe check ml/workflow_inspector_v1
node --check ml/workflow_inspector_v1/app.js
```

Results: [REPORT.md](REPORT.md). Pre-implementation audit: [AUDIT.md](AUDIT.md).
