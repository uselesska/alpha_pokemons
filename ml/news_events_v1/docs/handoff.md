# Resume

Latest NE-04 continuation: completed 5/5 physical attempts using user-supplied .env token. Gateway/schema request accepted; three responses validated, two rejected correctly. extract/2 deployed locally; 39 tests pass. Read ne04-live-results.md. Do not send a sixth request or reset run ID. Recommended NE-05 addresses output reliability; further paid calls need a separate authorized experiment budget. No push authorization.

NE-04 latest: preflight PASS (37 tests and Ruff), live NOT_RUN because no NEWS_EVENTS_API_KEY is available. Resume NE-04 after secure environment provisioning; 0/5 physical attempts consumed. Read ne04-live-smoke.md before any request. No new push authorization.

Current state: user approved spec; standalone implementation and offline verification completed. Read verification.md, backend-handoff.md and review-ledger.md. See README.md for commands.

Accepted and implemented: annotation-only first slice, existing Go clusters, author-labeled/self-reviewed reference evaluation, nullable severity, extractive evidence, no embeddings, offline evaluation first, live separately enabled with <=5 requests total; thresholds in spec.md. Model-quality thresholds remain UNVERIFIED, not passed.

Next: optionally enable a bounded live capability smoke test with environment credentials and shared-team budget coordination; then separately authorize larger control evaluation if needed. Backend adopts the local schema and integrates queue/persistence. Do not call five live examples a completed model-quality evaluation. No push/PR/merge without explicit authorization.

Proposed package structure: contracts.py, reader.py, baseline.py, extractor.py, integration.py, prompts/, tests/, eval/, docs/. Collapse modules if the first slice needs fewer. Temporary data must be locally ignored inside ml/.

Backend owns queue claiming/retries, persistence and service deployment. ML owns validation, extraction, evidence checks and payload adapter. No real integration can be claimed before backend wiring and checks.
