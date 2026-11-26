#!/usr/bin/env bash
# Start the existing recommendation runtime against the isolated Discovery v3 database.
set -euo pipefail
umask 077

release="$(cd -- "$(dirname -- "$0")/../../.." && pwd)"
db_env="$(realpath "$1")"
deadline="$2"
cap="$3"
model_mode="${4:-}"
rule_recheck="${5:-0}"
[[ "$deadline" =~ (Z|[+-][0-9]{2}:[0-9]{2})$ ]]
[[ "$(date -u -d "$deadline" +%s)" -gt "$(date -u +%s)" ]]
[[ "$cap" =~ ^[1-9][0-9]{0,3}$ ]]

case "$model_mode" in
    '') database=radar_discovery_v3; instance=radar-discovery-v3-pilot ;;
    low_20k) database=radar_discovery_v3_low; instance=radar-discovery-v3-low ;;
    *) exit 2 ;;
esac
[[ "$rule_recheck" == 0 || ( "$rule_recheck" == 1 && "$model_mode" == low_20k ) ]]
state="/var/lib/$instance"
name="$instance-worker"
install -d -m 0700 "$state"
install -d -m 0700 -o 10001 -g 10001 "$state/ml"
exec 9>"$state/launch.lock"
flock -n 9
if docker container inspect "$name" >/dev/null 2>&1; then
    echo "Pilot container already exists: $name" >&2
    exit 1
fi

source_worker=radar-recommendation-worker-1
docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$source_worker" |
    python3 -c '
import sys
from pathlib import Path
from urllib.parse import urlparse

db_settings = dict(line.split("=", 1) for line in Path(sys.argv[1]).read_text().splitlines() if "=" in line)
dsn = db_settings["DATABASE_URL"]
db = urlparse(dsn)
if db.hostname != "postgres" or db.path != "/" + sys.argv[4] or not db.username:
    raise SystemExit("Expected the dedicated pilot DSN")

worker = dict(line.rstrip("\n").split("=", 1) for line in sys.stdin if "=" in line)
base = worker["LLM_BASE_URL"]
url = urlparse(base)
key = worker["LLM_API_KEY"]
if url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment or not key:
    raise SystemExit("Configured worker gateway is incomplete")

settings = {
    "DATABASE_URL": dsn,
    "LLM_BASE_URL": base,
    "LLM_API_KEY": key,
    "ML_DISCOVERY_VERSION": "event-discovery/3",
    "ML_DISCOVERY_ROUTES": "high,review",
    "ML_EVENT_SOURCE": "corpus_first",
    "ML_CORPUS_DATABASE_URL": "",
    "ML_BACKGROUND": "1",
    "ML_BACKGROUND_RESERVE": "0",
    "ML_AUTOPUBLISH": "1",
    "ML_RUN_ID": sys.argv[5],
    "ML_LIVE_STOP_AT": sys.argv[2],
    "ML_MAX_LIVE_REQUESTS": sys.argv[3],
    "ML_STATE_DIR": "/pilot",
    "PYTHONPATH": "/app",
    "PYTHONDONTWRITEBYTECODE": "1",
}
if sys.argv[6]:
    settings["ML_DISCOVERY_LLM_MODE"] = sys.argv[6]
if sys.argv[7] == "1":
    settings["ML_SEMANTIC_RULE_RECHECK"] = "1"
for key, value in settings.items():
    if "\r" in value or "\n" in value:
        raise SystemExit("Invalid multiline environment value")
    print(f"{key}={value}")
' "$db_env" "$deadline" "$cap" "$database" "$instance" "$model_mode" "$rule_recheck" > "$state/runtime.env"

image="$(docker inspect --format '{{.Image}}' "$source_worker")"
args=(--network radar-net --env-file "$state/runtime.env" --read-only
    --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL --security-opt no-new-privileges:true
    --cpus 1 --memory 1g --pids-limit 96
    --mount "type=bind,source=$release/ml,target=/app/ml,readonly"
    --mount "type=bind,source=$state/ml,target=/pilot"
    --mount "type=bind,source=/home/deploy/alpha_pokemons/data/alfa-research,target=/app/data/alfa-research,readonly")

docker run --rm "${args[@]}" "$image" python -c '
import os
import sys
import psycopg

with psycopg.connect(os.environ["DATABASE_URL"], options="-c default_transaction_read_only=on") as db:
    name = db.execute("SELECT current_database()").fetchone()[0]
    if name != sys.argv[1]:
        raise SystemExit("Unexpected connected database")
    from ml.eval.discovery_v3.rules import DISCOVERY_VERSION
    assert DISCOVERY_VERSION == os.environ["ML_DISCOVERY_VERSION"]
    versions = db.execute("SELECT count(*) FROM current_news_inputs").fetchone()[0]
    refs, events, intact = db.execute("""SELECT count(DISTINCT s.news_version_id),
        count(DISTINCT s.event_id),
        bool_and(n.id IS NOT NULL AND n.input_hash = s.input_hash
            AND coalesce(j.status = %s AND j.news_version_id = s.news_version_id, false))
        FROM night_event_corpus.source_refs s
        LEFT JOIN current_news_inputs n ON n.id=s.news_version_id
        LEFT JOIN night_event_corpus.jobs j ON j.id=s.job_id""", ("completed",)).fetchone()
    contexts, companies, cfo = db.execute("""SELECT count(*), count(DISTINCT company_id),
        count(*) FILTER(WHERE role=%s) FROM ml_feed_contexts
        WHERE last_requested>now()-make_interval(days => 7)""", ("cfo",)).fetchone()
    old_results = db.execute("""SELECT EXISTS (SELECT FROM recommendation_jobs)
        OR EXISTS (SELECT FROM insight_candidates) OR EXISTS (SELECT FROM insights)""").fetchone()[0]
    if (versions, refs, events) != (33, 33, 154) or not intact or not contexts or old_results:
        raise SystemExit("Pilot data or test role contexts missing")
    if os.environ.get("ML_DISCOVERY_LLM_MODE") == "low_20k" and (contexts, companies, cfo) != (115, 115, 115):
        raise SystemExit("Expected one CFO context for every one of the 115 companies")
    print("pilot_database_verified", name, "news_versions", versions, "events", events, "active_contexts", contexts)
' "$database"
docker run -d --name "$name" "${args[@]}" --restart=no --stop-timeout 45 \
    --log-opt max-size=10m --log-opt max-file=3 "$image" python -m ml.mvp_integration.runtime
if command -v systemd-run >/dev/null; then
    systemd-run --unit="$instance-cutoff" \
        --on-calendar="$(date -u -d "$deadline" '+%Y-%m-%d %H:%M:%S UTC')" \
        --timer-property=AccuracySec=1s --timer-property=Persistent=true \
        /usr/bin/docker stop -t 45 "$name"
fi
