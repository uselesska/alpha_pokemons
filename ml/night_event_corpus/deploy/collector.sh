#!/bin/sh
# No LLM. Separate DB role. Limited collection until the fixed UTC deadline.
set -eu
case "$DATABASE_URL" in
  *'/radar_ml_dev?sslmode=disable') ;;
  *) echo 'Refusing non-dev collector URL' >&2; exit 2 ;;
esac
case "$NIGHT_STOP_EPOCH" in ''|*[!0-9]*) exit 2 ;; esac
while [ "$(date -u +%s)" -lt "$NIGHT_STOP_EPOCH" ]; do
  remaining=$((NIGHT_STOP_EPOCH - $(date -u +%s)))
  timeout -s TERM "$remaining" /app/parser \
    -storage postgres -sources /app/config/sources.yaml \
    -period 7d -include-undated -limit-per-source 25 -max-pages 1 \
    -workers 3 -retries 0 -request-delay 500ms -article-timeout 20s \
    -report-output /runtime/parser.report.json || echo 'Collector cycle ended; inspect source report'
  # Preserve a real, committed evidence snapshot if all sources are unavailable.
  # It remains dated October 2026; it is not presented as fresh news.
  if [ -f /snapshot/news.csv ] && [ "$(date -u +%s)" -lt "$NIGHT_STOP_EPOCH" ]; then
    cp /snapshot/news.csv /runtime/snapshot.csv
    /app/import-ml-news -if-empty -input /runtime/snapshot.csv || echo 'Snapshot fallback failed'
  fi
  remaining=$((NIGHT_STOP_EPOCH - $(date -u +%s)))
  [ "$remaining" -gt 0 ] || break
  [ "$remaining" -lt 900 ] || remaining=900
  sleep "$remaining"
done
echo 'Collector stopped at deadline'
