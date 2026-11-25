#!/usr/bin/env bash
# Authorized server-side setup for the frozen Discovery v3 pilot. No worker starts.
set -euo pipefail
umask 077

pg=radar-postgres-1
source_db=radar
case "${1:-high}" in
    high)
        pilot_db=radar_discovery_v3
        pilot_role=radar_discovery_v3_worker
        state=/var/lib/radar-discovery-v3
        ;;
    low-full)
        pilot_db=radar_discovery_v3_low
        pilot_role=radar_discovery_v3_low_worker
        state=/var/lib/radar-discovery-v3-low
        ;;
    *)
        printf 'Usage: %s [high|low-full]\n' "$0" >&2
        exit 2
        ;;
esac
install -d -m 0700 "$state"
exec 9>"$state/bootstrap.lock"
flock -n 9

psql_db() {
    docker exec -i "$pg" sh -c 'db=$1; shift; exec psql -X -qAt -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d "$db" "$@"' query "$@"
}

if [[ "$(psql_db postgres -c "SELECT EXISTS(SELECT FROM pg_database WHERE datname='$pilot_db') OR EXISTS(SELECT FROM pg_roles WHERE rolname='$pilot_role')" </dev/null)" != f ]] ||
    [[ -e "$state/worker.env" ]]; then
    printf 'Pilot database, role, or credentials already exist. Refusing to replace them.\n' >&2
    exit 1
fi

tmp=$(docker exec "$pg" mktemp -d /tmp/radar-discovery-v3.XXXXXXXX)
[[ "$tmp" =~ ^/tmp/radar-discovery-v3\.[A-Za-z0-9]+$ ]]
trap 'docker exec "$pg" rm -r -- "$tmp"' EXIT

docker exec "$pg" sh -c 'PGOPTIONS="-c default_transaction_read_only=on" exec pg_dump -U "${POSTGRES_USER:-postgres}" --schema-only --no-owner --no-acl --lock-wait-timeout=15000 -d "$1" -f "$2"' dump "$source_db" "$tmp/schema.sql"

batch_ids="SELECT unnest(news_version_ids) FROM night_event_corpus.batch_runs WHERE batch_id='prod-first-100'"
job_filter="status='completed' AND news_version_id IN ($batch_ids) AND pipeline=(SELECT pipeline FROM night_event_corpus.batch_runs WHERE batch_id='prod-first-100')"
jobs="SELECT id FROM night_event_corpus.jobs WHERE $job_filter"
versions="SELECT news_version_id FROM night_event_corpus.jobs WHERE $job_filter"
news_ids="SELECT news_id FROM public.news_input_versions WHERE id IN ($versions)"
profiles="SELECT company_id FROM public.company_profile_versions"
contexts="SELECT f.company_id,f.role,f.last_requested FROM public.ml_feed_contexts f JOIN public.users u ON u.id=f.user_id WHERE f.last_requested>now()-interval '7 days' AND u.active AND u.company_id=f.company_id AND u.business_role=f.role AND f.company_id IN ($profiles)"
if [[ "$pilot_db" == radar_discovery_v3_low ]]; then
    contexts="SELECT DISTINCT company_id,'cfo'::text AS role,now() AS last_requested FROM public.company_profile_versions"
fi
refs="SELECT s.* FROM night_event_corpus.source_refs s JOIN public.news_input_versions n ON n.id=s.news_version_id AND n.input_hash=s.input_hash WHERE s.job_id IN ($jobs)"

docker exec -i -w "$tmp" "$pg" sh -c 'PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60000" exec psql -X -qAt -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d "$1"' extract "$source_db" <<SQL
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
DO \$\$ BEGIN
 IF current_database() <> 'radar' OR current_setting('transaction_read_only') <> 'on' THEN
   RAISE EXCEPTION 'wrong source or source is writable';
 END IF;
 IF (SELECT count(*) FROM night_event_corpus.jobs WHERE $job_filter) <> 33
    OR (SELECT count(*) FROM ($refs) r) <> 154
    OR (SELECT count(DISTINCT event_id) FROM ($refs) r) <> 154
    OR (SELECT count(*) FROM public.current_news_inputs WHERE id IN ($versions)) <> 33 THEN
   RAISE EXCEPTION 'frozen production cohort differs from approved 33 versions and 154 events';
 END IF;
 IF NOT EXISTS ($contexts) THEN RAISE EXCEPTION 'no eligible pilot role contexts'; END IF;
END \$\$;
\copy (SELECT * FROM public.schema_migrations) TO 'migrations.csv' CSV
\copy (SELECT * FROM public.ingest_sources WHERE id IN (SELECT source_id FROM public.news WHERE id IN ($news_ids))) TO 'ingest_sources.csv' CSV
\copy (SELECT * FROM public.event_clusters WHERE id IN (SELECT cluster_id FROM public.news WHERE id IN ($news_ids))) TO 'clusters.csv' CSV
\copy (SELECT * FROM public.news WHERE id IN ($news_ids)) TO 'news.csv' CSV
\copy (SELECT * FROM public.news_input_versions WHERE id IN ($versions)) TO 'versions.csv' CSV
\copy (SELECT * FROM night_event_corpus.jobs WHERE id IN ($jobs)) TO 'jobs.csv' CSV
\copy (SELECT * FROM night_event_corpus.events WHERE id IN (SELECT event_id FROM ($refs) r)) TO 'events.csv' CSV
\copy (SELECT v.* FROM night_event_corpus.event_versions v JOIN ($refs) r ON (r.event_id,r.event_version)=(v.event_id,v.version)) TO 'event_versions.csv' CSV
\copy ($refs) TO 'refs.csv' CSV
\copy (SELECT * FROM public.companies WHERE synthetic_u IN ($profiles)) TO 'companies.csv' CSV
\copy (SELECT * FROM public.company_profile_versions) TO 'profiles.csv' CSV
\copy ($contexts) TO 'contexts.csv' CSV
COMMIT;
SQL

psql_db postgres -v pilot_role="$pilot_role" -v pilot_db="$pilot_db" <<'SQL'
CREATE ROLE :"pilot_role" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
SELECT format('CREATE DATABASE %I OWNER %I TEMPLATE template0', :'pilot_db', :'pilot_role') \gexec
REVOKE ALL ON DATABASE :"pilot_db" FROM PUBLIC;
SQL

docker exec -i -w "$tmp" "$pg" sh -c 'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d "$1" -v pilot_db="$1" -v pilot_role="$2"' hydrate "$pilot_db" "$pilot_role" <<'SQL'
BEGIN;
SELECT pg_catalog.set_config('discovery.pilot_db', :'pilot_db', true);
DO $$ BEGIN
 IF current_database() <> current_setting('discovery.pilot_db')
    OR current_database() NOT IN ('radar_discovery_v3', 'radar_discovery_v3_low') THEN
   RAISE EXCEPTION 'wrong pilot target';
 END IF;
END $$;
\i schema.sql
SELECT pg_catalog.set_config('search_path', 'public,pg_catalog', false);
\copy public.schema_migrations FROM 'migrations.csv' CSV
\copy public.ingest_sources FROM 'ingest_sources.csv' CSV
\copy public.event_clusters FROM 'clusters.csv' CSV
\copy public.news FROM 'news.csv' CSV
\copy public.news_input_versions FROM 'versions.csv' CSV
\copy night_event_corpus.jobs FROM 'jobs.csv' CSV
\copy night_event_corpus.events FROM 'events.csv' CSV
\copy night_event_corpus.event_versions FROM 'event_versions.csv' CSV
\copy night_event_corpus.source_refs FROM 'refs.csv' CSV
\copy public.companies FROM 'companies.csv' CSV
\copy public.company_profile_versions FROM 'profiles.csv' CSV
CREATE TEMP TABLE pilot_contexts(company_id text, role text, last_requested timestamptz) ON COMMIT DROP;
\copy pilot_contexts FROM 'contexts.csv' CSV
INSERT INTO public.users(id,login,password_hash,access_role,company_id,business_role)
SELECT 'usr_pilot_'||company_id||'_'||role,'pilot_'||company_id||'_'||role,
       'pilot-login-disabled','company_user',company_id,role
FROM pilot_contexts
UNION ALL SELECT 'usr_mvp_admin','mvp_admin','pilot-login-disabled','admin',NULL,NULL;
INSERT INTO public.ml_feed_contexts(company_id,role,user_id,last_requested)
SELECT company_id,role,'usr_pilot_'||company_id||'_'||role,last_requested FROM pilot_contexts;

SELECT pg_catalog.setval(pg_get_serial_sequence('public.event_clusters','id'),
                         (SELECT max(id) FROM public.event_clusters));
SELECT pg_catalog.setval(pg_get_serial_sequence('public.news_input_versions','id'),
                         (SELECT max(id) FROM public.news_input_versions));
SELECT pg_catalog.setval(pg_get_serial_sequence('public.company_profile_versions','id'),
                         (SELECT max(id) FROM public.company_profile_versions));
SELECT pg_catalog.setval(pg_get_serial_sequence('night_event_corpus.jobs','id'),
                         (SELECT max(id) FROM night_event_corpus.jobs));
GRANT USAGE ON SCHEMA public,night_event_corpus TO :"pilot_role";
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public,night_event_corpus TO :"pilot_role";
GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public,night_event_corpus TO :"pilot_role";
-- The runtime ensures its queue indexes on startup, which requires table ownership.
ALTER TABLE public.ml_common_news OWNER TO radar_discovery_v3_worker;
ALTER TABLE public.ml_common_pairs OWNER TO radar_discovery_v3_worker;
DO $$ BEGIN
 IF (SELECT count(*) FROM public.current_news_inputs) <> 33
    OR (SELECT count(*) FROM night_event_corpus.events) <> 154
    OR (SELECT count(*) FROM night_event_corpus.event_versions) <> 154
    OR (SELECT count(*) FROM night_event_corpus.source_refs) <> 154
    OR EXISTS (SELECT FROM public.recommendation_jobs)
    OR EXISTS (SELECT FROM public.insight_candidates)
    OR EXISTS (SELECT FROM public.insights)
    OR EXISTS (SELECT FROM night_event_corpus.requests) THEN
   RAISE EXCEPTION 'pilot counts differ from the frozen cohort';
 END IF;
 IF current_database() = 'radar_discovery_v3_low' AND (
      (SELECT count(*) FROM public.ml_feed_contexts WHERE role='cfo') <> 115
      OR (SELECT count(*) FROM public.ml_feed_contexts) <> 115
      OR (SELECT count(DISTINCT company_id) FROM public.company_profile_versions) <> 115
 ) THEN
   RAISE EXCEPTION 'low full pilot requires exactly 115 CFO contexts and companies';
 END IF;
END $$;
COMMIT;
SQL

for db in radar radar_ml_dev; do
    writable=$(psql_db "$db" -c "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','night_event_corpus') AND c.relkind IN ('r','p','v') AND has_table_privilege('$pilot_role',c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')" </dev/null)
    if [[ "$writable" != 0 ]]; then
        printf 'Pilot role unexpectedly inherits write access in %s. Login remains disabled.\n' "$db" >&2
        exit 1
    fi
done

password=$(openssl rand -hex 32)
psql_db postgres -v pilot_role="$pilot_role" <<SQL
ALTER ROLE :"pilot_role" LOGIN PASSWORD '$password';
SQL
printf 'DATABASE_URL=postgresql://%s:%s@postgres:5432/%s?sslmode=disable\n' "$pilot_role" "$password" "$pilot_db" > "$state/worker.env"
psql_db "$pilot_db" -c "SELECT 'ready',current_database(),(SELECT count(*) FROM current_news_inputs),(SELECT count(*) FROM night_event_corpus.events),(SELECT count(*) FROM ml_feed_contexts),(SELECT count(*) FROM company_profile_versions)" </dev/null
exit 0
