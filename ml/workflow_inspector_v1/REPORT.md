# ML-04 - actual end-to-end results

## A. Git

Branch ml-04-visual-pipeline-demo, baseline 929977000895753affef7bce6e123bbc3e1c5c1e (ML-03.6). Final local HEAD: git rev-parse HEAD. Earlier ML-03.7/03.8 branches preserved; no Claim Verifier/Critic8 imported. Existing untracked ml/runtime_v1 untouched. No push, PR or merge.

Added standalone ml/workflow_inspector_v1. Two narrow stable-module changes: extracted the unchanged extract/2 request builder to reuse without retries; shared Live saves the full raw_api_response. Analyst7, Full ContextV2, Draft2, Gate4 and Critic7 contracts/prompts remain unchanged.

## B. Implementation map

| Block | Existing implementation | Demo addition / limitation |
|---|---|---|
| Raw / Intelligence / Profile | company_profiles_v1, 115 validated profiles | Provenance browser; intelligence precomputed |
| Sources / filter | snapshot 727, news_events contracts | Ten-item selection; exact title/URL dedup |
| Event / Features | extractor.request extract/2, pipeline.assemble; Local baseline | Sequential Live, validation, raw failures, stable IDs |
| Candidate / Matching | matching.rank | All cheap pairs; fused decisions, not two independent algorithms |
| Ranking | Existing matcher score | Deterministic news/event ID tie-break |
| Role | Role in Analyst Context | Separate role feed ranking unavailable |
| Feed | No separate existing composer | Group by news_id; base cards survive failed analysis |
| Context / Analyst / Gate / Critic | business_analysis engine + upgrade_context | Exact replay or opt-in GLM low Live |
| Trace / UI | stdlib HTTP + existing inspector helpers | 17-stage graph, inspector, lineage, export |

Actual full route works; unavailable algorithms are explicitly marked.

## C. Run

Windows commands and interface instructions: [README.md](README.md). http://127.0.0.1:8765; loopback only.

## D. Actual ten-news run

Curated real snapshot selection, not a representative random evaluation. A: 35a69f9396c6459cb1a9e7538c52cdbe, U_1595/cfo. B: 2fe81ae577df42d9b76f182180a5fca0, U_10529/cfo; locally recomposed SAME Live events, then NEW real Analyst/Critic calls.

| Stage | A | B |
|---|---:|---:|
| Input news | 10 | same 10 |
| Duplicates / retained | 0 / 10 | inherited |
| New extraction calls | 10 | 0 |
| Valid events / extraction failures | 5 / 5 | same 5 / 5 |
| Event x company pairs | 575 | same 575 |
| Accepted / rejected pairs | 201 / 374 | same 201 / 374 |
| Unique matched companies | 115 | 115 |
| Selected-company pairs / cards | 2 / 2 | 2 / 2 |
| Analyst cases | 1 | 1 |
| Accept / revise / refusal | 0 / 1 / 0 | 1 / 0 / 0 |
| Real Critic calls | 0 (Gate stopped) | 1 |

All real titles, news IDs, raw source text and outcomes are in the portable trace and UI. Summary of all ten:

| News ID | Topic | Extraction outcome |
|---|---|---|
| lenta_economics_a0faa2e36a60 | Business no longer expects key-rate cut | key_rate / opinion; feed card |
| lenta_economics_0e70e42511ad | Missing documents for diesel exports to USA | other / uncertain; zero matches |
| prime_a561f7468df2 | US unemployment claims 200k | other / uncertain; zero matches |
| lenta_economics_70e6a0eb9dc6 | Sanctioned developer changes CEO | other / uncertain; zero matches |
| vedomosti_economics_e6c476a30ba2 | Zabotkin on higher wages | labour_market / opinion; feed card |
| cbr_events_a0fd0cd21dd1 | Crypto register | insufficient_data missing mandatory information_gaps |
| vedomosti_economics_de04b54888e7 | Nominal wages forecast +35% over four years | extra_forbidden facts.0/1.quote_entities |
| finmarket_fa951d971e29 | Wage arrears returned | mention absent from quote |
| vedomosti_economics_977c79c1df95 | Aksakov on interest in key rate | quote absent from input |
| vedomosti_economics_7a560da11503 | Marketplace tax control | mention absent from quote |

Detailed failed-response validation was reconstructed offline from original raw with the unchanged validator. diagnostics.validation_replay explicitly identifies posthoc revalidation, not historical telemetry.

U_1595 cards: key rate score40 rank1 (LOA+LEA); wages score30 rank2 (workers+ZPP). U_10529: wages score30 rank1 (workers101-250+ZPP); key rate score20 rank2 (LEA). All 115 matched company IDs and 575 pair decisions are inspectable in Pairs and exported trace.

TOTAL: 13 NEW physical calls (10 extract, 2 Analyst, 1 Critic), 20,299 tokens, provider usage.cost sum 0.41037095952983 (Gateway units; no RUB/USD assumption), cumulative model latency 59.59s. Latest GET /key/info remaining 485.6853901121047. No request-count ceiling, sequential, no retries. Initial isolated preflight b61c9c4be67e4757ad15a8eebba5e6bf had no network and made ZERO inference calls; a separate new Live run followed enabling server network. No failed call relabelled successful.

Attempt IDs, fingerprints, versions: [demo-summary.json](fixtures/demo-summary.json). Portable gzip retains requests/responses, models, usage, failures and source metadata. Do not sum model_usage across parent/child traces: inherited extraction would be counted twice.

## E. Full real example

News lenta_economics_a0faa2e36a60 (Russian business no longer expects key-rate cut) -> real Gemma partial/opinion, exact title quotation -> event:lenta_economics_a0faa2e36a60:8b5010b55801.

U_10529 -> pair:event:lenta_economics_a0faa2e36a60:8b5010b55801:U_10529 -> score20 -> rank2 -> base card. Feature profile:U_10529:raw.CL_PRODUCT_LEA_MARK=1.0; df_Uid_data_hack.csv row2703 column CL_PRODUCT_LEA_MARK; sha256 cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983.

Full ContextV2 fingerprint 052809f26e6ded7e45cd4867ae7465473a0de1641c26d1d6f5c027435d83f89b, CFO -> real GLM Analyst7 low substantive_analysis -> Gate4 no findings -> real Critic7 no findings -> accept_for_review. Analysis b71b19bf248041569ee56757007cb3ee. Raw Draft mechanism relates the leasing product flag to the possibility of persistent high leasing funding costs if rate cuts are not expected. Exact original Russian prose and evidence IDs retained in trace; no publication.

Negative analysis U_1595: Analyst put numerical product flag 1.0 in mechanism.0/1; Gate4 numeric_inference, Critic skipped. Base card retained. Negative matching: matcher returned [] and exposes no detailed cause; UI honestly says reason unavailable. Acceptance criterion 8 is therefore limited by the existing matcher rather than supplied fabricated explanations.

## F. Verification and limitations

Combined stable business_analysis/matching/integration/news + inspector pytest: 179 passed. Profiles separately: 7 passed. Latest inspector suite after final fixes: 20 passed. Ruff, JS syntax and git diff --check passed. Real browser flow exercised Live ten -> cards -> real Gate stop -> company switch -> real Analyst/Gate/Critic accept; recorded positive/negative views and lineage inspected.

Spec and Standards reviews used two agents; this is agent review, not independent human economic evaluation. Fixed stale fingerprint/version mutation, stale green downstream statuses, missing lock-parent directory on fresh checkout. YAGNI self-review retained existing helpers/engine, stdlib server, no build/framework/dependency. Edge counts and inherited-stage statuses corrected. Regression tests cover these changes and portable exact offline replay.

Limits: no role-specific feed ranking; heuristic matcher does not prove economic causality; exact dedup only; extract/2 yields at most one event per call (adapter/tests support0..N); intelligence precomputed; detailed negative matcher reasons absent; 5/10 extraction failures; accept_for_review is neither economic truth certification nor publication. This is an end-to-end inspection demo, not a production-ready ML system.

## G. Next priorities

1. Improve extraction schema/quotation reliability against fixed failure-rich evaluation; no silent repair.
2. Add explicit negative matching reasons and evaluate economic feature relevance on labelled pairs.
3. Define and measure role/priority ranking and semantic dedup while keeping base feed independent.

## H. UI

Three columns: flow graph, feed/data, evidence inspector. [Actual screenshot](screenshots/live-feed.jpg). Counts come from trace; inherited stages are replayed with recorded_status retained. Header exports the trace.

## Follow-up: selectable news count

The UI now accepts 1..snapshot-size news (currently 727), default ten. Demo selection starts with the original curated ten, then remaining snapshot IDs; seeded sampling uses the requested size. Manual selection no longer caps at ten. POST size remains bounded at 128 KiB to accommodate all snapshot IDs. Existing recorded runs remain valid.

Browser testing exposed a Windows read/atomic-replace race that left progress stuck. Storage reads and writes now share a lock; concurrent read/update regression added. Latest inspector suite: 22 passed; Ruff, JS syntax and diff checks passed. Count selection tests cover 1, 25 and all 727, invalid counts and unchanged default selection. Full browser check uses Local 25 without new model calls.
