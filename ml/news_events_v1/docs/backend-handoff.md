# Back-2 integration handoff

NE-06 update: payload shape/version unchanged; numbers elements now explicitly declare the already enforced digit invariant in the local JSON Schema. ProcessingError.reason is an optional safe code; str(error) remains backward-compatible. When retry reservation fails after an actual timeout/connection/provider error, that original code is retained with reason=retry_budget_exhausted; do not reset budget or retry indefinitely. Saved-output acceptance stays17/30, no live inference calls in this audit. See ne06-results.md; release-quality and real DB integration are not verified.

Status: IMPLEMENTED and offline-verified standalone; NOT MERGED & INTEGRATED. No service code or SQL changed. ML schema is local news-event/1; adopt it explicitly before sharing a generated contract outside ml.

```python
from pathlib import Path
from ml.news_events_v1.contracts import NewsSnapshot
from ml.news_events_v1.extractor import Extractor, ProcessingError
from ml.news_events_v1.pipeline import to_annotation

news = NewsSnapshot.model_validate(snapshot_record)
extractor = Extractor(Path("ml/.scratch/news-events"), run_id="approved-run", live=True)
try:
    event = extractor.process(news)
    annotation = to_annotation(event)
finally:
    extractor.close()
```

`annotation` matches 0006 columns: news_id, schema_version, event_type, okved_classes, regions, countries, commodities, macro_factors, severity, summary, facts, payload, model, prompt_version, embedding, embedding_model. JSON-encode facts/payload using the backend driver's JSON wrapper; do not concatenate SQL. Timestamps are DB defaults; severity/embedding/embedding_model are null. event_type unknown is a valid SQL slug, payload.status preserves insufficient_data. Do not rank that as a confirmed event. Example JSON row is in example-annotation.json.

Existing DB `news.body` is not snapshot `lead`: backend must explicitly construct the <=500-character input excerpt and preserve publication timestamp/date_guessed; do not pass a full article into the snapshot contract. ML does not fetch links. Gazetteer covers only explicitly listed aliases in code; empty arrays mean no supported normalized tag, not global irrelevance. OKVED remains empty without a reviewed mapping.

Backend owns: queue transactions/claiming, cluster representative routing, upsert/idempotence policy, job retries across runs, team budget coordination, audit forwarding, DB access and HTTP/service deployment. The local request ledger is a safety ceiling for a sequential run, not a distributed budget. Do not instantiate a fresh run ID per job to reset it. `/agent/insight` remains a different company-specific contract.

Handle ProcessingError codes: live_disabled, missing_api_key, stopped, run_locked, invalid_ledger, budget_exhausted, connection_error, timeout, transport_error, provider_error, invalid_response, invalid_cache. Budget/stop/auth/invalid-response errors must not trigger unbounded backend retries. OSError/invalid NewsSnapshot are local caller/storage failures and must leave the job uncommitted; never delete partial output. No error string contains raw provider text.

Before deployment: adopt schema and feature dictionary; test DB JSON types/FKs/upserts against actual 0006; wire representative-cluster behavior and audit/budget policy; execute a separately enabled <=5-attempt gateway smoke test and report schema support/usage. No installed live worker, integration PASS, or model-quality PASS is asserted here.
