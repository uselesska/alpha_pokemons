# Регулярный сбор новостей

`compose.news.yml` добавляет сервис `news-collector`, который использует существующий Go-образ и `/app/parser`. Он обходит включённые источники из `services/go-api/config/sources.yaml` за последние сутки и сохраняет полные тексты в PostgreSQL без вызова LLM.

Из корня репозитория запустите основной Compose вместе с override:

```sh
docker compose -f docker-compose.yml -f ml/mvp_integration/compose.news.yml up --build news-collector
```

Нужен `POSTGRES_PASSWORD` в `.env` (можно начать с `.env.example`). Интервал задаётся переменной `PARSER_INTERVAL_SECONDS`, по умолчанию 900 секунд. Каждый прогон ограничен 25 статьями на источник и одной страницей ленты; используются 3 workers, 0 повторов, задержка 500 мс и таймаут статьи 20 секунд. Отчёт пишется в `/runtime/parser.report.json` во временный приватный каталог контейнера. При SIGTERM текущий запуск парсера прерывается, после чего контейнер завершает работу.
