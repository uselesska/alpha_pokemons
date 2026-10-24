CREATE TABLE IF NOT EXISTS event_clusters (id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS news (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL, body TEXT NOT NULL, published_at TEXT NOT NULL,
    date_guessed INTEGER NOT NULL, cluster_id BIGINT NOT NULL REFERENCES event_clusters(id),
    lang TEXT, categories TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrichment_jobs (
    news_id TEXT PRIMARY KEY REFERENCES news(id),
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','done','failed')),
    priority INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
    enqueued_at TEXT NOT NULL, available_at TEXT NOT NULL,
    started_at TEXT, finished_at TEXT, lease_expires_at TEXT, last_error TEXT,
    CHECK ((status = 'running') = (lease_expires_at IS NOT NULL)),
    CHECK ((status IN ('done','failed')) = (finished_at IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS news_annotations (
    news_id TEXT PRIMARY KEY REFERENCES news(id), schema_version TEXT NOT NULL,
    event_type TEXT NOT NULL, okved_classes TEXT NOT NULL, regions TEXT NOT NULL,
    countries TEXT NOT NULL, commodities TEXT NOT NULL, macro_factors TEXT NOT NULL,
    severity REAL, summary TEXT, facts JSONB NOT NULL, payload JSONB NOT NULL,
    model TEXT NOT NULL, prompt_version TEXT, embedding TEXT, embedding_model TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS insights (id TEXT PRIMARY KEY, status TEXT NOT NULL, card TEXT NOT NULL);
