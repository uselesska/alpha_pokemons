# Semantic validation v2: offline recovery evidence

`semantic-validation/2` is an opt-in, versioned overlay. The original semantic
prompt, schema, validator, cache, paid responses and frozen benchmark reports
remain unchanged. `revalidate_trace(trace)` verifies original request identity,
raw-response fingerprint and the frozen result before returning a separate
`result/error`, proof, classification, change reasons and provenance. It never
writes the trace or dispatches a model request.

## Diagnosis and change

Saved development P04/P06/P10/P18/P22 cite a Russian MROT forecast/announcement,
a strictly positive workforce gradation and registered Moscow/St Petersburg.
The frozen guard refuses every accepted model result with any
`unsupported_premises`. In these cases the listed unknowns concern enactment,
affected pay distribution and materiality. Those ordinary unknowns do not negate
a narrow employer planning channel. They also do not prove actual payroll impact.

V2 retains all successful v1 decisions exactly, including unrelated channels.
For a failed accepted output it first repeats the frozen identity, evidence,
inactive-product, event-status, modality and conditionality checks after removing
only the blanket unsupported-premise test in a temporary copy. Recovery requires:

- The same cited Event fact explicitly mentions Russian MROT and a prospective
  increase/level; negation/cancellation/refutation is rejected.
- Cited workforce range `16-100`, `101-250` or `Более 251` and a cited reviewed
  Russian registration value. `Менее 15` includes zero and is insufficient.
- `supported_conditional`, never a newly created direct/realized effect.
- Every unsupported premise exactly matches the reviewed development registry.
  Unknown phrasing or a new principal premise fails closed.

The recovered card uses a minimal deterministic planning bridge. It discards the
model narrative's invented labour intensity, typical low-paid professions,
wage-floor binding and material cost assertions. It retains every raw unsupported
premise in **both** conditions and missing evidence, preserves original modality,
and adds current-headcount, legal applicability and unmeasured-impact caveats.
It narrows cited profile fields to workforce and registered jurisdiction.

P08 remains blocked: announcing publication of the CBR discussion summary gives no
observed rate decision or substantive rate signal. A leasing flag cannot create
the missing event-side economic premise. Conditional phrasing cannot repair it.

## Real saved replay

| Development24 observation | Low v1 | Low v2 | High v1 | High v2 |
|---|---:|---:|---:|---:|
| Saved traces | 24 | 24 | 24 | 24 |
| Validated decisions | 16 | 21 | 18 | 23 |
| Supported conditional planning cards | 0 | 5 | 0 | 5 |

Only P04/P06/P10/P18/P22 change. P08 remains unavailable in both modes. The two
additional low reference-ID errors remain unavailable. These five pairs concern
**one economic topic**, not five new economic categories.

| Case | Company | News/Event |
|---|---|---|
| P04 | U_102920 | vedomosti_economics_c2b3109dc4bd |
| P06 | U_332105 | vedomosti_economics_3df4d6cbe7d2 |
| P10 | U_102920 | vedomosti_economics_3df4d6cbe7d2 |
| P18 | U_209525 | lenta_economics_c488525b324c |
| P22 | U_107248 | lenta_economics_c488525b324c |
| P08, still blocked | U_3263 | cbr_events_215d3dba6fb0 |

`reports/validation-v2-comparison.json` contains all 48 original cache keys,
source-file SHA256, context/raw fingerprints, old/new decisions and overlays.
Each overlay contains validator-code SHA256 and reviewed-registry fingerprint.
`validation-v2-fixtures.json` preserves 12 exact development contexts/raw responses
(the six cases in both modes), with source hashes. No new provider calls occurred.
The holdout is deliberately excluded from this development comparison; the
separate evaluator may replay its already saved responses as a post-hoc diagnostic.

Run from repository root using the current Mac environment:

```sh
ml/.scratch/macos-venv/bin/python -m pytest --import-mode=importlib ml/semantic_feed_v1/test_semantic_validation_v2.py ml/semantic_feed_v1/test_semantic.py -q
ml/.scratch/macos-venv/bin/python -m ml.semantic_feed_v1.replay_validation_v2 --output ml/.scratch/validation-v2-replay.json
```

The replay CLI creates a **new** output exclusively; it refuses to replace one.
Verification: 58 tests passed (34 new, 24 frozen semantic tests), Ruff passed.
Tests include real recovery/refusal, negative mutations, preserved modality,
missing/zero-inclusive workforce, foreign/missing jurisdiction, unknown principal
premise, inactive product, forged references/identity, unchanged v1 success,
corrupted cache identity and reproducible no-mutation replay.

## Limits and self-review

This is a deliberately narrow reviewed recovery rule, not a universal semantic
classifier. New premise wording and unreviewed jurisdictions require review;
false rejections therefore remain possible. The registry is derived from these
observed development outputs: their recovery is **regression evidence**, not an
independent quality evaluation. All judgments remain AI-assisted, pending human
review. No precision/recall, production approval or actual financial effect is
claimed. Historical registered geography and workforce are not current operating
exposure; source input is title/lead, not a full article.

Spec self-review: separates supported principal employer/event relationship from
ordinary realization unknowns; preserves frozen evidence; verifies real responses;
blocks the observed false acceptance P08 and arbitrary new premises. Standards
self-review: explicit versions, immutable replay, no secrets/provider dispatch,
fingerprints and real regression fixtures. Ponytail/YAGNI self-review: reuses the
existing Decision and frozen guard, adds no model, service, dependency or cascade.
Root review identified a first implementation that would reject unrelated v1
successes; corrected before freezing and covered by a regression. These are
implementation/self-review statements, not independent human labels.
