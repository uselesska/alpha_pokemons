#!/usr/bin/env bash
# Run from the deployed repository as root. The selection is frozen by the operator.
set -euo pipefail
umask 077
selection="$(realpath "$1")"
batch="$2"
deadline="$3"
[[ "$batch" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$ ]]
[[ "$deadline" =~ (Z|[+-][0-9]{2}:[0-9]{2})$ ]]
[[ "$(date -u -d "$deadline" +%s)" -gt "$(date -u +%s)" ]]
test -s "$selection"

repo="$(cd -- "$(dirname -- "$0")/../../.." && pwd)"
deploy="$repo/ml/night_event_corpus/deploy"
state=/var/lib/radar-event-corpus
runtime="$state/runtime.env"
name="radar-event-corpus-$batch"
pg=radar-postgres-1
install -d -m 0700 "$state" "$state/backup" "$state/secrets"
install -d -m 0700 -o 10001 -g 10001 "$state/matching"
exec 9>"$state/launch.lock"
flock -n 9
if docker ps --format '{{.Names}}' | grep -Eq '^radar-event-corpus-|night.corpus|match.review'; then
    echo 'A corpus worker is already running' >&2
    exit 1
fi

db() {
    docker exec -i "$pg" sh -c 'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "${POSTGRES_USER:-postgres}" -d radar "$@"' query "$@"
}
app_role="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' radar-py-ai-1 |
    python3 -c 'import sys; from urllib.parse import urlparse, unquote; d = urlparse(next(line.strip().partition("=")[2] for line in sys.stdin if line.startswith("DATABASE_URL="))); assert d.path=="/radar" and d.hostname=="postgres"; print(unquote(d.username))')"

if [[ "$(db -c "SELECT to_regclass('night_event_corpus.batch_runs') IS NULL")" = t ]]; then
    backup=$(mktemp "$state/backup/radar-before-corpus.XXXXXX")
    docker exec "$pg" sh -c 'exec pg_dump -U "${POSTGRES_USER:-postgres}" -d radar -Fc' > "$backup"
    docker exec -i "$pg" pg_restore --list < "$backup" > /dev/null
fi

if [[ ! -s "$state/database.env" ]]; then
    password="$(openssl rand -hex 32)"
    db <<SQL
DO \$\$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='radar_corpus_prod_worker') THEN
   CREATE ROLE radar_corpus_prod_worker LOGIN;
 END IF;
END \$\$;
ALTER ROLE radar_corpus_prod_worker PASSWORD '$password';
SQL
    printf 'NIGHT_DATABASE_URL=postgresql://radar_corpus_prod_worker:%s@postgres:5432/radar?sslmode=disable\n' "$password" > "$state/database.env"
fi

{
    cat "$repo/ml/night_event_corpus/migrations/001.up.sql"
    cat "$repo/ml/night_event_corpus/event_matching/schema.sql"
    cat "$deploy/production.sql"
    cat <<'SQL'
SELECT format('GRANT USAGE ON SCHEMA night_event_corpus TO %I', :'app_role') \gexec
SELECT format(
    'GRANT SELECT ON night_event_corpus.batch_runs, night_event_corpus.jobs, night_event_corpus.event_versions, night_event_corpus.source_refs TO %I',
    :'app_role') \gexec
SQL
} | db --single-transaction -v app_role="$app_role"

gateway_tmp="$(mktemp "$state/.gateway.XXXXXX")"
key_tmp="$(mktemp "$state/secrets/.llm-key.XXXXXX")"
trap 'rm -f -- "$gateway_tmp" "$key_tmp"' EXIT
if [[ -n "${NIGHT_GATEWAY_ENV_FILE:-}${NIGHT_GATEWAY_KEY_FILE:-}" ]]; then
    test -s "$NIGHT_GATEWAY_ENV_FILE"
    test -s "$NIGHT_GATEWAY_KEY_FILE"
    {
        sed -n 's/^NIGHT_LLM_BASE_URL=/LLM_BASE_URL=/p' "$NIGHT_GATEWAY_ENV_FILE"
        printf 'LLM_API_KEY='
        tr -d '\r\n' < "$NIGHT_GATEWAY_KEY_FILE"
        printf '\n'
    }
else
    docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' radar-py-ai-1
fi | python3 -c '
import sys
from pathlib import Path
from urllib.parse import urlsplit

settings = dict(line.rstrip("\n").split("=", 1) for line in sys.stdin if "=" in line)
base = settings["LLM_BASE_URL"].rstrip("/")
key = settings.get("LLM_API_KEY", "").strip()
url = urlsplit(base)
if not key or url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment:
    raise SystemExit("Active gateway configuration is invalid")
Path(sys.argv[1]).write_text(f"NIGHT_LLM_BASE_URL={base}\n", encoding="utf-8")
Path(sys.argv[2]).write_text(key + "\n", encoding="utf-8")
' "$gateway_tmp" "$key_tmp"
chown root:10001 "$key_tmp"
chmod 0440 "$key_tmp"
mv -f -- "$key_tmp" "$state/secrets/llm-key"
runtime_tmp="$(mktemp "$state/.runtime.XXXXXX")"
{
    cat "$state/database.env" "$gateway_tmp"
    cat <<EOF
NIGHT_TARGET_DATABASE=radar
NIGHT_ENABLED=1
NIGHT_BATCH_ID=$batch
NIGHT_STOP_AT=$deadline
NIGHT_LIGHT_MODEL=z-ai/glm-5.3-flash
NIGHT_EXTRACT_MODEL=z-ai/glm-5.3-flash
NIGHT_LLM_API_KEY_FILE=/run/secrets/llm-key
NIGHT_INPUT_SELECTION_FILE=/selection.json
NIGHT_MATCH_STATE_DIR=/matching
NIGHT_MAX_REQUESTS=1000
NIGHT_MAX_JOBS=1000
NIGHT_ALLOW_UNPRICED=1
NIGHT_MATCH_LIVE=1
NIGHT_MATCH_MAX_ATTEMPTS=1000
NIGHT_MATCH_NO_BUDGET_CAP=1
PYTHONPATH=/app
PYTHONDONTWRITEBYTECODE=1
EOF
} > "$runtime_tmp"
mv -f -- "$runtime_tmp" "$runtime"

selection_copy="$state/$batch.selection.json"
if [[ -f "$selection_copy" ]]; then
    cmp -- "$selection" "$selection_copy"
else
    install -m 0440 -o root -g 10001 "$selection" "$selection_copy"
fi
image="$(docker inspect --format '{{.Image}}' radar-py-ai-1)"
if docker container inspect "$name" >/dev/null 2>&1; then
    docker rename "$name" "$name-$(date -u +%Y%m%dT%H%M%SZ)"
fi
docker run -d --name "$name" --network radar-net --restart=no --user 10001:10001 \
    --env-file "$runtime" --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
    --cap-drop ALL --security-opt no-new-privileges:true --cpus 0.75 --memory 768m \
    --pids-limit 96 --log-opt max-size=10m --log-opt max-file=3 \
    --mount "type=bind,source=$repo/ml,target=/app/ml,readonly" \
    --mount "type=bind,source=$state/matching,target=/matching" \
    --mount "type=bind,source=$selection_copy,target=/selection.json,readonly" \
    --mount "type=bind,source=$state/secrets/llm-key,target=/run/secrets/llm-key,readonly" \
    --workdir /app --entrypoint python "$image" -m ml.night_event_corpus.worker continuous
