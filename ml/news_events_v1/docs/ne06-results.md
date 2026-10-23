# NE-06 — offline audit of structured Gemma responses

Base: 3d7a2c3, codex/ml-news-events-v1, initially clean checkout. Scope: ml/ only. **Real LLM calls in NE-06: zero.** NE-04/NE-05 budgets remain exhausted. No prompt edits, automatic quote trimming, field reassignment, silent semantic repair, new taxonomy or model calls for JSON repair.

## Finding

The gap between raw classification and usable annotations is mostly real model-output failure, not false evidence rejection. Of 30 attempts: 29 bodies were saved, 28 are syntactically valid JSON, 17 pass the original schema/evidence path, 11 violate evidence/business invariants, one is malformed JSON and one has no response body. `finish_reason` was not captured, so generation completeness is UNVERIFIED, even for saved bodies. The malformed response contains 2000 completion tokens; truncation is plausible, not established. No absent response was reconstructed.

No false evidence rejection was demonstrated under the implemented contract. Exact quote mismatches are four refusals, entity-not-in-selected-quote two, missing required gap explanations four, and digitless numeric mention one. These eleven refusals are justified against the implemented rules. Missing gap metadata is a contract violation, not proof the factual assertion is false. The spelling 'четыре года' is a real source duration, not a hallucination; its placement in the digit-only numbers field violates the current policy. It could be represented as a source duration in dates or retained in a quote, but this audit does not move it automatically.

## Error ownership and root causes

- **Model error:** invented quote suffixes, entity copied from a different field/quote, known category/modality errors, and partial results with empty gaps despite explicit v3 rules. Exact source-substring validation correctly rejects these. Literal evidence alone cannot guarantee semantic category or per-fact modality.
- **Prompt error/alignment gap:** v2 did not explicitly tell the model that refusal needs a gap explanation or that numbers require digits. The original JSON Schema likewise allowed any nonempty numeric string. Existing v3 clarifies both; no new prompt is tuned on the now-observed control.
- **Contract error:** no evidence that a correct answer cannot be represented. Existing event vocabulary covers all sampled topics (GDP may remain other, salary labour_market). Schema under-specification of the already implemented digit-only invariant is corrected below; cross-field evidence checks remain a separate layer. Pydantic-derived structural checking is used, not an independent third-party JSON Schema engine.
- **Validator error:** zero proved false refusals on saved content. The confirmed implementation defect is diagnostic: a retry reservation could replace an initial connection/timeout/provider failure with budget_exhausted. It is fixed prospectively; historical missing transport subtype stays unknown.
- **Insufficient input:** instructional question and unnamed industry examples correctly abstain when gaps are explained. Lack of lead is not itself grounds for refusal. Short-title category/modality mistakes are not relabelled as insufficient input to improve scores.
- **Infrastructure error:** one body absent; precise subtype unlogged. One malformed JSON body has unresolved model-versus-truncation origin. Invalid syntax is safely refused regardless of that uncertainty.

## Before/after on the identical stored bodies

Replay executes old code materialized from Git commit 3d7a2c3 and current code through each public Extractor.process interface, both with explicit MockTransport. This is replay of actual saved content inside synthetic HTTP envelopes, not new Gemma inference. Original provider usage and generation-completion metadata are not invented by replay.

| Measure | Before | After |
|---|---:|---:|
| Physical attempts in source experiment | 30 | same 30 |
| Bodies available / parseable JSON | 29 / 28 | 29 / 28 |
| Structurally valid Pydantic results | 28/30 | 27/30 |
| Passed complete schema+evidence path | 17/30 | 17/30 |
| Accepted with correct primary category AND modality | 11/30 | 11/30 |
| Accepted with known primary semantic error | 6/17 accepted | 6/17 accepted |
| Justified content refusals | 12 | 12 |
| False content refusals demonstrated | 0 | 0 |
| Separate technical no-response cases | 1 | 1 |

The structural count falls by one because a digitless numeric mention is now rejected at Pydantic/JSON Schema instead of evidence validation. Acceptance does not fall or rise. The twelve justified content refusals are eleven policy/evidence violations plus one invalid JSON; the technical missing response is separate. Eleven accepted-and-correct counts use the frozen primary labels and source support, not independent world-truth verification or proof every optional field is complete. Duplicate facts, omissions and subjective label boundaries are separately noted; these counts must not be called full semantic precision. At least six accepted outputs have known primary-field errors that a source-substring check cannot detect. They remain model limitations, not silently fixed cases.

Control still has 5/10 accepted, 4/10 accepted-and-correct category, 4/10 modality; their intersection is only 3/10. This is the same exposed control, not a new blind evaluation. No Gemma improvement is claimed from unchanged-body replay.

## All 30 physical attempts

Legend: B/G = body saved / complete generation; '?' means finish_reason absent. J = syntactic JSON. S = structural schema before→after. E = evidence path before→after; '-' = not reached. C/M = raw primary category/modality correct against frozen labels. Evidence-refusal judgments concern the contract, not publisher truth. Rows with invalid/missing JSON have unassessable primary fields.

| # | News ID / phase / prompt | B/G | J | S old/new | E old/new | C/M | Exact failure layer/reason | Ownership / root cause | Refusal judgment / minimal fix |
|---:|---|---|---|---|---|---|---|---|---|
| 1 | vedomosti_economics_563b3068a40f / before / ne05/extract-v2 | Y/? | Y | Y/Y | Y/Y | N/N | accepted: primary_label_mismatch | Model error: Wrong inflation topic and measured-change modality. | No refusal. Correct topic/modality in generation; do not infer truth from quote. |
| 2 | vedomosti_economics_361e7d41b303 / before / ne05/extract-v2 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | Model limitation: Forecast retained; overlapping repeated fact, omitted numeric slot. | No refusal. Improve numeric coverage without rewriting saved output. |
| 3 | cbr_events_215d3dba6fb0 / before / ne05/extract-v2 | Y/? | Y | Y/Y | Y/Y | N/N | accepted: primary_label_mismatch | Model error: Rate communication misclassified other/uncertain. | No refusal. Keep key_rate and announced; no deterministic relabelling. |
| 4 | vedomosti_economics_2654dc60cac9 / before / ne05/extract-v2 | Y/? | Y | Y/Y | Y/Y | N/N | accepted: primary_label_mismatch | Model error: Tax proposal misclassified other/uncertain. | No refusal. Model must preserve proposal modality. |
| 5 | vedomosti_economics_de04b54888e7 / before / ne05/extract-v2 | Y/? | Y | Y/N | N/- | Y/Y | schema: schema_validation | Prompt/schema alignment: Spelled-out source duration in digit-only numbers; v2/schema omitted rule. | Justified under implemented policy. Expose existing digit rule in schema; no automatic field move. |
| 6 | cbr_events_a0fd0cd21dd1 / before / ne05/extract-v2 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: information_gaps_required | Prompt error: v2 omitted explicit nonempty refusal gaps; canonical rule still violated. | Justified contract refusal. Future generation must explain refusal; no invented explanation. |
| 7 | vedomosti_economics_563b3068a40f / after / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | Model error: Correct topic/modality but identical quote repeated three times. | No refusal. Dedup policy needs explicit review; do not inflate factual precision. |
| 8 | vedomosti_economics_361e7d41b303 / after / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Supported GDP forecast with correct literal year and numeric mention. | No refusal. No repair needed. |
| 9 | cbr_events_215d3dba6fb0 / after / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Supported rate-summary publication with announced modality. | No refusal. No repair needed. |
| 10 | vedomosti_economics_2654dc60cac9 / after / ne05/extract-v3 | N/? | - | -/- | -/- | -/- | infrastructure: response_absent; subtype_unlogged | Infrastructure error: Body absent; subtype and generation finish unknown. | Unassessable. Fix prospective retry-error mask; never reconstruct historical cause. |
| 11 | vedomosti_economics_de04b54888e7 / after / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: quote_not_in_source | Model error: Invented quote suffix; lead also mixes observed/future clauses. | Justified evidence refusal. Model must copy exact source and separate claim modalities. |
| 12 | cbr_events_a0fd0cd21dd1 / after / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | Insufficient input: Instructional question without factual answer, explained abstention. | Justified model abstention. Retain abstention; no event invention. |
| 13 | cbr_events_cee4f41f506c / other / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: quote_not_in_source | Model error: Invented quote suffix and duplicated claim. | Justified evidence refusal. No automatic suffix trimming. |
| 14 | vedomosti_economics_fd877af2f1b7 / other / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/N | accepted: primary_label_mismatch | Model error: Expert opinion in lead assigned proposed modality. | No refusal. Preserve per-fact modality; do not change reference label. |
| 15 | vedomosti_economics_1cbe0fe83c04 / other / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: quote_not_in_source | Model error: Debt quote has invented trailing punctuation. | Justified evidence refusal. Copy exact source; do not repair silently. |
| 16 | cbr_events_a334f1beced5 / other / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: New investment rules represented regulation/announced. | No refusal. No repair needed. |
| 17 | vedomosti_economics_3304809c5984 / other / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: quote_not_in_source | Model error: Opinion quote has invented trailing punctuation. | Justified evidence refusal. Preserve quote exactly. |
| 18 | vedomosti_economics_a7a4b8556f77 / other / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: mention_not_in_quote | Model error: CBR entity not present in selected shortened quote. | Justified evidence refusal. Select attribution-inclusive quote or avoid unsupported entity. |
| 19 | vedomosti_economics_d3f72427c1b1 / other / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Observed inflation and literal 0.06% supported. | No refusal. No repair needed. |
| 20 | vedomosti_economics_8ab6db1887e8 / other / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Tariff-law draft correctly represented as proposed. | No refusal. No repair needed. |
| 21 | vedomosti_economics_7fe2107f1c37 / control / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/N | evidence: information_gaps_required | Model error: partial with empty gaps; announced versus occurred also mismatched. | Justified contract refusal. Do not fabricate gap text or relabel modality. |
| 22 | vedomosti_economics_7a560da11503 / control / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: mention_not_in_quote | Model error: Entity from lead attached to title quote. | Justified evidence refusal. Keep entity in corresponding evidence fact only. |
| 23 | vedomosti_economics_9a9dfb0a96df / control / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Customs-revenue forecast supported and attributed as forecast. | No refusal. No repair needed. |
| 24 | vedomosti_economics_ccbae04476a4 / control / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: information_gaps_required | Model error: partial with empty gap explanation. | Justified contract refusal. Model must supply real gap or choose genuinely complete status. |
| 25 | vedomosti_economics_62438ade0c84 / control / ne05/extract-v3 | Y/? | Y | Y/Y | N/N | Y/Y | evidence: information_gaps_required | Model error: partial with empty gap explanation. | Justified contract refusal. No automatic ok status conversion. |
| 26 | cbr_press_f9adef694d05 / control / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | N/Y | accepted: primary_label_mismatch | Model error: Coin issue wrongly classified corporate; quoted announcement supported. | No refusal. Category is model-quality issue, not source-validation defect. |
| 27 | cbr_press_71cab41036e2 / control / ne05/extract-v3 | Y/? | N | -/- | -/- | -/- | json: json_syntax | Infrastructure/model unresolved: Malformed JSON at 2000 completion tokens; finish_reason absent. | Justified syntax refusal. Capture finish_reason prospectively; no guessed truncation repair. |
| 28 | lenta_economics_b47190043b25 / control / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | None demonstrated: Unnamed energy price increase retained without inventing commodity. | No refusal. No repair needed. |
| 29 | lenta_economics_beb5cdc71bcf / control / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/Y | accepted: - | Insufficient input: Unnamed industry/action correctly yields explained abstention. | Justified model abstention. No fabricated event identity. |
| 30 | lenta_economics_e7d46260399e / control / ne05/extract-v3 | Y/? | Y | Y/Y | Y/Y | Y/N | accepted: primary_label_mismatch | Model error: Enacted emergency assigned announced rather than occurred. | No refusal. Modality needs model improvement; do not relabel saved output. |

## Confirmed fixes and compatibility

1. **Preserve original failure on exhausted retry reserve.** When the first dispatched attempt fails and the retry cannot reserve a slot, return the original timeout/connection_error/provider_error with safe reason retry_budget_exhausted. A fresh call with an already exhausted ledger still returns budget_exhausted. STOP/lock/corrupt-ledger failures are not reclassified. No extra request can escape reservation.
2. **Safe actionable diagnostics.** ProcessingError keeps its original str(code) and gains optional reason. Fixed codes distinguish envelope, JSON, schema, usage and static evidence reasons; no raw provider/Pydantic error or source text is interpolated. CLI displays the safe detail, and future evaluation records it. Historical artifacts are unchanged. Cache/output acceptance rules remain strict.
3. **Synchronize numbers schema with existing digit rule.** NumericMention adds pattern \\d to the declared string constraint, and extraction.schema.json is regenerated. This expresses an existing rejection earlier; arrays remain arrays of verbatim strings, the SQL news_annotations payload shape and accepted values do not change. No automatic conversion of spelled-out durations, acronyms, dates or numeric roles. Whether the gateway enforces this schema constraint remains UNVERIFIED without a new authorized experiment. Cache keys already include the schema, so updated contracts use a new namespace without deleting old evidence.

No deterministic transform of model quote text was introduced. Even apparently mechanical suffix removal changes the model's asserted evidence; accepting a repaired version would need an explicit provenance-preserving rule, unique source alignment and a separately reviewed interface. Current invalid quote tails remain refused. Dates/numbers in accepted quotes are preserved verbatim; no false calendar rejection was found in this sample. A broader supported-date-format policy remains a possible future decision, not an invented defect fixed here.

## Verification and review

56 pytest tests PASS; Ruff check/format PASS. New red→green regressions cover max-one-attempt timeout/connection/429/503, subsequent exhausted-ledger behavior, safe diagnostic layers, declared numeric pattern and generated-schema parity. Saved-body replay assertions verify ordered attempts 1..30, matching publication IDs and identical facts for all accepted old/new outputs. The first test invocation hit a missing scratch-directory setup issue, corrected before observing the actual four intended red failures; it was not counted as a code regression.

Independent read-only Spec and Standards/Ponytail agents reviewed implementation and offline replay, reported no blocking issues after follow-up. They did not run tests, perform live calls or independently establish labels/world truth. Primary agent performed the full source/content audit and wrote the per-row ownership judgments. Review suggestions incorporated: preserve safe reasons in callers, test other retry modes, assert matching news IDs. All source news, frozen labels, 115 profiles and prompts retain their prior hashes; exact-secret scan passes without printing the key. Old NE-05 response artifacts and attempt ledgers are not modified.

Reproduce offline from checkout root using local environment:

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest ml/news_events_v1/tests -q -o cache_dir=ml/.scratch/ne06/pytest-cache --basetemp=ml/.scratch/ne06/recheck-tmp
ml/.scratch/venv/Scripts/ruff.exe check ml/news_events_v1 --cache-dir ml/.scratch/ne06/ruff-cache
ml/.scratch/venv/Scripts/ruff.exe format --check ml/news_events_v1 --cache-dir ml/.scratch/ne06/ruff-cache
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1.eval.offline_audit
```

The audit command intentionally refuses an existing ml/.scratch/ne06/audit.json; preserve or rename only that task-owned output before a repeat. Its baseline_pkg and replay caches remain inside ml/.scratch. It never loads credentials or constructs an unmocked HTTP transport. Full audit evidence is there; tracked ne06-audit.json contains the per-attempt summary, without duplicated NewsEvents or provider text.

## Next experiment and Back-2

Not ready for unattended model-driven enrichment; do not promote v3 merely to improve apparent acceptance. Retain strict guards. Integration interface shape is stable, but PostgreSQL/queue integration is UNVERIFIED. Live inference quality after the schema/diagnostic changes is also UNVERIFIED. NE-06 made zero paid calls; both earlier allowances remain exhausted.

ne06-next-evaluation.json proposes twenty snapshot publication IDs outside all forty frozen reference records and all prior NE-04/05 input IDs. These publications were not used as model inputs in those experiments. They are candidates, not an established independent holdout: review semantic overlap/duplicate events, source/time diversity and input sufficiency; then label and freeze them before any new prompt iteration. Keep the already observed control for regression analysis only. Separate expert review of new reference labels would reduce shared author bias. The five remaining original control items alone are too small for a strong new gate.

Before further paid calls, obtain a new explicit budget and choose a focused experiment on schema enforcement, exact evidence copying and gap consistency. Record finish_reason, token-limit/truncation signals and allowlisted error causes at capture time; never reconstruct them afterwards. Do not add another LLM repair call. No push/PR/merge in this ticket.
