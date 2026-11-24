#!/usr/bin/env bash
# Run from the extracted, separate package directory as root on the known VPS.
# Never sources the production .env, never switches the production checkout.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
[ "$(id -u)" -eq 0 ] || { echo 'Run as root'; exit 1; }
[ ! -f .activated ] || { echo 'Already prepared: use control.sh'; exit 1; }
[ -s secrets/llm-key ] || { echo 'Missing private runtime key'; exit 1; }
[ -s settings.env ] || { echo 'Missing non-secret settings.env'; exit 1; }
# This package supplies only fixed, reviewed settings; no production environment.
source ./settings.env
[ "$NIGHT_STOP_EPOCH" -gt "$(date -u +%s)" ] || { echo 'STOP: deadline already passed'; exit 1; }
pg=radar-postgres-1
py_image="$(docker inspect --format '{{.Image}}' radar-py-ai-1)"
go_image="$(docker inspect --format '{{.Image}}' radar-go-api-1)"
docker network inspect radar-net >/dev/null
# Confirm target database first; existing role is not altered or reused.
docker exec "$pg" sh -c 'psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d radar_ml_dev -Atc "SELECT current_database()"' | grep -qx radar_ml_dev
mkdir -m 700 -p backup
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
docker exec "$pg" sh -c 'exec pg_dump -U "${POSTGRES_USER:-postgres}" -d radar_ml_dev -Fc' > "backup/radar_ml_dev-$stamp.dump"
test -s "backup/radar_ml_dev-$stamp.dump"
docker exec -i "$pg" pg_restore --list < "backup/radar_ml_dev-$stamp.dump" > /dev/null
echo BACKUP_OK
worker_password="$(docker run --rm --network none --entrypoint python "$py_image" -c 'import secrets; print(secrets.token_hex(24))')"
collector_password="$(docker run --rm --network none --entrypoint python "$py_image" -c 'import secrets; print(secrets.token_hex(24))')"
# The SQL guard refuses any database other than radar_ml_dev.
docker exec -i "$pg" sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d radar_ml_dev' < code/ml/night_event_corpus/migrations/001.up.sql
cat > role-setup.private.sql <<SQL
BEGIN;
CREATE ROLE radar_night_worker LOGIN PASSWORD '$worker_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE radar_night_collector LOGIN PASSWORD '$collector_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT CONNECT ON DATABASE radar_ml_dev TO radar_night_worker, radar_night_collector;
GRANT USAGE ON SCHEMA public TO radar_night_worker, radar_night_collector;
GRANT SELECT ON public.news_input_versions TO radar_night_worker;
GRANT SELECT (id, cluster_id) ON public.news TO radar_night_worker;
GRANT USAGE ON SCHEMA night_event_corpus TO radar_night_worker;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA night_event_corpus TO radar_night_worker;
GRANT UPDATE ON night_event_corpus.jobs,night_event_corpus.requests,night_event_corpus.heartbeat TO radar_night_worker;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA night_event_corpus TO radar_night_worker;
GRANT SELECT, INSERT, UPDATE ON public.news,public.ingest_sources,public.event_clusters,public.enrichment_jobs,public.news_input_versions TO radar_night_collector;
DO \$\$ DECLARE item record; BEGIN
 FOR item IN SELECT pg_get_serial_sequence('public.' || t, 'id') AS seq
 FROM unnest(ARRAY['event_clusters','news_input_versions']) AS t LOOP
  IF item.seq IS NOT NULL THEN EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE ' || item.seq || ' TO radar_night_collector'; END IF;
 END LOOP;
END \$\$;
COMMIT;
SQL
docker exec -i "$pg" sh -c 'exec psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d radar_ml_dev' < role-setup.private.sql
# Verify worker/collector have no privileges on production tables, even through PUBLIC.
docker exec "$pg" sh -c 'psql -X -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d radar -Atc "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname NOT IN ('\''pg_catalog'\'', '\''information_schema'\'') AND c.relkind IN ('\''r'\'', '\''p'\'') AND (has_table_privilege('\''radar_night_worker'\'',c.oid,'\''SELECT,INSERT,UPDATE,DELETE'\'') OR has_table_privilege('\''radar_night_collector'\'',c.oid,'\''SELECT,INSERT,UPDATE,DELETE'\''));"' | grep -qx 0
cat > .env <<ENV
NIGHT_PY_IMAGE=$py_image
NIGHT_GO_IMAGE=$go_image
ENV
cat > runtime.env <<ENV
NIGHT_DATABASE_URL=postgresql://radar_night_worker:$worker_password@postgres:5432/radar_ml_dev?sslmode=disable
NIGHT_ENABLED=1
NIGHT_STOP_AT=$NIGHT_STOP_AT
NIGHT_MAX_REQUESTS=$NIGHT_MAX_REQUESTS
NIGHT_ALLOW_UNPRICED=$NIGHT_ALLOW_UNPRICED
NIGHT_LLM_BASE_URL=$NIGHT_LLM_BASE_URL
NIGHT_LIGHT_MODEL=$NIGHT_LIGHT_MODEL
NIGHT_EXTRACT_MODEL=$NIGHT_EXTRACT_MODEL
NIGHT_WORKER_ID=radar-night-v1
NIGHT_BACKFILL_DAYS=30
NIGHT_MAX_JOBS=1000
NIGHT_BATCH_ID=$stamp
NIGHT_MATCH_LIVE=${NIGHT_MATCH_LIVE:-0}
NIGHT_MATCH_MAX_ATTEMPTS=${NIGHT_MATCH_MAX_ATTEMPTS:-}
NIGHT_MATCH_BUDGET=${NIGHT_MATCH_BUDGET:-}
NIGHT_MATCH_NO_BUDGET_CAP=${NIGHT_MATCH_NO_BUDGET_CAP:-0}
NIGHT_MATCH_PRICES_FILE=/matching-state/prices.json
ENV
cat > collector.env <<ENV
DATABASE_URL=postgresql://radar_night_collector:$collector_password@postgres:5432/radar_ml_dev?sslmode=disable
NIGHT_STOP_EPOCH=$NIGHT_STOP_EPOCH
ENV
chmod 600 .env runtime.env collector.env
install -d -m 0700 -o 10001 -g 10001 matching-state
chmod -R a+rX code
chmod 644 collector.sh sources.yaml snapshot.csv
chown root:10001 secrets secrets/llm-key
chmod 750 secrets
chmod 440 secrets/llm-key
# Check imports and a read-only DB query through the restricted worker role.
docker compose --project-name radar-night-corpus -f compose.yaml run --rm --no-deps worker status
# Seed the real-source archived snapshot only if input storage is empty, so the
# first smoke does not wait for RSS timeouts. Original publication dates are retained.
docker compose --project-name radar-night-corpus -f compose.yaml run --rm --no-deps \
  --entrypoint /bin/sh collector -c 'cp /snapshot/news.csv /runtime/snapshot.csv; exec /app/import-ml-news -if-empty -input /runtime/snapshot.csv'
docker compose --project-name radar-night-corpus -f compose.yaml up -d collector worker
# Server-side independent deadline: prevents a crash/restart from extending the night.
if command -v systemd-run >/dev/null; then
 systemd-run --unit=radar-night-corpus-cutoff --on-calendar="$NIGHT_SYSTEMD_STOP" \
   --timer-property=AccuracySec=1s --timer-property=Persistent=true \
   /bin/bash "$PWD/control.sh" stop
else
 echo 'WARNING: systemd timer unavailable; application cutoff remains active'
fi
touch .activated
printf 'STARTED revision='; cat REVISION
./control.sh status
