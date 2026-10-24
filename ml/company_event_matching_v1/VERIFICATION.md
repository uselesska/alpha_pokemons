# NE-07 specification, ticket and verification

## Scope and decisions

Approved task boundary: autonomous offline vertical slice, all changes under ml; no API, backend, source-profile or saved NE04–06 artifact changes. The attachment explicitly directs autonomous implementation; no additional specification gate was inferred from the earlier News→Events gate in ml/AGENTS.md.

Specification: load 727 source publications and 115 strict ML profiles; consume validated NewsEvent/payload JSONL; explicitly opt into inherited baseline; match observable features using feature-map rules; preserve source facts and profile provenance; rank deterministically; export JSONL/Markdown under ignored scratch. All business effects remain unknown hypotheses. Public test seams are the loader, matcher and CLI specified in the task. No UI or service added.

Domain decisions: publication is the source unit; existing Go cluster is optional grouping, never a newly inferred semantic event; candidate means a feature-supported review item, not a verified business effect or production Insight. Production remains extract/2; v3 remains unpromoted despite attachment wording. Saved results are evidence-validated, not semantically certified. No automatic monetary conversion between ML and Go profiles.

Ticket NE-07: implementation, tests, local smoke, documentation and Backend compatibility map complete. Deployment, persistence, /feed and frontend wiring remain Backend/Front work. No separate speculative tickets or ADRs needed for this reversible module.

## Verification evidence (2026-10-23)

Starting HEAD 19bfa76; branch codex/ml-news-events-v1; clean initial worktree.

TDD: initial loader/matcher test failed with ModuleNotFoundError; implementation made it pass. Further tests cover missing data, insufficient_data, source/tag rejection, FTS country intersection, regions, explicit OKVED, provenance, duplicate pairs, stable ranking, Go cluster grouping and CLI exports/output restriction. Full combined NewsEvent and matcher suite: 60 passed. Repeat export initially exposed a test-directory collision; fixed test isolation with unique scratch paths; rerun passed.

Offline smoke outputs: ml/.scratch/ne07/smoke-metrics.json, saved-events.jsonl, demo-selection.jsonl; CLI report and JSONL: ml/.scratch/ne07/team-demo-final/. Saved events came only from accepted current-extractor replay records in ml/.scratch/ne06/audit.json, with original processing metadata. No provider calls or reconstruction of rejected responses.

Full smoke: 727 publications, 115 companies; 17 saved accepted attempt records for 14 distinct news IDs, baseline on remaining 713. 2064 unique company/publication candidate pairs: 86 saved-extraction and 1978 baseline. Zero confirmed Insights. Three-company CLI: 62 cards (3 saved-extraction, 59 baseline). A diverse 12-card shortlist for three companies is in demo-selection.jsonl. These counts measure rule matches, not precision or validated business consequences.

## Review ledger

Implementer self-review, not independent code review. Backend contract research was delegated separately and captured in BACKEND.md.

- Spec: offline path, selectable company IDs, source preservation, deterministic score and exports implemented; unsupported assertions never promoted to confirmed Insights.
- Standards/scope: only new ml/company_event_matching_v1 files; original profiles/extractor/results untouched; outputs inside ignored scratch.
- False matches: require macro tag evidence for product rules and country intersection for trade; exact geography only. Known baseline semantic false positives remain review_required, never probability/impact claims.
- Profile semantics: external_confirmed sectors only; no candidate_external substitution; no payment-as-sales inference; no RUB conversion.
- Sources: quote membership, event URL/news/source identity and tag support checked; raw source-row/hash/column retained per feature; derived payment provenance retained. No bank analytics fabricated.
- YAGNI: standard library plus existing Pydantic contracts; no dependencies, RAG, embeddings, services, database or UI.
- Limit: semantic quality is not measured by these tests. Production readiness and actual DB/API integration are unverified.

Final self-review correction: geographic mentions in other/unknown/corporate categories no longer trigger geographic relevance alone (cultural Moscow false-positive observed and excluded); regression assertion added. Ruff check/format and diff whitespace checks pass. All code review judgments above are self-review.
