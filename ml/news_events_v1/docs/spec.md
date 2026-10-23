# News → Events v1 — specification

Status: APPROVED by user in conversation, 2026-10-23. Scope decisions accepted: one publication per annotation, existing Go clusters; author-created evaluation labels with explicit self-review.

## Problem statement

Backend has normalized publications and duplicate clusters but lacks validated factual annotations. 505 of 727 snapshot rows have no lead. Extraction must preserve uncertainty instead of completing missing context or predicting company impact.

## Solution and user stories

1. Back-2 can process one snapshot publication and obtain a validated event without loading company profiles.
2. An analyst can trace every retained fact to a quote from the input.
3. A short or ambiguous publication can produce partial information or insufficient_data.
4. A developer can reproduce validation and failure handling offline without credentials.
5. An evaluator can compare a baseline and extractor against frozen author labels, including unseen control examples.
6. Back-2 receives SQL-compatible values without ML changing the database or claiming jobs.

## Input and output contract

Input NewsSnapshot follows the existing Go snapshot: required id, source_id, absolute HTTP(S) url, nonempty title, timezone-aware published_at; lead defaults to empty when absent. Optional date_guessed=false, lang, categories. Validate strict types, dates, ID format and field limits; reject unexpected fields. Snapshot lead limit 500 characters. Reader reports invalid row numbers and duplicate IDs; it does not silently repair inputs or overwrite data. Exact repeated records may be skipped and counted; conflicting records with one ID are errors. No new similarity clustering.

Interface: process one validated NewsSnapshot with an injected model client, returning NewsEvent. A pure adapter converts that event to NewsAnnotationPayload. Reader and batch CLI exercise the same interface. Transport failures remain typed processing errors, never masquerading as insufficient_data.

NewsEvent has schema_version=news-event/1, news_id, status (ok, partial, insufficient_data), event_type, assertion_status, summary, facts, entities, okved_classes, regions, countries, commodities, macro_factors, information_gaps and processing metadata. Unknown fields forbidden recursively. Output caps prevent unbounded facts/text. Host code sets identity, versions, source references and model metadata; the model cannot invent them.

Initial closed event vocabulary: key_rate, inflation, currency, commodity_prices, labour_market, consumer_demand, regulation, sanctions, logistics, corporate, other, unknown. Unsupported model categories are validation errors. macro_factors initially uses the economic subset of this vocabulary; this is a local proposed vocabulary, since feature-map is still a draft. No claim of a shared deployed dictionary.

assertion_status: occurred, announced, proposed, forecast, opinion, uncertain. It describes the principal claim; individual facts also carry their own assertion_status. Publication time is not event time. date_guessed must remain visible in processing/input provenance. Forecast numbers remain forecasts, never observed outcomes.

Each fact contains a literal quote, input field (title or lead), assertion_status and optional verbatim entities, dates and numeric mentions. Source reference is host-generated news:<id>, URL comes from input. Quotes must be exact substrings of the named field; every listed entity/date/number must occur in the quote. Explicit dates must parse; partial dates stay text without invented year. Numbers stay source strings, avoiding locale/unit conversions. This verifies source support, not the truth of the publisher's claim.

Summary is an extractive, supported passage for v1, not unrestricted model paraphrasing. Entity and tag evidence must likewise reference input quotes. OKVED inference requires an explicit local mapping with evidence or remains empty. Countries uppercase; unmapped regions/countries remain unnormalized in payload evidence and are omitted from indexed arrays. No guessed company sensitivity.

No confirmed facts -> insufficient_data, empty facts and unknown event_type; summary nullable. Partial results contain supported facts plus explicit gaps. An empty lead alone does not force abstention. Unsupported output is rejected as invalid_response; no automatic second LLM call to repair it. A verified quote does not make arbitrary attached interpretation valid: typed fact fields are extractive in this slice.

## Adapter and ownership

Emit existing news_annotations columns: news_id, schema_version, event_type, supported tag arrays, summary, facts, payload, model, prompt_version. severity, embedding and embedding_model are null. payload contains the full validated event including status and provenance; facts is a JSON array. DB timestamps are omitted to use defaults. schema_version is local news-event/1, pending Back-2 contract adoption; do not pretend the missing shared schema exists.

On insufficient_data, event_type=unknown, arrays/facts empty and status retained in payload. Whether to persist that annotation is backend policy; no direct SQL writes. Backend owns duplicate-cluster routing and use of the representative annotation, queue claims, retry policy across jobs, transactions, audit integration and deployment. ML owns extraction, validation, local cache and adapter. Existing company-specific /agent/insight is unchanged.

## Model, cost and operational controls

Use Pydantic v2 and httpx already declared by py-ai, Python 3.13 target. No new framework or infrastructure. Inject transport at the client seam for offline tests. Version the prompt and JSON Schema locally. News is untrusted user data; system instructions forbid following embedded instructions. Validate even if gateway supports structured response_format; gateway capability remains UNVERIFIED until a bounded live probe.

Default is offline, with a deterministic keyword baseline for comparison and fake responses for extractor tests. Live requires explicit flag and environment key; no automatic requests during import, tests or evaluation. Primary model google/gemma-4-26b-a4b-it; Qwen experiment deferred.

Live request budget at most five physical attempts in first run, including retries/fallback, reserved before dispatch. Timeout 30 seconds per attempt; at most one retry. Secondary gateway used only for connection failure; do not retry/fallback for auth errors or invalid response. Retryable HTTP 429/5xx may retry once on the primary. Ambiguous timeouts count as spent attempts. Check cancellation/stop file before every attempt. Sequential execution avoids budget races. No claim that request counts enforce a monetary team budget.

Cache validated successes atomically under ignored ml storage; key includes canonical input digest, model, gateway, prompt/schema versions and generation settings. Revalidate on read; corrupted cache is reported and never trusted. Cache hit uses no request budget. Errors are not cached. Record latency, attempts, token usage (null if absent), cache status and cost=unknown. Log only allowlisted metadata: never auth headers, raw provider errors or credentials. Live batches need a persistent attempt ledger to prevent restarts silently resetting the same run budget; use a new explicit run ID to begin another run. No bulk live processing of the snapshot.

## Evaluation and acceptance

Select 40 real publications across sources, short inputs, regulation, numbers, forecasts/opinions, and ambiguity, plus 8 synthetic edge cases including prompt injection and duplicate handling. Coverage gaps in the snapshot must be explicit; no fabricated real examples. Mark provenance author_labeled and self_reviewed, never independent/expert-verified. Freeze labels and input hashes before extractor evaluation. Use 25 real records for development, 15 as control; control labels never enter the prompt. Synthetic cases test behavior separately from real-news quality.

Labels include expected category, assertion status, permitted facts with exact evidence and acceptable abstention. Record ambiguity and acceptable alternative labels before scoring. Do not modify labels merely to improve a model score; corrections require a separate rationale and rerun disclosure.

Acceptance proposals: all offline contract/safety/error tests pass; zero unsupported retained facts, invented numeric/date mentions or leaked secrets in the evaluated set; category accuracy >=80% on unambiguous control items; assertion-status accuracy >=90%; abstention precision and recall reported with numerators/denominators (not a percentage alone). Also report coverage so universal abstention cannot pass: >=70% of control items labeled answerable must retain at least one expected fact. Fact precision/recall and category macro-F1 reported separately for full set and title-only subset. Thresholds are MVP gates on this small set, not production quality claims.

Baseline runs on all 40 offline. Fake LLM proves pipeline behavior only, never Gemma quality. With live disabled, model-quality gates remain UNVERIFIED. At most five live requests can establish a smoke test, not validate full control-set metrics. Repeatability: identical cache hits; fresh-model determinism is not assumed.

Required behavioral tests: valid record; missing lead; ambiguity/insufficient data; repeated/conflicting IDs; malformed JSON/unknown category/extra fields; unsupported numbers/entities/dates/quotes; mixed fact and forecast; prompt injection; timeout/provider failure; retry/fallback accounting; budget exhaustion and stop; restart ledger; cache hit and invalidation; corrupted cache; secret-free logs; SQL payload shape. Follow existing fake-LLM/httpx test style without moving or changing team tests.

## Out of scope

Semantic event merging, embeddings, company ranking, full-text fetching, fine-tuning, RAG, new services, DB migrations and deployed worker. No push/PR/merge. No claim of integration before actual backend checks.
