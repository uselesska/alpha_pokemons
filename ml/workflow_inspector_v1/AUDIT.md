# ML-04: audit before interface implementation

Base: 929977000895753affef7bce6e123bbc3e1c5c1e. Engine/contracts/evidence are
identical to ML-03.8 HEAD; experiments only added opt-in modules. ML-03.7 and
ML-03.8 branches retained. Untracked ml/runtime_v1/ excluded from work.

| Block | Existing implementation | Works | Missing / demo decision |
|---|---|---|---|
| CompanyProfile | company_profiles_v1.contracts.validate, matching.load_profiles | 115 validated profiles, raw/derived/provenance | No company names in dataset; show IDs, unknowns remain unknown. Raw-to-profile intelligence is precomputed, not rerun during each feed request. |
| News processing | news_events_v1.pipeline.read_snapshot | 727 validated rows, repeated-ID handling | No local semantic dedup; add explicit exact-title/URL baseline, retain rejection lineage. |
| NewsEvent | pipeline.baseline, assemble; extractor.Extractor extract/2 | Local keyword baseline and recorded LLM output | Contract currently returns one extraction per call; orchestration accepts a list (0..N), UI reports actual cardinality. No fake multi-event extraction. |
| EventFeatures | pipeline.assemble | Quote-backed gazetteer tags | Limited vocabulary; not comprehensive semantic features. |
| Candidate Generation | matching.rank | Cheap rules over profiles/events | Fused with matching; no independent candidate generator. Expose actual accepted/rejected pairs, unavailable rejection reason stays unavailable. |
| Economic Matching | matching.rank, checked | Feature weights, source validation, rationale | Heuristic thematic link, not independently verified economic causality. Preserve weak country-only matches and show limits. |
| Ranking | matching.rank | Sum weights capped at 100, deterministic tie-break | No distinct priority/recency model; preserve existing score, version demo grouping/order. |
| Role Personalization | business_analysis_v1.engine.request + ContextV2.role | Analyst supports owner/ceo/cfo/treasurer/chief_accountant | Feed rank is role-neutral; make explicit. |
| Feed Composition | no standalone ML feed composer | Candidate objects available | Add thin grouping by news ID for selected company; multiple events retained. Base news cards independent of analysis. |
| Analyst/Gate/Critic | engine.build_context, evidence.upgrade_context, engine.run/verify/request | Analyst7, Full Context, Draft2, Gate4, Critic7 | Explicit model z-ai/glm-5.3-flash, low. Never import Claim Verifier, Critic8 or Event Premise. |
| Replay | saved research traces and integration fixtures | 21 exact baseline context matches in audit | Reuse only exact context/request/schema versions; do not relabel experimental prompts as baseline. |
| Frontend | services/web mock cabinet; local inspector branch 3b755a9 | Existing standalone inspector has safe rendering and raw-event inspection | Reuse inspector helpers and buildless frontend patterns. Team cabinet requires unrelated backend; do not modify it. Extend standalone inspector into graph/batch/company feed UI. |

Chosen path: reuse standalone Inspector source loading/cleaning/evidence parsing,
Python ML functions, and stdlib loopback HTTP server. Add serializable run trace,
graph, grouped feed, exact replay, explicit guarded Live adapter and analysis action.
No new dependency, production auth, DB, team Backend or hosted publishing.

Saved H24 Full Context matches current baseline construction for U_1595/cfo;
recorded Analyst7 -> Gate4 -> Critic7 result is accept_for_review. This is an
available diagnostic demo, not independent proof of economic correctness.
