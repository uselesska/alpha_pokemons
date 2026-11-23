#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
case "${1:-status}" in
 status)
  docker compose -p radar-night-corpus -f compose.yaml ps -a
  docker compose -p radar-night-corpus -f compose.yaml run --rm --no-deps worker status
  ;;
 logs) docker compose -p radar-night-corpus -f compose.yaml logs --tail 80 worker collector ;;
 events) docker compose -p radar-night-corpus -f compose.yaml run --rm --no-deps worker events ;;
 stop) docker compose -p radar-night-corpus -f compose.yaml stop -t 15 worker collector ;;
 *) echo 'Use: status | logs | events | stop'; exit 2 ;;
esac
