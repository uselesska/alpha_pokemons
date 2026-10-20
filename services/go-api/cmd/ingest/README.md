# cmd/ingest — воркер сбора новостей

По расписанию (`INGEST_INTERVAL`) обходит источники из `config/sources.yaml`, сохраняет новости в БД и ставит новые на обогащение в py-ai. Логика — в `internal/ingest`.
