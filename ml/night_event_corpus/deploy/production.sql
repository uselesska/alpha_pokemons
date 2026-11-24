-- Apply after the corpus migrations, as the schema owner.
DO $$ BEGIN
 IF current_database() <> 'radar' THEN RAISE EXCEPTION 'wrong database'; END IF;
END $$;

CREATE TABLE IF NOT EXISTS night_event_corpus.batch_runs (
    batch_id text PRIMARY KEY,
    pipeline text NOT NULL,
    news_version_ids bigint[] NOT NULL CHECK (cardinality(news_version_ids) > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    reported_at timestamptz,
    report jsonb
);

GRANT CONNECT ON DATABASE radar TO radar_corpus_prod_worker;
GRANT USAGE ON SCHEMA public, night_event_corpus TO radar_corpus_prod_worker;
GRANT SELECT ON public.news_input_versions TO radar_corpus_prod_worker;
GRANT SELECT (id, cluster_id) ON public.news TO radar_corpus_prod_worker;
GRANT SELECT, INSERT ON night_event_corpus.jobs, night_event_corpus.requests,
    night_event_corpus.events, night_event_corpus.event_versions,
    night_event_corpus.source_refs, night_event_corpus.heartbeat,
    night_event_corpus.batch_runs TO radar_corpus_prod_worker;
GRANT UPDATE ON night_event_corpus.jobs, night_event_corpus.requests,
    night_event_corpus.heartbeat TO radar_corpus_prod_worker;
GRANT UPDATE (reported_at, report) ON night_event_corpus.batch_runs TO radar_corpus_prod_worker;
GRANT USAGE ON SEQUENCE night_event_corpus.jobs_id_seq TO radar_corpus_prod_worker;
