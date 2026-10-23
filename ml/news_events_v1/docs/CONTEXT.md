# News → Events context

NE-06 latest: complete offline audit and diagnostic/schema fixes, no paid calls. Read current handoff and ne06-results.md. Evidence acceptance unchanged17/30; false refusals not demonstrated under implemented policy; six accepted outputs have primary semantic errors. Safe ProcessingError.reason now exposed; numeric schema declares existing digit requirement. Production default remains extract/2, v3 remains an unpromoted development candidate; no prompt changes after control exposure.

Latest: NE-05 completed 30 new attempts, frozen extract/3 candidate with mixed semantic gains and poor validated yield; production remains extract/2. Both NE-04 and NE-05 attempt allowances exhausted. Control indices 25..34 are now observed and must not be reused as unseen evaluation. Read current handoff.md and ne05-results.md. No automatic production promotion or extra live calls.

Scope: standalone Python module and local adapter `NewsSnapshot → NewsEvent → NewsAnnotationPayload`; no team-service edits or SQL migrations. Source request: user attachment, 2026-10-23.

NewsSnapshot is one source publication (title and optional lead), not a full article. NewsEvent is a proposed validated factual annotation, not a company-specific impact prediction. EventCluster is the existing Go grouping of duplicate publications; semantic event merging is not yet agreed. NewsAnnotationPayload targets migration 0006 columns; it is not the existing Insight API response.

Gemma model ID supplied by user: `google/gemma-4-26b-a4b-it`; Qwen experiment optional. Gateway capabilities and prices remain unverified. Live calls off; first authorized run at most five requests including retries. Shared team budget is 500 RUB/day, reset 03:00 Moscow; this is not an ML allocation. Unknown prices must remain unknown.

G0 complete locally. G1 resolved: one publication per annotation using existing Go clusters; agent authors reference labels and self-reviews them before comparison with program output. No independent expert review of labels claimed. User approved spec.md at G2. G3/G4 standalone offline implementation complete; tests, limitations and exact status in verification.md. Independent code reviews are recorded in review-ledger.md. No live model or DB integration claim.
