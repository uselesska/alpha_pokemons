# Independent Event Corpus worker

This implements the missing path on top of `ml-night-event-corpus@c2f0336` and
`main@bd9d74f`. It does not replace the running application or mount its mutable ML
state. It imports no company/profile/business-analysis modules.

## Runtime

Separate Compose project `radar-night-corpus`, existing external network `radar-net`,
existing PostgreSQL, target database **only `radar_ml_dev`**. Two bounded containers:
existing Go parser collects sources; Python worker reads immutable
`public.news_input_versions` and writes only the additive `night_event_corpus` schema.
Two new non-superuser DB roles isolate read-only extraction and news intake. Activation
checks that neither role has any production-table privileges, backs up the dev DB,
validates the backup archive, and never switches the production checkout.

Feature flag `NIGHT_ENABLED=0` by default. Deployment settings explicitly enable it.
Commands: `python -m ml.night_event_corpus.worker migrate|once|continuous|status|health|events`.
`NIGHT_STOP_AT` is a required timezone-aware **fixed deadline**, not recalculated on
restart. At the deadline the worker's wall-clock alarm interrupts ongoing I/O and
prevents further dispatch. A server-side systemd timer also stops both containers.
The collector checks its fixed deadline each cycle and bounds each parser invocation.
Disconnecting a submitted HTTP request cannot guarantee the provider cancels its work.

`control.sh status`, `logs`, `events`, `stop` operate only on the new Compose project.
Stopping preserves all inputs, requests and events; no destructive down migration or
automatic database restore. `001.up.sql` is additive and idempotent. A rollback means
stop the two new containers, retain the schema/backup and inspect before any restore.
An operator may archive/drop the new schema only after explicitly authorizing data loss.
Never restore the entire test database automatically, and never restore into production.

## Stages and durability

Quality + fast routing preserve the branch's v2 policy (including 200-character and
unknown-date holds) because the user deferred changing those thresholds. Fast passes
go straight to extraction; all other eligible articles go to Light screening.
Light PASS/UNCERTAIN proceed; only explicit SKIP is archived as skipped. API/JSON/
schema errors cannot become SKIP. Long articles use 6000-code-point chunks with 600
overlap. Both prompts and schemas are part of the exact request-cache key. Extraction
returns 0–N events; one invalid event does not discard valid neighbors. Model-reported offsets may be recomputed only when an exact quote occurs uniquely
in the supplied chunk; original offsets and corrections are audited, raw responses retained.
Every saved fact quote must equal its original title/body slice, remain within the supplied chunk,
and contain the asserted subject. Dates are exact quoted expressions, not inferred
occurrence dates. Obvious proposed/forecast-to-occurred contradictions are rejected.
`literal_quotes_checked` is a structural evidence label, **not a claim of semantic
truth, complete recall, or independent human review**.

Jobs are unique by source version + versioned pipeline. Claim uses SKIP LOCKED with
leases and fencing. All events, sources, results and completion commit atomically.
Input hashes use the stored Go hash, never a Python reserialization. Anti-join intake
finds late-committed lower IDs, rather than relying on an ID watermark.
A paid attempt is persisted before I/O; full successful response and usage are saved
before parsing. Unknown transport outcomes remain spent and go to review; there is
no automatic paid retry. Cached responses are reused after a restart. No hidden model
fallback. Model/config changes require a new pipeline/prompt version.

## Dedupe and limitations

`exact-publication/1` only merges events whose whole title+body, known publication
day, category, subject, modality, quoted date and fact quotes are exactly identical.
Different known days stay separate. Guessed dates never merge across source versions.
This safely handles identical same-day copies and chunk overlap, but deliberately
under-merges edited syndicated stories. Counts describe this algorithm, not the true
number of events in the world. Material updates are stored separately with immutable
sources; **automatic cross-article revision linking/supersession is not implemented**.
The event_versions table preserves a future explicit reviewed revision path; MVP writes
version 1 only. No LLM is allowed to silently rewrite an existing event version.

The collector uses a seven-day lookback, 25 article attempts per source, 3 workers,
zero automatic fetch retries, every 15 minutes. Activation, and later a collector fallback, import only when the dev news DB is
empty: the repository's **October 2026** real-source evidence snapshot;
its original dates remain visible. This fallback is not fresh current news.

## Budget and secrets

Live requests are OFF unless explicitly enabled with a supplied key and deadline.
Per-Moscow-day request reservation is locked in PostgreSQL across worker instances.
Default hard cap 100 calls, including technical/unknown attempts; concurrency one.
`NIGHT_MAX_REQUESTS=0` explicitly disables that cap. The latest user instruction
authorizes this setting until the fixed deadline. No local max_tokens is sent; the
provider applies its own output/context limits, and GLM thinking stays enabled. `NIGHT_ALLOW_UNPRICED=0` by default. With verified conservative
per-million RUB rates, a finite verified output cap is also required before the monetary reservation can enforce <=600 RUB/day and does
not refund uncertain attempts. Without rates, only explicit `NIGHT_ALLOW_UNPRICED=1`
permits dispatch; **the RUB ceiling cannot be guaranteed**. This mode requires the
user's separate authorization. A shared provider key's external use is not governed
by this new ledger. Report unpriced requests explicitly; zero known RUB is not zero
spend. Requests count against the configured cap even on HTTP failures.

Key is a private file outside Git mounted read-only, not logged or embedded in prompts.
`.env`, runtime.env, collector.env and backup files stay outside the source checkout.
Do not publish `docker inspect` environments or `docker compose config` output.
Docker logs rotate (3 × 10 MB), containers have CPU/RAM/PID limits and no published
ports or Docker socket. A short-lived deployment package containing a private runtime
key must remain mode 600 and must not be committed or shared.

## Package, privileges and nightly runs

Build the server package from a committed revision, from the repository root:

    ml/night_event_corpus/deploy/package.sh /tmp/night-corpus-<rev> <rev>

It contains `code/ml`, the deploy scripts, `grants.sql`, `sources.yaml` from
`services/go-api/config`, the October snapshot as `snapshot.csv`, `REVISION` and
`settings.env.example`. The operator adds `settings.env` and `secrets/llm-key`, then runs
`activate.sh` as root once. The first batch starts with activation.

`deploy/grants.sql` holds every privilege of both roles and is idempotent. The collector
is the unchanged main Go parser. Since main migration 0012 a new input version updates
`news_input_heads`, and a revised article queues re-analysis jobs and relinks published
cards through triggers that run with the collector's rights. `grants.sql` therefore
grants `news_input_heads`, `recommendation_jobs` (SELECT, INSERT),
`company_profile_versions` (SELECT) and `insights` (SELECT, UPDATE of
`news_version_id` only), each only if the table exists. After `radar_ml_dev` receives new
main migrations run `control.sh grants`; without it every collector insert fails with
`permission denied for table news_input_heads`.

Each further night: `control.sh stop` if still running, then
`control.sh run-batch 2026-11-25T06:00:00+03:00`. It writes a new `NIGHT_BATCH_ID` and
deadline into the private env files, starts the collector and worker and schedules the
server cutoff. Pass the previous batch ID as a second argument to resume that batch.

## Production batch in radar

The regular parser saves articles to `radar`. Fix one version per publication in a
selection JSON containing `database`, sorted `news_version_ids` and matching
`inputs` objects with `id`, `source_news_id` and `input_hash`.
The production worker verifies these rows against Postgres before enqueuing them.

On the server, run as root from the deployed revision:

    bash ml/night_event_corpus/deploy/run-production.sh /path/to/selection.json BATCH_ID STOP_AT

Use an absolute ISO timestamp with an offset for `STOP_AT`. Reuse the batch ID
and selection to resume it. The launcher backs up `radar` before first setup,
provisions the corpus tables and a restricted worker role, and prepares
`/var/lib/radar-event-corpus/runtime.env`. It copies the current py-ai gateway
credential into a private mounted file referenced by that environment. The
operator can instead set `NIGHT_GATEWAY_ENV_FILE` and `NIGHT_GATEWAY_KEY_FILE`
to reuse the configured corpus gateway and its server-side credential.
The launcher runs only the worker. The operator runs collection separately.

The main site's admin cabinet exposes «Корпус событий». It reads the latest
batch from `radar` and shows extraction progress, source citations and matching
proposals. Applying groups remains an operator action. Published company
insights continue through the existing review workflow.

## Verification

Focused offline checks cover multi-event output, Light rescue/uncertainty/SKIP,
invalid quotes and partial-event rejection, company-independent imports, transactional
persistence, duplicate delivery, stale fencing, late intake, exact cache, request cap,
unknown-spent recovery, wrong-DB refusal and a real wall-clock deadline. PostgreSQL
tests use an isolated local Docker database. Legacy intake/News→Events/fulltext
regressions pass. No Go/Web changes are made. Full old-product E2E is not claimed.
Live provider quality and server deployment require separate recorded smoke evidence.

PostgreSQL tests touch only a database marked as disposable: create it, then
`CREATE TABLE public.night_test_disposable();` and set `NIGHT_TEST_DSN` and
`NIGHT_EVENT_MATCH_TEST_DSN` to it (database name `radar_ml_dev`, as the migration guard
requires). Without the marker the tests stop before changing anything. The same suite
runs on an empty database and on one migrated with `services/go-api/migrations`;
`test_deploy_grants.py` replays the main parser's writes as the restricted collector.
