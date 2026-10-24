# Alignment with the existing PostgreSQL work

Reviewed local `postgres` commit `c958a1e` read-only. Its Go full-text parser,
PostgreSQL migrations and Python queue worker remain on that branch. ML-04.4
changes stay in `ml-04-3-semantic-feed` and inside `ml/`, as the supplied task
requires. No automatic branch merge or team-service rewrite was performed.

The existing architecture is compatible in purpose: Go owns authentication,
company/role access, collection and persistence; ML supplies evidence-based
applicability and role presentation. The experimental Inspector demonstrates
ML behavior; it is not the public `/feed` API or an authenticated customer UI.

| Boundary | Existing implementation | What integration must preserve |
|---|---|---|
| News input | PostgreSQL `news_input_versions`, `news-fulltext/1`, title + full body | Frozen ML NewsSnapshot still uses title/lead. Do not truncate body into lead and claim full-text support. A new extractor input/chunk evidence version is required. |
| Company | Immutable `company_profile_versions` with declared schema/hash | ML uses the verified company_profiles_v1 shape. A Go profile is not implicitly equivalent. Check schema and company identity before creating context. |
| Matching | ML shared semantic applicability, versioned overlays | Company/event/profile versions determine applicability. Changing role must not turn no_match into direct. Keep raw/validated/reviewed provenance separately. |
| Role | Worker jobs include role; SQL supports owner,ceo,cfo,chief_accountant,treasurer | Those roles map directly to ML presentation/ContextV2. Experimental operations role is feed-only and cannot be enqueued in current SQL or silently mapped to another Analyst role. |
| Queue | recommendation_jobs: lease, retry limit, immutable inputs | The worker's external ML_PROCESSOR callable still needs an explicit adapter. It must honor deadline/cancellation and share Gateway spending coordination. Do not launch the research Inspector as the worker. |
| Candidate | insight-candidate/2 requires original-news quotes from title/body and review_required | An experimental planning card is not this production candidate schema. Verify any conversion and source offsets; never synthesize impact/confidence or publish automatically. |
| Output | insight_candidates separated from published insights | AI-assisted reviewed drafts remain pending review. Production publication and frontend wiring are separate work. |

The queue may store role-specific results while the ML applicability layer reuses
one role-neutral decision. A later adapter can cache semantic matching by immutable
news/profile/pipeline versions and compose explanations by role; this change does
not add a second queue or another database.

The local parser CSV contains 224 full-text rows but has zero exact URL matches
with the frozen 727-source snapshot. It cannot safely enrich these exact cases
offline. Fetching a matching original article must create a new version with URL,
retrieval time, text hash and exact quotes, without changing frozen evaluation.

Before connecting the worker: agree on full-text extraction and profile schemas,
add and test one explicit ML_PROCESSOR adapter, preserve original-news evidence,
connect budget coordination and cancellation, then verify PostgreSQL → ML →
candidate with a real full-text fixture. Until then the Go/PostgreSQL work and
the ML experiment are tested components, not an integrated production pipeline.
