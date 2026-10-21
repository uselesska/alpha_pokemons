# config — конфиги без секретов

- [`sources.yaml`](sources.yaml) — список источников новостей для `cmd/ingest`: id, издание, тип (`regulator` / `media`), URL ленты, язык, частота обхода, таймаут, `enabled`. Формат полей описан в шапке файла; путь задаётся `INGEST_SOURCES_FILE`. Новый источник — запись здесь и строка в [`THIRD_PARTY_NOTICES.md`](../../../THIRD_PARTY_NOTICES.md) в одном PR. Тест `TestRepositoryConfigLoads` (`internal/ingest/sources`) проверяет, что закоммиченный файл загружается.

Проверить ленты из списка без БД: `go run ./cmd/ingest -dry-run` (из `services/go-api`). В docker compose папка смонтирована в контейнер `ingest`: после правки — `docker compose restart ingest`.

Секреты сюда не кладём — только в переменные окружения.
