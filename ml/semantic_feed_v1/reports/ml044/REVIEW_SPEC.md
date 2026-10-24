# ML-04.4 Spec review

Reviewed the worktree against initial HEAD `3d6753e8b3d052c21da95185fea4fa727cf270af`
and the two user-supplied task documents. Scope: other agents' validator,
personalized feed, Inspector, Analyst adapter, optional generation settings,
three-case experiment and final `ML044_REPORT.md`. This separate-agent code review
is not independent human economic gold. My own audit implementation was excluded.

**Disposition: no unresolved blocking specification defect found in the reviewed
implementation. Product acceptance remains partial, as the final report states.**

- §5: v2 separates employer principal exposure from ordinary realization unknowns.
  The five reviewed MROT cases recover; P08, unknown principal premises, missing
  workforce/jurisdiction and corrupted references stay blocked. Original successful
  v1 results and frozen inputs remain unchanged. Recovery is explicitly a narrow
  development-derived rule, not independent evidence of generalization.
- §§6/8: raw, validated-v1, validated-v2 and AI-reviewed layers remain explicit.
  Raw acceptance cannot become supported relevance. Role changes preserve
  applicability, evidence, modality and conditions. Missing cases remain visible;
  repeated MROT publications count as one subject. The earlier card-provenance
  omission was fixed: model, matcher/prompt/schema and validation versions now
  accompany the explicit layer.
- §9: the existing ContextV2 → Analyst7 → Gate4 → Critic7 path is reused. Selected
  quotes, company evidence, bridge, conditions and gaps survive the adapter.
  Saved Analyst/Critic drafts bind to their actual responses, requests and context.
  Failed gates expose diagnostics, not accepted prose or invented bank positions.
- §10: defaults remain unchanged; the explicit experiment omits max_tokens and uses
  verified GLM high. The shared guard, durable reservations, fixed six-attempt
  ceiling and exact replay prevent silent retries. This is local process protection,
  not distributed coordination across every user of a shared key.

Execution evidence: **79 targeted tests passed**, including localhost HTTP behavior,
validator regressions, layer/role safety, generation settings and experiment replay.
The final result records three new Analyst attempts1583–1585, all `revise`, Critic0;
no accepted model insight is claimed. Historical holdout remains4thematic/6no_match/
2unavailable; its post-hoc replay is not presented as unseen evaluation.

Remaining requirements are accurately disclosed: no diverse supported feed for the
three control companies, no accepted new Analyst cards, no full-text extractor or
production backend integration, no independent human gold, no confirmed automatic
Ponytail hook activation. Targeted enrichment stops at an evidence-gap plan because
local parser data has no exact source overlap. These are unfinished product goals,
not concealed successes. Final preservation separates916 immutable files and1582
unchanged old ledger rows from three newly appended attempts.
