-- Additive; never changes legacy tables. Runs against radar_ml_dev, or against the
-- database named explicitly in night.target_database (set by Store.migrate).
DO $$ BEGIN
 IF current_database() <> coalesce(nullif(current_setting('night.target_database', true), ''), 'radar_ml_dev')
 THEN RAISE EXCEPTION 'wrong database'; END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS night_event_corpus;
CREATE TABLE IF NOT EXISTS night_event_corpus.jobs (
 id bigserial PRIMARY KEY,
 news_version_id bigint NOT NULL REFERENCES public.news_input_versions(id),
 pipeline text NOT NULL,
 input_hash text NOT NULL,
 status text NOT NULL DEFAULT 'pending' CHECK(status IN
 ('pending','running','completed','insufficient','skipped','quarantined','retryable_failure','failed','needs_review')),
 attempts integer NOT NULL DEFAULT 0,
 available_at timestamptz NOT NULL DEFAULT now(),
 lease_token text,
 lease_until timestamptz,
 last_error text,
 result jsonb,
 created_at timestamptz NOT NULL DEFAULT now(),
 finished_at timestamptz,
 UNIQUE(news_version_id,pipeline),
 CHECK ((status='running') = (lease_token IS NOT NULL AND lease_until IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS night_jobs_ready ON night_event_corpus.jobs(available_at,id)
 WHERE status IN ('pending','retryable_failure','running');
CREATE TABLE IF NOT EXISTS night_event_corpus.requests (
 request_key text PRIMARY KEY,
 job_id bigint NOT NULL REFERENCES night_event_corpus.jobs(id),
 day date NOT NULL,
 stage text NOT NULL CHECK(stage IN ('light','extract')),
 model text NOT NULL,
 request jsonb NOT NULL,
 response jsonb,
 status text NOT NULL CHECK(status IN ('reserved','complete','unknown_spent','error')),
 reserved_rub numeric(16,6),
 usage jsonb,
 created_at timestamptz NOT NULL DEFAULT now(),
 finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS night_requests_day ON night_event_corpus.requests(day);
CREATE TABLE IF NOT EXISTS night_event_corpus.events (
 id text PRIMARY KEY,
 created_at timestamptz NOT NULL DEFAULT now(),
 dedup_algorithm text NOT NULL DEFAULT 'exact-publication/1'
);
CREATE TABLE IF NOT EXISTS night_event_corpus.event_versions (
 event_id text NOT NULL REFERENCES night_event_corpus.events(id),
 version integer NOT NULL DEFAULT 1,
 payload jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(event_id,version)
);
CREATE TABLE IF NOT EXISTS night_event_corpus.source_refs (
 event_id text NOT NULL,
 event_version integer NOT NULL DEFAULT 1,
 news_version_id bigint NOT NULL REFERENCES public.news_input_versions(id),
 job_id bigint NOT NULL REFERENCES night_event_corpus.jobs(id),
 input_hash text NOT NULL,
 evidence jsonb NOT NULL,
 verification text NOT NULL DEFAULT 'literal_quotes_checked',
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(event_id,event_version,news_version_id),
 FOREIGN KEY(event_id,event_version) REFERENCES night_event_corpus.event_versions(event_id,version)
);
CREATE TABLE IF NOT EXISTS night_event_corpus.heartbeat (
 worker_id text PRIMARY KEY,
 pipeline text NOT NULL,
 deadline timestamptz NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL,
 detail jsonb NOT NULL DEFAULT '{}'
);
