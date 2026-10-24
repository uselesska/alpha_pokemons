# NE-07: News → Event → Company → Insight Candidate

ML-04.2 adds `rank(..., version="economic/2")` and `quality.decide`: four applicability levels with quote/CSV evidence and missing conditions; default `baseline` is preserved. Only direct/conditional can reach Business Analysis in Inspector. Thematic is an internal review queue, not a personalized recommendation. [ML-04.2 report and exact offline commands](ML042_REPORT.md), [blinded 57-pair packet](ml042/review-packet.md). Machine decisions are in a separate unblinding key; no independent human labels or measured precision/recall yet.

Standalone offline MVP, run from repository root using the existing NewsEvent dependencies.

```powershell
.\ml\.scratch\venv\Scripts\python.exe -m ml.company_event_matching_v1 --company-id U_102920 --company-id U_10529 --company-id U_105459 --baseline --output ml/.scratch/ne07/new-demo
```

Optional `--events path.jsonl` accepts NewsEvent rows or exported news_annotations rows containing payload. `--baseline` explicitly enables fallback only for news IDs with no supplied event (including abstentions: these are never repaired). Without either option the CLI refuses to run. `--clusters clusters.json` accepts an existing Go news-ID→cluster-ID map; no map is inferred from the snapshot. Output must be a new directory under ml/.scratch, preserving previous runs.

Outputs: candidates.jsonl, report.md, metrics.json. All cards are `insight-candidate/1`, `review_required`, never confirmed Insights. `saved_extraction` records preserve model/prompt metadata; `offline_baseline` is explicitly separate. Existing Gemma semantic defects remain. No extractor, prompt or acceptance policy changes.

Public interfaces: `load_profiles(path)`, `read_events(path, news_by_id)`, `rank(profile, events, news_by_id, clusters=None)`. rank expects a validated ML profile from load_profiles; it rechecks event source/quote/tag evidence. Unknown IDs, malformed rows and source mismatches fail closed.

Rules from [feature-map](../feature-map/README.md): key-rate tags + true loans/leasing/deposits/factoring flags: 20 points each; labour tags + payroll flag: 20, observed worker band: 10 each; trade events + true FTS flag AND supported country intersection: 15+20; exact supported region/city: 20 each; explicit event OKVED class + own division: 25; external_confirmed counterparty sector with observed positive amount: 10 per direction/sector. Sum capped at 100; individual contributions are retained. These are transparent relevance points, without calibration or financial interpretation. False/null product flags contribute nothing. Missing values do not establish safety. No financial units are converted.

Conservative limits: exact case-insensitive country/region labels; small inherited gazetteer; no fuzzy aliases or automatic OKVED tagging. Caller-supplied OKVED classifications need semantic review. Candidate_external sectors are excluded. Titles are used by the inherited baseline; baseline categories/modality may be wrong. Current snapshot has no Go cluster identifiers. With a supplied map, highest-scoring representative wins; ties use news ID then canonical card JSON. Duplicate identical company-event pairs are removed; without clusters semantic duplicates remain separate. Different saved attempts for one publication are deterministically reduced, not merged or treated as independent events.

Scope: new module, its tests and docs only; no callers, configs or exports in services/contracts changed. Backend compatibility and production gaps: [BACKEND.md](BACKEND.md). Decisions, checks and ticket: [VERIFICATION.md](VERIFICATION.md).
