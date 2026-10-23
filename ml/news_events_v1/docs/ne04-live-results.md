# NE-04 — real Gemma smoke results

2026-10-23, Moscow. Continues the same experiment after the user made NEWS_EVENTS_API_KEY available in ignored root .env. Base HEAD a2b90b9; branch codex/ml-news-events-v1. Only that exact variable was loaded into the request process; .env was read-only and no credential value was printed or persisted. Earlier missing-key report is historical, superseded by this live report.

## Transport and schema

Primary https://changellenge.up.railway.app/v1 accepted authentication and /chat/completions for google/gemma-4-26b-a4b-it. All five physical attempts returned HTTP 200 with content and usage. Request used response_format=json_schema, strict=true. No fallback or automatic retry occurred; one deliberate repeat after offline diagnosis/prompt correction is included in the five-attempt ceiling. One persistent run ID, ne04-gemma-smoke, was used throughout; ledger and independent request-hook counter both ended at five.

JSON Schema request compatibility: OBSERVED. Strict provider-side enforcement: NOT ESTABLISHED. One response included duplicate quote keys and a tax acronym in numbers; another violated cross-field abstention rules. A schema request does not replace local validation. No provider error or authorization failure occurred.

## Per-attempt results

All inputs are from development split, control labels untouched. Exact IDs, titles, NewsEvents, sanitized content, gateway/status, timing and usage are saved in ignored ml/.scratch/ne04/live/result-*.json.

| # | Development publication | Prompt | Gemma result | Validation | Tokens in/out |
|---|---|---|---|---|---|
| 1 | Inflation expectations rose to 14.2% (563b3068a40f) | extract/1 | unknown / uncertain / insufficient_data; empty lead cited as gap | accepted, excessive abstention | 364 / 66 |
| 2 | OECD forecasts GDP growth 0.6% in 2027 (361e7d41b303) | extract/1 | unknown / uncertain / insufficient_data WITH facts | rejected: inconsistent abstention | 364 / 152 |
| 3 | Same OECD publication | extract/2 | other / forecast / ok; exact title quote, year 2027 | accepted | 489 / 175 |
| 4 | Finance Ministry proposed passive-income tax change (2654dc60cac9), with lead | extract/2 | regulation / proposed / partial; numbers includes НДФЛ | rejected: numeric mention requires a digit | 990 / 127 |
| 5 | Ministry expects nominal wages +35% over four years (de04b54888e7), with lead | extract/2 | other / forecast / ok; exact title quote | accepted; wrong category, missing structured numbers | 522 / 137 |

Accepted does not mean semantically correct. Attempt 1 abstained despite an answerable title. Attempt 5 should be labour_market, and status ok coexists with a reported missing period detail. The 35% fact is preserved in its quote but numbers=[], likewise OECD 0.6% is absent from its numbers array. Both accepted forecast examples preserve forecast modality; they are not represented as observed future outcomes. No invented numerical values or sources were found in retained quotes. This tiny sample does not establish hallucination rates or any spec quality threshold.

Baseline comparison: on OECD, both baseline and extract/2 classify other/forecast. On tax proposal baseline says other/proposed while raw Gemma says regulation/proposed, but the Gemma annotation was rejected. On wages baseline correctly says labour_market/forecast, whereas Gemma says other/forecast. On inflation expectations the actual baseline is inflation/forecast (keyword 'ожида'), while the reference describes an occurred change in expectations; the earlier preflight report incorrectly described the baseline modality as occurred. Gemma initially abstained instead. These differences are observations, not evidence that either system meets quality gates.

## Diagnosis and minimal changes

Replayed attempt 2 offline: Pydantic parsed its shape, evidence validation raised inconsistent abstention. Ranked causes: prompt allowed the model to anchor on absent lead; gateway did not enforce business invariants; local validator was behaving correctly. Added extract/2 prompt clarifying title-only support, attribution of GDP forecasts and the facts/abstention invariant. Preserved extract/1 verbatim, changed prompt path/version; cache key includes prompt and version. Attempt 3 then succeeded on the same development publication. This is one observed repair, not a general improvement measurement.

Replayed attempt 4 offline: numeric mention requires a digit. No validator weakening or extra repair request. Added regression tests for both observed failure shapes; full suite now 39 passed. Extractor transport, evidence contract and budget logic otherwise unchanged. Missing numeric slots, duplicate JSON keys, wrong classification and overconfident completeness require a separate focused follow-up rather than spending more NE-04 requests.

## Accounting, cache, safety

Physical attempts: 5/5. Reported prompt tokens 2729; completion tokens 657; total 3386, including both rejected responses. Price/monetary cost unknown. Success-only extractor telemetry is not the complete token account: the task-local response evidence includes rejected-response usage as well. Attempt latencies were approximately 2.1, 3.2, 2.9, 4.3 and 2.8 seconds including local processing; precise values in ignored records.

Three successful validated events were cached. Replayed both extract/2 successes with a transport that raises on any network call: cache_hit=true, no new request. An uncached sixth input raised budget_exhausted before transport. No old fake cache used as live output; isolated live storage began empty. No new run ID created. Secret scan of task-local evidence and changed tracked artifacts passed without printing the key. Source snapshot and company-profile hashes remain unchanged.

Review: self-review of Spec/Standards/Ponytail this continuation, no new independent reviewers. Public error handling stayed fail-closed. No remaining blocker to reporting the smoke experiment; model-output reliability is a MAJOR limitation for production and is handed to NE-05. Credential loading remains task-local; no automatic .env loading or new service/framework added to production.

Status: GATEWAY SMOKE COMPLETED, MODEL QUALITY NOT VERIFIED, BACKEND INTEGRATION UNVERIFIED. No mass evaluation, DB writes, push, PR or merge.

Next recommended ticket NE-05: improve structured-field/class/modality/completeness reliability using development cases and offline failure replay; investigate strict schema enforcement/duplicate-key policy. Keep control set frozen. Any further paid attempts require a new explicit experiment budget because NE-04's ceiling is exhausted.
