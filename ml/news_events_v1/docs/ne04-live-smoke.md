# NE-04 — preflight complete, live UNVERIFIED

Historical preflight report. User subsequently provided a key through ignored .env; the completed five-attempt experiment is documented in ne04-live-results.md. Do not interpret the zero-attempt state below as current.

Date: 2026-10-23, Moscow. Checkout C:/folder/Python/alpha_pokemons; branch codex/ml-news-events-v1; base HEAD 590b4305db235677edfa49d1f639d8724486d9f6; origin https://github.com/uselesska/alpha_pokemons.git. Initial working tree clean.

## Actual result

No live request was made. NEWS_EVENTS_API_KEY is absent from process, User and Machine environment scopes (only availability booleans inspected; no values printed). Per NE-04 instruction, stopped before paid calls. No credential search in correspondence/files or invented authentication attempt. Gateway connectivity/authentication, /chat/completions behavior, JSON Schema acceptance and Gemma quality remain UNVERIFIED. No mock result is presented as a Gemma result.

| Planned first publication (development) | Actual Gemma result | Attempts | Tokens |
|---|---|---:|---:|
| vedomosti_economics_563b3068a40f — inflation expectations rose to 14.2% | NOT_RUN: missing_api_key | 0 | 0 |

Physical attempts total: 0/5. Tokens used by this experiment: 0 (no calls); price and monetary cost estimates remain unknown. No live ledger/cache or NewsEvent was created; no old cache was presented as fresh inference. There is no live-versus-baseline comparison to report. Existing baseline for this publication is inflation/occurred, but that is not model output.

## Preflight evidence

Read required ML docs and implementation/contracts/pipeline/CLI/tests. CPython 3.13.15 and local environment available. Re-ran full local test suite: 37 passed, including persistent run limit, fallback, retry count, cache, stop, invalid provider output and secret-free error handling. Ruff check and format check PASS. Added explicit assertions at existing fake-HTTP seam for /v1/chat/completions, exact Gemma ID, response_format=json_schema, strict flag, exact generated schema and forbidden unknown fields for root and Fact. This proves serialization locally, not provider support for its schema dialect.

Configured gateways match the task constants. No unauthenticated probes made because they cannot establish authenticated model/structured-output support. No production defect demonstrated by this preflight; extractor and prompt unchanged. Potential gateway schema-subset compatibility must be resolved from a real bounded response, not guessed now.

Input SHA256 rechecked unchanged: news.jsonl 00145A651E81100C52EF819D87F325BCB4F49BA7EB06C62D0C8145F1AECE0C8F; company_profiles.jsonl 486072C16E74CAEACE0DC304F953CEC30E099D61A30FAA584770A0374107A792. All 115 profiles remain preserved.

Ignored evidence: ml/.scratch/ne04/preflight.json, offline-tests.log, final-offline-tests.log. No secrets or authorization headers stored. No real response fields, token usage or latency invented.

## Reproduction and continuation

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest ml/news_events_v1/tests -q -o cache_dir=ml/.scratch/ne04/pytest-cache --basetemp=ml/.scratch/ne04/recheck-tmp
ml/.scratch/venv/Scripts/ruff.exe check ml/news_events_v1 --cache-dir ml/.scratch/ne04/ruff-cache
ml/.scratch/venv/Scripts/ruff.exe format --check ml/news_events_v1 --cache-dir ml/.scratch/ne04/ruff-cache
```

Next ticket: resume NE-04 once NEWS_EVENTS_API_KEY is securely available to the launching process, preferably a reissued team key. Do not paste it into chat or a command argument. No reapproval of the same experiment needed: total ceiling remains five physical attempts. Use one isolated storage/run identity and no old cache. First inspect a single real publication result; only continue after success. Stop to diagnose failures before spending remaining attempts. No physical attempts have yet consumed this experiment's ceiling. Do not change run identity to bypass attempts once they exist. Do not tune on control examples or claim quality thresholds from smoke results.

Review: self-review only this turn. Spec — no fake live claim, control set untouched; Standards — no secret values or external file edits; Ponytail — one existing test strengthened, no architecture/new runner added. No BLOCKER/MAJOR production defect confirmed; missing credential is an external prerequisite. No push, PR or merge authorized for NE-04.
