-- Idempotent privileges of the two night roles in radar_ml_dev. Passwords are not here.
-- Apply as one transaction: psql --single-transaction -f grants.sql
-- Run by activate.sh and by `control.sh grants` after the dev database gets new
-- services/go-api migrations. The collector runs the unchanged main Go parser, so it
-- needs what that parser and its triggers write. Since migration 0012 a new input
-- version updates news_input_heads and, for a revised article, queues re-analysis
-- jobs and relinks published cards to the previous version.
DO $$ BEGIN
 IF current_database() <> 'radar_ml_dev' THEN RAISE EXCEPTION 'wrong database'; END IF;
END $$;
GRANT CONNECT ON DATABASE radar_ml_dev TO radar_night_worker, radar_night_collector;
GRANT USAGE ON SCHEMA public TO radar_night_worker, radar_night_collector;

-- Worker: reads immutable inputs, writes only the extraction tables of migration 001.
GRANT SELECT ON public.news_input_versions TO radar_night_worker;
GRANT SELECT (id, cluster_id) ON public.news TO radar_night_worker;
GRANT USAGE ON SCHEMA night_event_corpus TO radar_night_worker;
GRANT SELECT, INSERT ON night_event_corpus.jobs, night_event_corpus.requests,
 night_event_corpus.events, night_event_corpus.event_versions,
 night_event_corpus.source_refs, night_event_corpus.heartbeat TO radar_night_worker;
GRANT UPDATE ON night_event_corpus.jobs, night_event_corpus.requests,
 night_event_corpus.heartbeat TO radar_night_worker;

-- Collector: tables the parser and import-ml-news write on every schema version.
GRANT SELECT, INSERT, UPDATE ON public.news, public.ingest_sources, public.event_clusters,
 public.enrichment_jobs, public.news_input_versions TO radar_night_collector;

DO $$ DECLARE
 seq text;
BEGIN
 -- Sequences owned by serial/identity columns of the listed tables, whatever the column.
 FOR seq IN SELECT s.oid::regclass::text FROM pg_class s
  JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
  JOIN pg_class t ON t.oid = d.refobjid JOIN pg_namespace n ON n.oid = t.relnamespace
  WHERE s.relkind = 'S' AND n.nspname = 'night_event_corpus'
   AND t.relname = ANY (ARRAY['jobs','requests','events','event_versions','source_refs','heartbeat'])
 LOOP
  EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO radar_night_worker', seq);
 END LOOP;

 -- Main schema 0012+: present only after those migrations, granted only if present.
 IF to_regclass('public.news_input_heads') IS NOT NULL THEN
  GRANT SELECT, INSERT, UPDATE ON public.news_input_heads TO radar_night_collector;
 END IF;
 IF to_regclass('public.recommendation_jobs') IS NOT NULL THEN
  GRANT SELECT, INSERT ON public.recommendation_jobs TO radar_night_collector;
 END IF;
 IF to_regclass('public.company_profile_versions') IS NOT NULL THEN
  GRANT SELECT ON public.company_profile_versions TO radar_night_collector;
 END IF;
 IF to_regclass('public.insights') IS NOT NULL THEN
  GRANT SELECT ON public.insights TO radar_night_collector;
  IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public'
             AND table_name = 'insights' AND column_name = 'news_version_id') THEN
   GRANT UPDATE (news_version_id) ON public.insights TO radar_night_collector;
  END IF;
 END IF;

 FOR seq IN SELECT s.oid::regclass::text FROM pg_class s
  JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
  JOIN pg_class t ON t.oid = d.refobjid JOIN pg_namespace n ON n.oid = t.relnamespace
  WHERE s.relkind = 'S' AND n.nspname = 'public'
   AND t.relname = ANY (ARRAY['event_clusters','news_input_versions','recommendation_jobs'])
 LOOP
  EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO radar_night_collector', seq);
 END LOOP;
END $$;
