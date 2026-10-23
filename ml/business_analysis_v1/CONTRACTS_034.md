п»ї# ML-03.4 contracts and calibration

All changes stay in the local ML workspace. Production/runtime integrations are unchanged.

## Version boundary

`Context`, `Draft` and `analysis-trace/1` remain readable. Historical raw responses are never
rewritten. `replay_live` selects the original numeric policy for trace/1 and writes separate
`replay-034/` artifacts. `legacy-calibration-034.json` compares those same responses with the
calibrated numeric rule: one numeric-ID finding disappears, but other blockers remain, so
no historical Gate acceptance changes. V1 retains its literal gap check; automatic semantic
migration of old prose is deliberately unsupported. The typo case needs reviewed migration.
The original source-ID replay CLI is v1; new traces use `replay_live` directly.

`upgrade_context` explicitly creates evidence-context/2. It adds structured gaps while retaining
all original source facts and human explanations. Known IDs include debt_amount, contract_rate,
credit_maturity, bank_analysis, business_exposure and exposure_size, as applicable. Other legacy
limitations receive stable content-derived IDs. These identify input limitations, not model
predictions. Live output must acknowledge exactly the known ID set; prose can be paraphrased.
An arbitrary generic phrase without these IDs fails Gate. Acknowledged IDs resolve to the
context's human-readable explanations; their wording is not reinterpreted by deterministic code.

`extend_context` adds explicitly identified publication excerpts without modifying NewsEvent.
It checks the publication URL and exact inclusion in reviewed page_text, records the excerpt
fingerprint, locator, retrieval time and modality. Caller review establishes authenticity, as
with the existing bank excerpt adapter. In the study, reviewed public excerpts were matched
against retrieved HTML and its original byte fingerprint retained in local public-excerpts.json.
Only selected de-identified fragments enter LLM payloads. Stored source.page_sha256 fingerprints
the supplied reviewed fragment, not the original HTML file. No hidden full-page text is sent.

## Draft version 2

All v1 claim sections remain. New required fields:

- schema_version: analysis-draft/2
- outcome: substantive_analysis or insufficient_evidence
- acknowledged_gap_ids: all context gap IDs, no invented IDs
- uncertainty: explicit limitations for substantive analysis
- refusal: null for substantive analysis, otherwise a structured object

A refusal contains reason, missing_evidence (known gap IDs), known_fact_ids, personalization_limit
and needed_data. Known fact quotations remain in confirmed_facts. Analytical effects are empty.
A substantive Draft requires the existing linked fact-feature-mechanism-consequence chain and
explicit uncertainty. Exact source quotation, source modality, feature/evidence links and bank
attribution checks remain in force. Gate3 treats an independently validated feature_ids entry
as a typed source reference; it need not also appear in generic evidence_ids. Each core claim
still needs a quoted news reference and a shared confirmed-news/known-feature pair. V1 and
recorded pre-Gate3 traces retain the old duplication rule during exact replay.

`analytical_outcome` is separate from `verification_status`. An accepted refusal may have
verification_status=accept_for_review while outcome=insufficient_evidence. Neither is publication:
published is always false. Nonempty Critic findings cannot produce accept_for_review; Gate
findings stop the normal workflow before Critic. JSON structure cannot establish economic truth.

## Numeric policy

Check Claim.text, never serialized JSON. Strip only complete provenance-known IDs (with token
boundaries) and complete verbatim cited news quotations before checking for remaining digits.
ClaimV2 has an optional source_numbers list, default empty for old traces. Each SourceNumber
contains kind (source_percentage, source_date or company_effect), value, evidence_id,
source_quote, mention and zero-based occurrence. Gate validates a cited news reference, exact
quote inclusion, the number's presence and kind, and a specific occurrence in the original
claim text. Only that value occurrence is masked. Another equal number elsewhere is still
checked. A company_effect entry never licenses an unsupported quantitative prediction.
Source dates can be ISO, dotted/slashed or day/month-name forms; percentages require %.
Unknown technical-looking strings are not automatically whitelisted. Mutation tests cover
known IDs, ID prefixes, unsupported values, exact source dates/percentages, invalid provenance,
and repeated source35% followed by an unsupported company35% effect.

Substring/occurrence validation establishes attribution, not economic entailment. Declaring a
company forecast as a source percentage is semantic scope laundering and must be rejected by
Critic/human review. Actual company-feature counts in prose (e.g. workforce bands), generic
source counts and unannotated shortened numerical paraphrases remain conservatively blocked;
this study does not claim to solve unrestricted numerical entailment in natural language.
V4 v2 traces without source_numbers normalize this optional field only in derived replay
comparisons; original bytes are unchanged.

## Prompts and generation

V1 retains business-analysis/2. The paired baseline uses business-analysis/4, with separate Critic instructions for
substantive analysis and refusal. The same Analyst instruction, schema, context fingerprints,
temperature=0 and max_tokens=4000 are used across models. GLM's forced thinking exhausted the
initial pilot output; reasoning_effort=low is an explicit GLM-specific transport setting for the
main comparison. Protocol v5 adds source-number provenance; protocol v6 tests a single
news-only confirmed_facts instruction on a frozen held-out set. Suite7 keeps Analyst6 wording
and changes only substantive Critic guidance so findings contain defects, not successful OK checks. Gemma has no corresponding
supported thinking setting. Initial GLM default
pilot failures remain in the ledger and are not silently replaced.

Gateway units are not labeled RUB. Reservations precede dispatch; every physical attempt has
post-call /key/info. All inference is sequential, opt-in and without retries or fallback.


Final Gate4 also validates optional source_numbers metadata in exact fact/bank quotations.
Exact quotations themselves do not require number annotations, but supplied annotations
cannot contain unsupported dates or missing occurrences. Pre-Gate4 replay explicitly keeps
the former metadata policy; canonical calibration is recorded separately in the summary.
Typed citation calibration remains unchanged. Preferred current workflow is GLM -> Gate4
-> outcome-specific Critic7 -> human review. T2 historical acceptance is not a Gate4 acceptance.


Final Gate4 validates optional source_numbers in exact fact/bank quotations as well.
Quotations need no annotations, but supplied annotations cannot hide unsupported dates
or missing occurrences. Pre-Gate4 replay keeps its historical metadata policy; canonical
Gate4 decisions are recorded separately in quality-summary-034.json. T2 is not accepted
under Gate4. Preferred workflow: GLM -> Gate4 -> outcome-specific Critic7 -> human review.
