# syntax=docker/dockerfile:1

# Версия Go зафиксирована здесь и в go.mod — меняем в обоих местах одновременно.
ARG GO_VERSION=1.25.7
ARG ALPINE_VERSION=3.22

FROM golang:${GO_VERSION}-alpine${ALPINE_VERSION} AS build
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
WORKDIR /src

COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download && go mod verify

COPY . .
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    go build -trimpath -ldflags="-s -w" -o /out/ ./cmd/api ./cmd/seed ./cmd/ingest ./cmd/parser ./cmd/import-ml-news

# Один образ на все бинари: api — точка входа по умолчанию, seed и ingest запускаются одноимёнными сервисами docker-compose.
FROM alpine:${ALPINE_VERSION}
RUN apk add --no-cache ca-certificates && adduser -D -H -u 10001 app
WORKDIR /app
COPY --from=build /out/api /out/seed /out/ingest /out/parser /out/import-ml-news ./
COPY migrations ./migrations
COPY config ./config
USER app
EXPOSE 8080
ENTRYPOINT ["/app/api"]
