# Discovery evidence — 2026-10-23

Latest NE-06: offline audit completed for all 30 saved NE-05 attempts. No real API calls. Same acceptance before/after: 17/30; 11 accepted with both primary fields correct, six with known primary semantic errors. Eleven evidence refusals and one malformed JSON refusal justified under implemented policy; one missing response remains technically unassessable. Fixed retry-error masking, safe reason diagnostics and numeric schema alignment (structural pass 28→27, no acceptance change). 56 tests and Ruff PASS. See ne06-results.md, ne06-audit.json and proposed fresh evaluation IDs. Prompts, raw evidence, labels, news and profiles unchanged; Back-2 not production-ready.

Latest NE-05: 30 additional attempts completed with fixed 6+6+8+10 plan. Frozen extract/3 improves raw category/modality; control 8/10 and 7/10 raw, but only 5/10 validated and 4/10 accepted-and-correct category/modality. Production default remains extract/2; not ready for unattended enrichment. 47 tests/Ruff pass; sources/profiles/labels unchanged. Known usage 41,425 tokens on 29 responses, one interrupted attempt unknown. No paid budget remains; see ne05-results.md. No push/PR/merge.

Latest continuation: NE-04 live smoke completed after user supplied token in .env. Five primary-gateway HTTP 200 responses, three validated annotations and two fail-closed rejections; reported usage 3386 tokens. extract/2 prompt clarifies title-only support and abstention consistency; both prompt versions preserved. 39 offline tests pass. Model quality and backend integration remain unverified; NE-04 budget exhausted. See ne04-live-results.md, which supersedes earlier missing-key state.

Latest NE-04 state: preflight passed, live stopped before any request because NEWS_EVENTS_API_KEY is unavailable in process/User/Machine environment. Real API attempts remain zero; gateway/schema/model quality UNVERIFIED. See ne04-live-smoke.md and tickets/NE-04.md. Only an existing offline test was strengthened; no extractor/prompt change or new architecture.

Checkout: `C:/folder/Python/alpha_pokemons`; origin: `https://github.com/uselesska/alpha_pokemons.git`.
Initial branch main / origin/main: `2fdf91a919f274b9c02fd77d51c8fd382d2533da`, clean tree.
Local remote-tracking company-profiles branch: `aa82c0c08c597d5a03d6409b7e670bb95b0b4800`; `git rev-list --left-right --count main...origin/codex/company-profiles-v1` returned `0 4`.
Created `codex/ml-news-events-v1` at that profile commit. No fetch performed: remote-tracking refs do not prove current server state. Branch initially tracks the profile branch; do not push implicitly.

PowerShell UTF-8 JSON parsing: 727 news rows, 727 distinct IDs, 505 empty/missing leads; manifest count 727, generated 2026-10-22. All 115 profile rows have distinct company_id and raw REVENUE_COMPANY > 15000000000.

SHA256:
- data/news-snapshot/news.jsonl: `00145A651E81100C52EF819D87F325BCB4F49BA7EB06C62D0C8145F1AECE0C8F`
- ml/company_profiles_v1/results/company_profiles.jsonl: `486072C16E74CAEACE0DC304F953CEC30E099D61A30FAA584770A0374107A792`

Inspected required paths: company profile README/results/integration.py; feature-map README; snapshot news/manifest; Go ingest pipeline/snapshot source and README; migrations 0005/0006; py-ai project/API and schema inventory; internal ai-api.yaml; contracts/schemas README; case.md. Detailed contract validation and tests remain pending.

Findings:
- Go implements normalization and URL/simhash duplicate clustering; no need to reimplement ingest.
- Go ingest README incorrectly says fallback snapshot is absent; actual snapshot code/data exist.
- news_annotations exists in 0006. severity nullable; payload object, facts array, model mandatory; embedding/model must both be null or both present.
- news-enriched.schema.json is planned, absent. Existing internal API is company-specific insight/chat, not NewsEvent extraction.
- ML profiles have a different shape/semantics from Go CompanyProfile; existing adapter requires complete payment edges and explicit RUB-unit evidence. Do not silently substitute profiles.
- py-ai HTTP implementation exposes health; extraction/worker folders are scaffolds. Python requirement is 3.13; pydantic/httpx already declared.
- `python` is absent from PATH; `py.exe` and uv exist. Interpreter availability via launcher and test environment UNVERIFIED.

Skills found as local SKILL.md directories: grill-with-docs, ask-matt, research, domain-modeling, codebase-design, to-spec, to-tickets, tdd, implement, code-review, diagnosing-bugs, improve-codebase-architecture, retro, grilling, writing-for-agents; Ponytail installed via plugin. Presence is not proof of each skill's runtime dependencies. Read this turn: Ponytail, grill-with-docs, grilling, domain-modeling, writing-for-agents and wayfinder. No Skill invocation tool exists here; procedures are followed from files. Wayfinder maps decision tickets, not code; not applied. Later-stage skills are deferred until their stage.

No production implementation, tests, live requests, commits, pushes or integration verification performed.

G2 update: user accepted annotation per publication with existing Go clusters and agent-authored evaluation labels with self-review. Proposed specification, adapted workflow and risk self-review saved locally. Awaiting specification approval before G3. `py --list-paths` returned `No installed Pythons found!`; uv is present, but interpreter provisioning remains necessary before Python tests. `git diff --check` returned success; new documentation is untracked, so this is not evidence of linting its contents. No runtime tests were attempted.

G3/G4 update (supersedes earlier gate/environment state): user approved specification. Local Python 3.13.15 installed inside ml/.scratch, standalone implementation complete, 37 tests pass, Ruff and compileall pass. Snapshot parsing and five-record offline CLI verified; real model calls zero. Reference labels and baseline report saved with author/self-review provenance. Independent Spec/Standards reviews completed and findings corrected. Backend integration and real model-quality gates remain UNVERIFIED. See verification.md for commands and status distinctions.
