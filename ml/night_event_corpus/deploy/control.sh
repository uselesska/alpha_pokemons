#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
compose=(docker compose -p radar-night-corpus -f compose.yaml)
pg=radar-postgres-1

# Replace or append KEY=VALUE in a private env file without loosening its mode.
set_env() {
 local file=$1 key=$2 value=$3 tmp
 tmp="$(mktemp "$file.XXXXXX")"
 awk -v k="$key" -v v="$value" '
  index($0, k "=") == 1 { print k "=" v; done = 1; next }
  { print }
  END { if (!done) print k "=" v }' "$file" > "$tmp"
 chmod 600 "$tmp"
 mv -f "$tmp" "$file"
}

case "${1:-status}" in
 status)
  "${compose[@]}" ps -a
  "${compose[@]}" run --rm --no-deps worker status
  ;;
 logs) "${compose[@]}" logs --tail 80 worker collector ;;
 events) "${compose[@]}" run --rm --no-deps worker events ;;
 stop) "${compose[@]}" stop -t 15 worker collector ;;
 grants)
  # Re-apply role privileges after the dev database receives new main migrations.
  docker exec -i "$pg" sh -c 'exec psql -X -v ON_ERROR_STOP=1 --single-transaction -U "${POSTGRES_USER:-postgres}" -d radar_ml_dev' < grants.sql
  echo GRANTS_OK
  ;;
 run-batch)
  # Next night without a new activation: control.sh run-batch STOP_AT [BATCH_ID]
  # STOP_AT is an absolute time with offset, e.g. 2026-11-25T06:00:00+03:00.
  # Omit BATCH_ID for a new batch; repeat a previous ID to resume that batch.
  [ "$(id -u)" -eq 0 ] || { echo 'Run as root'; exit 1; }
  [ -f .activated ] || { echo 'Not activated: run activate.sh first'; exit 1; }
  stop_at="${2:?Usage: control.sh run-batch STOP_AT [BATCH_ID]}"
  case "$stop_at" in
   *Z|*[+-][0-9][0-9]:[0-9][0-9]) ;;
   *) echo 'STOP_AT needs an explicit offset, e.g. +03:00'; exit 2 ;;
  esac
  stop_epoch="$(date -u -d "$stop_at" +%s)" || { echo 'Unparseable STOP_AT'; exit 2; }
  [ "$stop_epoch" -gt "$(date -u +%s)" ] || { echo 'STOP: deadline already passed'; exit 1; }
  batch_id="${3:-$(date -u +%Y%m%dT%H%M%SZ)}"
  [[ "$batch_id" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$ ]] || { echo 'Invalid BATCH_ID'; exit 2; }
  # A running worker keeps the batch and deadline it started with.
  if [ -n "$("${compose[@]}" ps -q --status running worker collector)" ]; then
   echo 'Night containers are running: control.sh stop first'; exit 1
  fi
  install -d -m 0700 -o 10001 -g 10001 matching-state
  set_env runtime.env NIGHT_STOP_AT "$stop_at"
  set_env runtime.env NIGHT_BATCH_ID "$batch_id"
  set_env runtime.env NIGHT_MATCH_STATE_DIR /matching-state
  set_env collector.env NIGHT_STOP_EPOCH "$stop_epoch"
  "${compose[@]}" up -d collector worker
  if command -v systemd-run >/dev/null; then
   systemd-run --unit="radar-night-corpus-cutoff-$batch_id-$stop_epoch" \
    --on-calendar="$(date -u -d "@$stop_epoch" '+%Y-%m-%d %H:%M:%S UTC')" \
    --timer-property=AccuracySec=1s --timer-property=Persistent=true \
    /bin/bash "$PWD/control.sh" stop
  else
   echo 'WARNING: systemd timer unavailable; application cutoff remains active'
  fi
  echo "STARTED batch=$batch_id stop_at=$stop_at"
  ;;
 *) echo 'Use: status | logs | events | stop | grants | run-batch STOP_AT [BATCH_ID]'; exit 2 ;;
esac
