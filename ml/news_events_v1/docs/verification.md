# Verification — 2026-10-23

NE-06 latest: 56 tests PASS, Ruff check/format PASS; generated extraction.schema.json equals Pydantic source and numbers pattern reflects existing digit invariant. Actual saved bodies replayed through fixed Git baseline 3d7a2c3 and current public Extractor seams using MockTransport only, with unchanged facts for 17 accepted events. Evidence acceptance 17/30 before and after; correct-primary-field acceptance 11/30. No live calls, no original ledger resets, no Gemma-quality claim. Source/profile/label/prompt hashes preserved; original NE-05 artifacts read-only, current artifact fingerprints saved for future comparison; secret scan PASS. Details and per-attempt root ownership in ne06-results.md. Original transport subtype and completion finish_reason remain unlogged/unknown, not reconstructed.

NE-05 latest: 47 tests PASS, Ruff check/format PASS. Fixed separate 30-attempt experiment limiter tested before first live call and rechecked after attempt 30: 31st reservation refused offline, no network. Production five-attempt cap unchanged. 29 HTTP 200 responses, one interruption counted/not repeated; 35,787 prompt + 5,638 completion = 41,425 reported tokens, plus unknown usage for interrupted dispatch. Frozen control prompt digest in ne05-control-freeze.json; current source/label/profile hashes match prior evidence. Secret scan of experiment artifacts and changed ML source/docs PASS (actual key never printed). Complete 30-row table and semantic/proxy metric distinctions in ne05-results.md. No model-quality/Back-2 release PASS; 5/10 accepted control annotations. No control tuning after freeze.

NE-04 live continuation: five real primary-gateway HTTP 200 responses with JSON Schema request; three locally validated, two rejected by evidence/invariant checks. Prompt extract/2 fixed one observed title-only forecast response after offline replay; no broad quality claim. Post-change 39 tests and Ruff pass. Cache replay and exhausted-budget block checked with a transport forbidding network. Total usage including rejected responses: 2729 prompt + 657 completion = 3386 tokens; money unknown. See ne04-live-results.md. Earlier missing-key notes below are historical. Backend/model-quality gates still UNVERIFIED.

NE-04 update: offline preflight rerun PASS (37 tests, Ruff check/format). Exact outbound JSON Schema envelope now explicitly asserted in fake-HTTP test. Live UNVERIFIED: NEWS_EVENTS_API_KEY absent from process/User/Machine; 0 physical attempts, 0 real results. See ne04-live-smoke.md. This update does not supersede earlier offline evidence with a live PASS.

Environment: CPython 3.13.15, local ml/.scratch/venv, resolved package versions in requirements-tested.txt. Initial sandbox download failed due to network restrictions; authorized escalated installation succeeded entirely inside ml/.scratch. No global Python configuration changed.

Executed from checkout root:

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest ml/news_events_v1/tests -q
ml/.scratch/venv/Scripts/ruff.exe check ml/news_events_v1
ml/.scratch/venv/Scripts/ruff.exe format --check ml/news_events_v1
ml/.scratch/venv/Scripts/python.exe -m compileall -q ml/news_events_v1
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 inspect data/news-snapshot/news.jsonl
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 run data/news-snapshot/news.jsonl ml/.scratch/verified-offline.jsonl --limit 5
ml/.scratch/venv/Scripts/python.exe -m ml.news_events_v1 evaluate ml/.scratch/verified-evaluation.json
```

Results: pytest 37 passed; Ruff check and format PASS (24 Python files); compileall PASS; inspect 727 valid records / 0 duplicate IDs / 505 empty leads; offline CLI wrote five annotation records; evaluation reproduced final report. Output paths already exist after this run: choose new paths for repetition. Two red→green module-import failures and regression failures were observed before corresponding implementations/fixes; not every test was developed in a separate red→green cycle.

Final labels SHA256: 1e34edf42d416e41ca7d99107863e4c9ce7447fddb08343e0b5d405bddbdcb3f. A test reproduces the labels byte-for-byte from the snapshot and frozen author decisions. Baseline category accuracy 22/40 (55%); assertion status 17/40 (42.5%); control category accuracy 8/15 (53.3%). These do not meet the model-quality goals and are explicitly a comparison baseline. No claim of Gemma PASS.

Input SHA256 rechecked unchanged:
- news.jsonl: 00145A651E81100C52EF819D87F325BCB4F49BA7EB06C62D0C8145F1AECE0C8F
- company_profiles.jsonl: 486072C16E74CAEACE0DC304F953CEC30E099D61A30FAA584770A0374107A792

Independent read-only Spec and Standards reviewers found issues, which were corrected and rechecked by those reviewers. They did not independently execute tests. See review-ledger.md for scope and resolutions.

IMPLEMENTED: standalone pipeline/CLI, baseline, model client, strict contracts/evidence, adapter, cache/attempt controls, evaluation and handoff.
VERIFIED: offline behavioral suite, snapshot parsing, CLI, formatting, fixed input hashes.
READY TO MERGE: offline ML artifact only, subject to team acceptance of the documented limitations; not a deployed feature or a model-quality release.
MERGED & INTEGRATED: NO. PostgreSQL/queue/service integration UNVERIFIED; real gateway schema capability/token accounting and model quality UNVERIFIED. Real LLM calls: zero. No push/PR/merge.

No team-service tests were run because team implementation was unchanged. Existing profile calculation tests were not rerun; output hashes confirm the supplied artifacts were preserved.
