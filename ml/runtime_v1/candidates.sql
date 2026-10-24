CREATE TABLE IF NOT EXISTS insight_candidates (
    idempotency_key TEXT PRIMARY KEY,
    news_id TEXT NOT NULL REFERENCES news(id),
    company_id TEXT NOT NULL CHECK (company_id LIKE 'U_%'),
    cluster_id BIGINT NOT NULL REFERENCES event_clusters(id),
    payload JSONB NOT NULL,
    provenance TEXT NOT NULL,
    processing JSONB NOT NULL,
    matcher_version TEXT NOT NULL,
    input_version TEXT NOT NULL,
    verification_status TEXT NOT NULL CHECK (verification_status = 'review_required'),
    last_error TEXT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL
)
