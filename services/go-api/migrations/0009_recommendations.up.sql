-- Full-text ML input is separate from the frozen title+lead NewsSnapshot v1.
-- Snapshots are retained while referenced by jobs/candidates, even if source news is removed.
CREATE TABLE news_input_versions (
    id bigserial PRIMARY KEY,
    news_id text REFERENCES news(id) ON DELETE SET NULL,
    source_news_id text NOT NULL CHECK (source_news_id ~ '^[a-z][a-z0-9_]*_[0-9a-f]{12}$'),
    schema_version text NOT NULL CHECK (schema_version = 'news-fulltext/1'),
    input_hash text NOT NULL CHECK (input_hash ~ '^[a-f0-9]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_news_id, schema_version, input_hash),
    CHECK (payload->>'schema_version' IS NOT DISTINCT FROM schema_version),
    CHECK (payload->>'id' IS NOT DISTINCT FROM source_news_id),
    CHECK (news_id IS NULL OR news_id = source_news_id),
    CHECK (jsonb_typeof(payload->'title') IS NOT DISTINCT FROM 'string' AND length(btrim(payload->>'title')) > 0),
    CHECK (jsonb_typeof(payload->'body') IS NOT DISTINCT FROM 'string')
);
CREATE INDEX news_input_versions_news_idx ON news_input_versions (source_news_id, created_at DESC);

-- No FK to companies: existing seed reloads the company directory with TRUNCATE.
-- This is the exact explicitly versioned profile, not an implicit Go->ML conversion.
CREATE TABLE company_profile_versions (
    id bigserial PRIMARY KEY,
    company_id text NOT NULL CHECK (company_id ~ '^U_[0-9]+$'),
    schema_version text NOT NULL CHECK (length(btrim(schema_version)) > 0),
    input_hash text NOT NULL CHECK (input_hash ~ '^[a-f0-9]{64}$'),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, schema_version, input_hash),
    UNIQUE (id, company_id),
    CHECK (payload->>'company_id' IS NOT DISTINCT FROM company_id)
);

-- Single immutable input context per logical company/role calculation.
CREATE TABLE recommendation_jobs (
    id bigserial PRIMARY KEY,
    news_input_version_id bigint NOT NULL REFERENCES news_input_versions(id),
    company_profile_version_id bigint NOT NULL,
    company_id text NOT NULL,
    role text NOT NULL CHECK (role IN ('owner','ceo','cfo','chief_accountant','treasurer')),
    pipeline_version text NOT NULL CHECK (length(btrim(pipeline_version)) > 0),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','completed','failed')),
    outcome text CHECK (outcome IN ('candidate','not_relevant','insufficient_data')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_token text,
    lease_expires_at timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    FOREIGN KEY (company_profile_version_id,company_id) REFERENCES company_profile_versions(id,company_id),
    UNIQUE (news_input_version_id,company_profile_version_id,role,pipeline_version),
    UNIQUE (id,company_id),
    CHECK (attempts <= max_attempts),
    CHECK ((status = 'running') = (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)),
    CHECK ((lease_token IS NULL) = (lease_expires_at IS NULL)),
    CHECK ((status IN ('completed','failed')) = (finished_at IS NOT NULL)),
    CHECK ((status = 'completed') = (outcome IS NOT NULL))
);
CREATE INDEX recommendation_jobs_queued_idx ON recommendation_jobs (available_at,id) WHERE status='queued';
CREATE INDEX recommendation_jobs_lease_idx ON recommendation_jobs (lease_expires_at) WHERE status='running';
CREATE INDEX recommendation_jobs_context_idx ON recommendation_jobs (company_id,role,created_at DESC);

-- Never publish a candidate into insights automatically.
CREATE TABLE insight_candidates (
    id bigserial PRIMARY KEY,
    job_id bigint NOT NULL UNIQUE,
    company_id text NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    verification_status text NOT NULL DEFAULT 'review_required' CHECK (verification_status IN ('review_required','approved','rejected')),
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (job_id,company_id) REFERENCES recommendation_jobs(id,company_id),
    CHECK (payload->>'schema_version' IS NOT DISTINCT FROM 'insight-candidate/1'),
    CHECK (payload->>'company_id' IS NOT DISTINCT FROM company_id),
    CHECK (payload->>'verification_status' IS NOT DISTINCT FROM 'review_required')
);
CREATE INDEX insight_candidates_company_idx ON insight_candidates (company_id,created_at DESC);

-- Prevent accidental mutation of evidence used by an already queued calculation.
CREATE FUNCTION reject_ml_input_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    -- Removing the optional FK after source retention does not alter the snapshot.
    IF TG_TABLE_NAME = 'news_input_versions' THEN
        IF (to_jsonb(NEW) - 'news_id') = (to_jsonb(OLD) - 'news_id') AND NEW.news_id IS NULL THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'ML input versions are immutable; insert a new version';
END
$$;
CREATE TRIGGER news_input_immutable BEFORE UPDATE ON news_input_versions FOR EACH ROW EXECUTE FUNCTION reject_ml_input_update();
CREATE TRIGGER company_profile_immutable BEFORE UPDATE ON company_profile_versions FOR EACH ROW EXECUTE FUNCTION reject_ml_input_update();
