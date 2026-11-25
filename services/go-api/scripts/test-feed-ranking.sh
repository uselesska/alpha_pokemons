#!/usr/bin/env bash
# Use a disposable PostgreSQL instance with no host port and no app credentials.
set -euo pipefail

repo=$(cd "$(dirname "$0")/../../.." && pwd)
go_version=$(awk '$1 == "go" {print $2; exit}' "$repo/services/go-api/go.mod")
network="radar-feed-test-$(date +%s)-$$"
database="$network-db"

docker info >/dev/null
docker network create "$network" >/dev/null
trap 'docker rm -f -v "$database" >/dev/null 2>&1 || true; docker network rm "$network" >/dev/null 2>&1 || true' EXIT
docker run -d --name "$database" --network "$network" \
    -e POSTGRES_USER=radar -e POSTGRES_PASSWORD=radar -e POSTGRES_DB=radar \
    pgvector/pgvector:0.8.1-pg17-bookworm >/dev/null

for attempt in {1..30}; do
    if docker exec "$database" pg_isready -h 127.0.0.1 -U radar -d radar >/dev/null; then
        break
    fi
    if [[ "$attempt" == 30 ]]; then
        docker logs "$database" >&2
        exit 1
    fi
    sleep 1
done

docker run --rm --network "$network" \
    --mount "type=bind,source=$repo,target=/work,readonly" \
    -w /work/services/go-api \
    -e "TEST_DATABASE_URL=postgres://radar:radar@$database:5432/radar?sslmode=disable" \
    "golang:$go_version" go test -count=1 -v ./internal/httpapi \
    -run 'TestFeed(RankAndDate|AndInsights)Postgres$'
