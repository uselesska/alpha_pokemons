#!/bin/sh

# Run the existing Go parser immediately, then repeat at a configurable interval.
set -u

interval=${PARSER_INTERVAL_SECONDS:-900}
snapshot=${NEWS_SNAPSHOT_FILE:-/snapshot/news.csv}
case "$interval" in
  ''|*[!0-9]*) echo "PARSER_INTERVAL_SECONDS must be a positive integer" >&2; exit 2 ;;
esac
if [ "$interval" -lt 1 ]; then
  echo "PARSER_INTERVAL_SECONDS must be a positive integer" >&2
  exit 2
fi

stopping=0
child_pid=

stop() {
  stopping=1
  if [ -n "$child_pid" ]; then
    kill -TERM "$child_pid" 2>/dev/null || true
  fi
}
trap stop TERM INT

while [ "$stopping" -eq 0 ]; do
  /app/parser \
    -storage postgres \
    -sources /app/config/sources.yaml \
    -period day \
    -limit-per-source 25 \
    -max-pages 1 \
    -workers 3 \
    -retries 0 \
    -request-delay 500ms \
    -article-timeout 20s \
    -report-output /runtime/parser.report.json &
  child_pid=$!
  run_status=0
  wait "$child_pid" || run_status=$?
  child_pid=

  if [ "$stopping" -eq 1 ]; then
    exit 0
  fi
  if [ "$run_status" -ne 0 ]; then
    echo "parser exited with status $run_status; retrying after ${interval}s" >&2
  fi

  # Offline fallback: sources unreachable and nothing stored yet -> load the committed full-text
  # snapshot (data/news-ml-snapshot). The importer locks the CSV in its directory, so copy it to tmpfs.
  if [ -f "$snapshot" ]; then
    cp "$snapshot" /runtime/snapshot.csv && /app/import-ml-news -if-empty -input /runtime/snapshot.csv \
      || echo "news snapshot import failed" >&2
    rm -f /runtime/snapshot.csv
  fi

  sleep "$interval" &
  child_pid=$!
  wait "$child_pid" || true
  child_pid=
done

exit 0
