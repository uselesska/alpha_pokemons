# G2 self-review

## NE-06 review (latest)

Independent read-only agents /root/ne06_spec and /root/ne06_standards reviewed extractor diagnostics, declared numeric invariant, public-seam tests and offline audit; no blocking findings after recheck. They did not run tests/live APIs or independently label facts. Suggestions incorporated: assert retry_budget_exhausted reason, cover max-one connection/429/503 in addition to timeout, confirm subsequent fresh call stays budget-exhausted, expose safe reasons to CLI/evaluation, assert replay publication/reference IDs match. Primary alone edited implementation and authored all content/refusal judgments.

Spec: all 30 attempts classified separately by JSON, Pydantic, evidence and source-content correctness; unknown transport/completion data left unknown. Standards: explicit MockTransport for baseline/current, allowlisted diagnostic reasons, budget/cancel guards intact. Ponytail: no quote repair, new model/classifier/framework or prompt tuning; three small fixes only, SQL payload shape stable. 56 tests, schema parity and Ruff pass. Acceptance unchanged17/30; semantic model errors remain MAJOR Back-2 release limitation, not papered over as validator defects. Full semantic accuracy beyond primary labels remains self-reviewed, not independently verified.

## NE-05 review (latest)

Applied diagnosing-bugs/root-cause workflow to NE-04 artifacts and new development failures; TDD to fixed attempt ledger and regression seams; Spec Review and Ponytail to scope. Independent read-only agents /root/ne05_spec and /root/ne05_standards reviewed runner/scorer, not control labels/results. Only primary edited code and authored semantic self-review. Findings fixed: persistent STOP even for non-JSON 402/429, non-object JSON and non-string category metric crashes, misleading quote-support metric name, missing exact-reference precision/coverage/macro-F1 and title-only accuracy counters. Added tests, 47 pass; Ruff PASS. No prompt edits after control freeze.

Remaining MAJOR limitation explicitly handed to NE-06: valid JSON is not correct content; control usable annotations 5/10, accepted-and-correct category/modality 4/10 each. Quote support is a deterministic safety property, not independent fact precision. Manual per-item modality/attribution review is self-review; quote-tail, incomplete gap and malformed-output failures remain fail-closed. No validator weakening, taxonomy expansion, repair LLM, framework or new dependency. Production cap/default prompt unchanged. Known one-attempt ledger error masks interrupted transport subtype; report acknowledges unknown subtype and token cost. Full title-only fact/macro metrics and monetary-balance verification remain unestablished, not silently passed.

NE-04 live continuation self-review: actual gateway evidence obtained, including two fail-closed rejections. Replayed inconsistent abstention and invalid numeric field offline, preserved guards in two new regression cases, clarified prompt only (extract/2), and rechecked cache/budget without network. 39 tests and Ruff pass. Wrong category/missing numeric slots/excessive abstention remain MAJOR production-quality limitations, explicitly deferred to NE-05; no quality PASS. Detailed accounting/review in ne04-live-results.md. No independent agents used for this continuation.

NE-04 self-review (no independent agents used this turn): no production change, existing fake-HTTP test explicitly checks model/path/structured format/schema; 37 tests and Ruff pass. Credential availability only checked as booleans, no live traffic or cache reuse. Spec/Standards/Ponytail findings and continuation recorded in ne04-live-smoke.md. Live remains UNVERIFIED; missing key is not an authentication failure. No model quality conclusion.

Review type: self-review of proposed specification, not independent code review. No implementation exists yet.

- Spec: incorporated user decisions on existing Go clusters and self-created reference labels. Acceptance thresholds and operational defaults await approval.
- Standards/Data Engineering: preserve upstream files; snapshot lead differs from DB body; adapter targets 0006 explicitly; missing shared schema remains an adoption handoff.
- NLP: title-only data cannot support full contextual summaries. Use extractive facts/summary, per-fact modality and honest abstention; no truth-verification claim.
- Deduplication: retain Go ownership; only input-ID conflict checks locally. No semantic merging.
- Business relevance: tags need source evidence/mapping; severity null; no profile-based predictions at this stage.
- MLOps/cost: attempt ceiling includes retries, fallback and restarts; cache validates; price unknown; secrets excluded. Five live attempts cannot prove 40-item quality.
- Ponytail: no embeddings, workers, company-profile loading, new service or generic orchestration framework. Existing pydantic/httpx suffice.

Remaining risks: hand-authored evaluation bias; partial geographic normalization; structured-output gateway support; unavailable local interpreter; proposed quality thresholds on small control sample. All remain visible rather than marked resolved.

## Implementation independent reviews

Two separate read-only agents reviewed the implementation: `/root/review_spec` for Spec and `/root/review_standards` for Standards/security. Only the primary agent edited production code. Neither reviewer independently ran tests or live calls.

Resolved and covered by regression assertions:
- Valid title exceeding 1000 characters crashed baseline: supported extractive passage capped consistently.
- Non-object provider usage escaped typed error handling: explicit type validation.
- Fallback cache used primary-gateway identity: actual gateway stored and hashed, lookup/revalidation per gateway.
- Russian full dates bypassed calendar checks: supported textual full dates parsed; unknown full-date formats rejected. Numeric mentions require token boundaries.
- Model-supplied tags had no support path: explicit local source-backed mappings now derive conservative tags and TagEvidence from retained facts; unmapped OKVED/locations remain empty.
- Only selected 5xx retried: all 5xx covered under the one-retry/attempt ceiling.
- Gas tag matched newspaper word: restrict gas inflections.
- Macro-F1 penalized accepted alternatives: accepted class becomes target for that example.
- External predictions trusted derived tags: recompute full event and compare, including date_guessed.

Both reviewers rechecked fixes by reading current code and reported no remaining findings in their scoped rechecks. Primary ran final suite (37 passed) and Ruff. This is not independent empirical quality verification.

Ponytail self-review: no additional service, embeddings, framework, DB or company-profile loader; actual transport variation is isolated in one injected HTTP client. Remaining known limit: sequential local run coordination, to be replaced by backend coordination before concurrency. Python environment is now installed locally; runtime availability risk resolved. Other deployment/model/evaluation risks remain as documented.
