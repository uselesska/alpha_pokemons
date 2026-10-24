# Проверки P02 — 2026-10-23

## Результат

Пользователь одобрил commit P01 и зависимую ветку P02, затем заменил обязательный PostgreSQL-first срез на локальный SQLite с переключаемым DATABASE_URL. P01 commit `92210bf`; текущая ветка `codex/runtime-integration-p02`. Изменения P02 — только `ml/runtime_v1/`, ML Core, сервисы, shared contracts и Go migrations не менялись. Push/PR/merge не выполнялись.

**94 passed, 1 skipped in 39.69s**: исходные85 ML tests +9 runtime tests, общий runner с запретом socket.connect/connect_ex/create_connection. Исключение — subprocess package-import test, он только импортирует stdlib/profile contracts и не содержит HTTP. PostgreSQL test явно SKIP без TEST_DATABASE_URL. Ruff check/format PASS, git diff --check PASS.

Использован Python3.13.15 в `ml/.scratch/venv`; зависимости P01 сохранены. Новых runtime зависимостей не добавлено: SQLite — stdlib, PostgreSQL psycopg уже объявлен в py-ai. Платных/LLM запросов нет. P02 не устанавливал новые зависимости и не обращался к внешним AI API.

## Реальный SQLite smoke

Файл БД: `ml/.scratch/runtime-v1/runtime.sqlite3` (создан этим заданием, ignored). Содержит publication `cbr_events_215d3dba6fb0`, исходную компанию `U_102920`, один сохранённый реальный NewsEvent из integration fixtures. Cluster1 — локальный demonstrator, не утверждение о настоящем Go cluster.

1. Новый CLI-процесс `--init --demo`: done, candidates1.
2. Следующий CLI-процесс без seed: idle.
3. Явный requeue той же job: done, candidates1.
4. SQL count после requeue: news_annotations1, insight_candidates1, insights0.
5. Source ref `news:cbr_events_215d3dba6fb0`, URL/evidence в payload, status review_required сохранены.

Машиночитаемый локальный результат: `ml/.scratch/runtime-v1/smoke.json`. Исходную development smoke БД перед финальным прогоном сохранили под `development-<uuid>.sqlite3`, не удаляли.

## Покрытие новых тестов

- DB→NewsEvent→candidate, повтор без дублей, публикация отсутствует в local insights.
- Противоречащий annotation envelope → failed invalid_input, ноль annotations/candidates.
- Второе соединение не забирает активный lease; expired lease reclaim; старый token не завершает job; queued retry переживает reconnect.
- SQLite trigger имитирует ошибку insert candidate: annotation rollback; job сохраняет running до expiry, restart/reclaim завершает успешно. Необработанная ошибка сознательно не объявляется success.
- insufficient_data сохраняет annotation, но не создаёт candidate.
- Body→lead: whitespace, word boundary, sentence boundary, Cyrillic byte-index parity examples. Go binary comparison не выполнен.
- Смена набора компаний не дублирует уже обработанную компанию, существующий embedding/severity не стираются.
- Три аварийных lease expiry → terminal failed/retry_limit, без бесконечного reclaim.
- CLI failed→idle не возвращает успешный exit code: останавливается на ошибке.

Первый public smoke test до реализации не собирался (runtime module отсутствовал). Regression case смены компаний затем воспроизвёл дубль (2 вместо1) до исправления. Остальные проверки добавлялись по мере реализации; не заявляется, что все случаи прошли полный независимый red/green цикл.

## Review

Независимый Spec/Integration Contract reviewer выявил3 проблемы: embedding loss на UPSERT, batch-wide hash, CLI exit по последнему результату. Независимый Standards/Ponytail reviewer подтвердил проблему CLI и отсутствие предела crash recovery. Все исправлены, regression checks проходят. Повторный static review обоих reviewers — новых blockers нет. Runtime-тесты запускал исполнитель; reviewers не запускали PostgreSQL и не подтверждали production readiness.

YAGNI: один worker и тонкий DB-API adapter, existing rank/read_events/to_annotation, existing queue. Без SQLAlchemy, отдельного scoring, новой очереди, HTTP endpoints, Insight generation или UI. Известный shortcut: широкая классификация SQLite OperationalError как временной ограничена3 попытками; при production deployment сузить коды retry после реального DB smoke.

## Не выполнено

- Реальный PostgreSQL smoke и проверка migrations up/down на сервере: Docker Engine недоступен, тестовая БД не задана. Optional test_postgres.py подготовлен, но его PASS не заявляется.
- Go tests и настоящий HTTP /feed: Go не найден в PATH; backend на SQLite не запускается. Вместо endpoint assertion проверено отсутствие записей в insights; этого недостаточно для утверждения полного HTTP integration.
- Обсуждение с реальным Back-1: канал/решение не предоставлены. Подготовлена candidates.sql; пользователь согласовал локальный SQLite вариант, не согласование PostgreSQL migration от имени Back-1.
- Автоматическая миграция содержимого SQLite в PostgreSQL, service wheel/Docker deployment и планировщик worker не реализованы. После подготовки schema/data/dependencies код выбирает БД только по DATABASE_URL.

P03 требует реального PG/deployment smoke, source context, банковских материалов, роли ЛПР, semantic verification и review/publish gate. Текущие candidates никогда не выдаются за опубликованные Insight.
