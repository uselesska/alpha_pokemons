# ML-04.4 — role-aware experimental feed and Inspector

This is an AI-assisted research presentation, not a production Insight feed or
independent human evaluation. Existing semantic/1 raw responses, original runs and
historical reports remain unchanged. No live calls were used to implement or
replay this component.

## What changed

`personalized.py` composes a feed from an explicitly selected decision layer:

- `raw`: original schema-valid model response, **never supported relevance**;
- `validated-v1`: original deterministic validation, no reviewed substitution;
- `validated-v2`: a separately computed `semantic-validation/2` overlay;
- `reviewed`: an explicitly selected AI-assisted reviewed overlay.

All layers verify the immutable trace identity/cache key, raw response hash and
context binding. Reviewed overlays must match both the cache key and pair ID.
An integrity failure yields verification unavailable, without model fallback.
The Inspector's previous stored `run.feed` is available in the technical trace and
labeled legacy; it is never silently substituted for the selected layer.

Every selected layer shows three separate sections: supported relevance, for
investigation, and rejected/unavailable. Unreviewed discoveries remain unavailable;
they are not counted as model rejections. Each supported card carries source/date,
category, quoted facts, company evidence, conditional economic bridge, realization
conditions, missing evidence, role questions and a full trace. Alfa-Bank's position
is explicitly unavailable: this route has no verified bank excerpts and does not
invent them.

CEO, CFO, treasurer, owner and chief accountant share identical applicability.
Only editorial reading order and management questions change. Priority is not an
impact score, confidence or probability. `labour_market` is explicitly recognized
for CEO/CFO/accounting/operations. Operations is an **experimental feed-only** role:
it is not added to backend SQL or the existing Analyst role contract. Its Analyst
context is explicitly unavailable rather than silently mapped to a different role.
A separate semantic role control avoids passing it into older pipeline actions.

Cards are interleaved by economic category, but publications are never merged.
Two MROT publications count as two source cards and one economic topic, not two
independent economic opportunities. This changes presentation only; it does not
manufacture thematic diversity.

## Real offline replay

From the repository root, using a working local Python environment:

```sh
python -m ml.semantic_feed_v1.personalized_replay
python -m ml.workflow_inspector_v1 --port 8873
```

Open `http://127.0.0.1:8873`. Select the saved semantic run below, open it, choose
**Validator v2**, then compare CEO/CFO/treasurer/operations and the original/raw/
reviewed layers. Opening, selecting and exporting do not dispatch inference.
No Gateway key is required for these offline actions. Avoid the separate explicit
Live button when demonstrating replay.

The materializer uses **development-high only**, with all 24 exact cache entries.
It does not use the separately saved holdout for this feed demonstration. Eleven
frozen negative examples did not originate from Discovery; they are retained with
`selection_origin=frozen_development_negative_stratum_not_discovery_hit` and the
original Discovery count remains unchanged. They are never relabeled as positive
discovery hits. The local generated report is
`ml/.scratch/ml044/personalized-feed-replay.json`. It creates new run IDs on each
invocation while preserving the old runs and raw cache. Re-running materialization
creates baseline replay runs; separately attached Analyst diagnostics remain in
Inspector history and are not automatically copied to the new replay runs.

Control companies (the remaining unavailable cards mostly lack any model review):

| Company | Supported v2 | Research | Rejected/unavailable | Current local run |
|---|---:|---:|---:|---|
| U_27148 | 0 | 1 | 91 | 5c558734880340dab98d16beae345248 |
| U_19717 | 0 | 1 | 75 | 3e056aecdc99468bb9c79a1bf90df39c |
| U_111822 | 0 | 0 | 24 | dbe03fde0a5941a4a574f5e06b0e6bb0 |

Their supported feeds honestly remain empty. Generic research or industry overlap
is not promoted to an accepted company impact.

Recovered v2-supported cases (all conditional and pending human review):

| Company | News ID | Topic | Current local run |
|---|---|---|---|
| U_102920 | vedomosti_economics_3df4d6cbe7d2 | labour_market | 37706a631b3c413e91de661df4b1aae9 |
| U_102920 | vedomosti_economics_c2b3109dc4bd | labour_market | 37706a631b3c413e91de661df4b1aae9 |
| U_107248 | lenta_economics_c488525b324c | labour_market | be21bf757eed45a6804c41cd20bba8b9 |
| U_209525 | lenta_economics_c488525b324c | labour_market | 25681173d0204537a96fc9a665328295 |
| U_332105 | vedomosti_economics_3df4d6cbe7d2 | labour_market | c64abadd1bec4c0c8c8cde8cd3bd7f5a |

Examples concern [the future MROT level](https://www.vedomosti.ru/economics/news/2026/10/05/1234325-mrot-dostignet),
[the announced 2027 level](https://www.vedomosti.ru/economics/news/2026/10/16/1237704-mrot-sostavit),
and [reported timing](https://lenta.ru/news/2026/10/16/v-rossii-nazvali-sroki-povysheniya-mrot-do-35-tysyach-rubley/).
These links are the saved snapshot provenance, not a claim that the current live
pages were re-fetched. Positive workforce bands and a reviewed Russian registration
region support an employer planning channel. Low-paid employees, enactment,
applicability, actual payroll effect and magnitude remain unknown. Five cards are
**one topic**; current evidence does not support a claim of diverse economic impact.

## Reuse of Business Analysis

`analyst_context()` adapts selected validated semantic evidence to the existing
`evidence-context/2`: exact quoted news facts with original modality, actual company
features/provenance, the chosen bridge as a hypothesis, all conditions/unknowns as
identified gaps, and a role. Bank evidence stays empty.

`run_analyst(trace, role=..., complete=..., version=...)` uses the existing
Analyst / Gate / Critic via an explicitly injected completion callback. There is
no default provider, paid fallback, retry, new claim-verifier cascade or publishing.
Raw decisions, unresolved principal premises, missing evidence references and
mismatched identities cannot enter it. Model generation settings can be explicitly
supplied by a controlled experiment; the default existing engine behavior remains.

Deterministic feed cards and management questions have `business_analysis.status`
`not_generated`. They are not presented as completed LLM business insights.
A separately obtained real trace can be attached to a **new** Inspector run using
`attach_analysis(run, pair_id=..., role=..., analysis=..., version=...)`, followed by
`SemanticService.save`. Attachment checks the exact selected-layer context and
fingerprint, recomputes the existing gate, requires a substantive draft and saved
Critic `accept_for_review`, and requires `published=false`. Original Analyst and
Critic response JSON must equal the exposed draft/review. Recorded requests are
reconstructed against actual context, draft, model and generation settings. The
resulting accepted-for-review card is `model_draft_pending_human_review`; it is still
not a production Insight. An old Analyst response cannot be reused for a different
role or updated semantic context.

A validly blocked real attempt can also be attached as `blocked_by_gate`, with
recomputed findings only. It exposes no accepted draft or model narrative in the
card; the original response is available separately in technical trace. Recorded
findings must exactly match current Gate findings, status must be `revise`, and no
Critic dispatch/review can be claimed for a Gate-blocked attempt.

Root's controlled experiment obtained three new real CFO Analyst responses for
U_102920 / U_107248 / U_209525. All were substantive drafts, all failed Gate4 with
three findings each (`numeric_inference` twice and `missing_personalization`), and
Critic was not dispatched. No model business insight passed the full pipeline.
They were attached to the new run IDs in the table above, preserving the original
replay runs and original paid files. Select CFO to see `blocked_by_gate`; other
roles correctly remain `not_generated`. The main ML044 report records attempt
IDs, model, usage, budget checks and any economic interpretation; these diagnostic
cards do not hide the negative result.

## Local Inspector route

`GET /api/semantic/feed?run_id=<saved-id>&role=cfo&version=validated-v2`

The route is local Inspector functionality only, not a team frontend/backend API.
It is read-only, loopback-restricted, and returns version, role, separated tiers,
counts, topic groups and an applicability fingerprint invariant across roles.
Asynchronous UI responses are bound to run, role, layer and request sequence; an
older response cannot replace a newer selection or show a different company's cards.

## Checks and review

36 focused offline tests pass, including actual saved P04 raw/v1/v2 replay,
identity/hash/context tampering in every layer, cross-pair reviewed overlay refusal,
role invariance, explicit operations limitations, old-gate rejection of invented
financial facts, blocked-trace display, original Analyst/Critic request/response
binding, read-only local HTTP and a Node asynchronous-response regression.
Ruff and JavaScript syntax checks pass. Full-suite verification is recorded by the
root integration report.

- Spec: original evidence/raw/reviewed layers remain separate; conditionality and
  bank-source absence survive to cards; empty controls remain visible.
- Standards: explicit layer validation, exact context fingerprints, pure composition,
  no secret/provider exception text in API responses, deterministic offline replay.
- Ponytail/YAGNI: reuse existing Inspector and Analyst/Gate/Critic, no database,
  orchestration platform, additional LLM cascade or team-service contract change.

This component review is implementer self-review plus root/validator static
feedback, not independent economic labeling. Coverage, source-context limitations,
AI-assisted economics and the one-topic concentration remain material limitations.
