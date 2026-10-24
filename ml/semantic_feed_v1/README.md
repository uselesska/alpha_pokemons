# ML-04.3 semantic candidate recovery

Latest continuation: [ML-04.4 report](ML044_REPORT.md),
[macOS setup](MACOS.md), [validator v2](VALIDATION_V2.md),
[personalized Inspector](reports/ml044/FEED_INSPECTOR.md),
[PostgreSQL alignment](BACKEND_ALIGNMENT.md).
The original ML043 evidence and default validators below remain historical and
unchanged. ML044 overlays are explicit and experimental, not published Insights.

Experimental route over saved Events, separate from the immutable extraction corpus.
Defaults of Analyst7, Gate4, Critic7 and existing matchers are unchanged.

The user authorized a continuation with unknown pricing: explicit sequential pilot,
fresh balance >70 before dispatch and after every attempt, no automatic retries or
reset resume. New experiments omit `max_tokens` and empirically probe `low`/`high`.
See `reports/continuation/` for new evidence; the original ML043 report and previous
3000-token records remain unchanged.

From the repository root:

```powershell
& ml/.scratch/venv/Scripts/python.exe -m ml.semantic_feed_v1 --company U_27148
& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1 --port 8873
```

Open http://127.0.0.1:8873, choose `snapshot-glm` and a company, then
**Semantic/1 · Discovery из корпуса**. Check up to 30 explicit pairs and use
**Replay выбранных пар**. Exact cache misses become `verification_unavailable`;
offline mode never falls back to paid inference. Select the existing Live mode
and consent checkbox for an explicit paid action. Continuation uses the explicitly
authorized unknown-price sequential policy and only observed reasoning modes.
One request can cross the 70-unit floor; admission checks cannot guarantee its
post-request balance when the price is unknown.

The panel shows baseline/economic/semantic counts, separate proposed supported
cards and research/rejected pairs, decision filters, run progress, cache hits,
settings, errors, history and JSON export. A pair opens News → Event → Discovery
→ Semantic Decision → proposed Feed Card in the existing inspector. The original
roadmap remains below. Every semantic conclusion is AI-assisted pending review;
valid evidence IDs establish provenance, not economic truth. No semantic result
is promoted to a production confirmed feed.

`discovery/1` returns all qualifying lexical/rule research pairs; no hidden top-K.
Priority orders inspection, not impact or probability. The 30-pair action limit
limits a pilot, not the local candidate pool. `semantic/1` sends only a single
publication and relevant profile fields, with provenance and missing conditions.
Snapshots: `semantic-prompt-v1.txt` and `semantic-decision-v1.schema.json`.

Semantic cache and run histories live in ignored `ml/.scratch/semantic-feed/`.
The request identity includes original Event/Profile fingerprints, source excerpts,
discovery output, full prompt/schema, model, reasoning and generation settings.
Immutable successful or invalid model responses replay without a new request.
Failed physical requests remain in the shared durable ledger and raw attempts;
there are no hidden retries. Scheduler dispatch uses the existing cross-process
`visual-pipeline.guard`, serial execution, fresh balance checks, reset detection,
durable spent-attempt records. Strict mode additionally requires verified price
bounds and monetary reservations; the authorized sequential pilot records unknown
costs and does not require unavailable bounds. Prior physical attempts for the
same run/pair cannot be silently redispatched.

Strict-mode limit: reservations conservatively retain even successful upper bounds
through the budget epoch; this can stop earlier than actual balance would require.
No inferred reconciliation releases another process's or an uncertain expense.

Verification:

```powershell
& ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/semantic_feed_v1 -q
& ml/.scratch/venv/Scripts/ruff.exe check ml/semantic_feed_v1 ml/workflow_inspector_v1
node --check ml/workflow_inspector_v1/semantic.js
```

See [ML043_REPORT.md](ML043_REPORT.md), [review results](REVIEW.md), and
[AI-assisted diagnostics](reports/review-diagnostics.md).
