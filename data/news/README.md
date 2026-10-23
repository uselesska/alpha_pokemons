# Local full-text news corpus

CSV-only parser output goes here by default. It does not require PostgreSQL.

From `services/go-api`:

```bash
go run ./cmd/parser -period day
go run ./cmd/parser -period week
```

Outputs:

- `news.csv`: full extracted text and source metadata retained for seven rolling days; no 500-character body limit.
- `news.ml.jsonl`: the selected rolling interval, adapted to the existing strict ML v1 input (lead ≤500 Unicode characters).
- `news.csv.report.json`: results, source failures and history coverage.

Each run removes only records with `published_at < startup time − 168 hours`; records exactly at the cutoff stay. A day filter preserves records aged one to seven days. The retention cutoff uses actual startup time even with `-until`; older publications are not imported again. Cleanup is saved atomically with the run, including partial source failures. The report records `retention_since` and `expired_removed`.

Repeated runs keep publication identity and do not add duplicate rows. Earlier incomplete bodies may be upgraded in place. Outputs and lock files are ignored by Git; this README is tracked. Existing `data/news-snapshot` and ML evidence are separate and remain unchanged.

RSS history is publisher-limited: a week filter does not promise a week of complete archive coverage. See [parser usage](../../services/go-api/cmd/parser/README.md) for all flags and limitations.
