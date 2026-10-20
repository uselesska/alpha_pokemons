# seed — загрузка CSV в Postgres

Код `cmd/seed`: выбор набора (`dataset.go`), построчное чтение CSV с определением кодировки и разделителя (`table.go`), очистка значений (`clean.go`), разбор трёх файлов кейса (`parse.go`), загрузка одной транзакцией через COPY и журнал `data_load_runs` (`load.go`), отчёт (`stats.go`). Правила обработки кривых данных — в [cmd/seed/README.md](../../cmd/seed/README.md).

Интеграционный тест в живой БД (во временной схеме, `public` не трогает):

```bash
TEST_DATABASE_URL=postgres://radar:change-me@localhost:5432/radar?sslmode=disable go test ./internal/seed/
```
