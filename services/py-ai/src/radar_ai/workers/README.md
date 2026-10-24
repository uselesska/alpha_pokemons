# workers — очередь рекомендаций компании и роли

Реализован `python -m radar_ai.workers.recommendations`: PostgreSQL consumer для `recommendation_jobs` (Go migrations 0009/0011). Получает неизменяемые входы, вызывает **явно настроенную** локальную Python-функцию и сохраняет результат в отдельные `insight_candidates`. HTTP API и опубликованные `insights` этим worker не изменяются.

## Готовность ML

Проверено 2026-10-24: удалённая `ml-news-events-v1` имеет SHA `fe6314032693a6906e2b7831da14d45fb1fcc550` и уже включена в main. В ней нет готовой функции «полная статья + профиль + роль → кандидат». Старый `NewsSnapshot` принимает title+lead ≤500; matcher не имеет аргумента роли. Поэтому worker **не обрезает body, не включает baseline и не притворяется подключённым к этим функциям**.

Без ML_PROCESSOR и ML_PIPELINE_VERSION startup завершается с безопасным кодом worker_configuration_error **до claim задачи**. Для завершения реальной ML-интеграции команда должна предоставить функцию ниже. Проверки worker используют отдельные test-only функции, не готовые рекомендации.

## Контракт подключения ML

В `.env`:

```dotenv
# ПРИМЕР интерфейса: такого модуля пока нет, его реализует ML-команда.
ML_PROCESSOR=ml.fulltext_recommendations:process
ML_PIPELINE_VERSION=fulltext-role/1
```

Синхронная функция `process(payload: dict, context: ProcessorContext) -> dict`:

- `payload` соответствует `contracts/schemas/recommendation-input.schema.json`: полный `news.title/body`, source ID/URL/date/date_guessed, качество извлечения, точный company_profile и его schema_version, company_id, role и версии входов/конвейера.
- Текст не обрезается на границе worker. Длинный контекст, выбор модели и разбиение по частям — явная ответственность ML-функции. Роль должна влиять на анализ, а не только переписываться в metadata.
- `context.remaining_seconds` — оставшийся бюджет времени; `context.cancelled.is_set()` — отмена. Соблюдать таймауты своих HTTP-запросов.
- Возвращает `{"outcome":"candidate","candidate":{...}}`, `{"outcome":"not_relevant"}` или `{"outcome":"insufficient_data"}`. Пустые данные/недостаток информации не означают not_relevant автоматически.
- Минимальная общая схема — `contracts/schemas/insight-candidate-v2.schema.json`; полный результат producer проверяет отдельно. Candidate сохраняет `schema_version=insight-candidate/2`, `verification_status=review_required`, исходные company_id/news_id, непустые facts с дословными quote и field=title/body и исходный news source. Роль обязательна в candidate и должна совпадать с job. Старый insight-candidate/1 остаётся отдельным форматом. Legacy fact.field=lead требует явной адаптации и в full-text пути не принимается.
- Worker проверяет идентичность и дословные цитаты. **Полный ML-контракт кандидата, корректность feature evidence профиля, семантику и калибровку проверяет ML-функция.** Эти проверки не заменяются SQL/Pydantic-моделью оболочки.
- `ProcessingFailure("provider_timeout", retryable=True)` означает явно временную ошибку. Для постоянных ошибок retryable=False; неизвестные исключения становятся processor_error без raw provider text. Не передавать секреты в сообщения ошибок/логи.

Функция импортируется из доверенного локального кода. В Docker `ml/` смонтирован read-only в `/app/ml`, PYTHONPATH=/app; файл можно реализовать там или внутри установленного radar_ai. Модуль не должен запускать inference при импорте, в том числе при `--check`. Во время `process` нельзя обращаться к БД и публиковать результат самостоятельно: lease/result контролирует родительский worker.

Worker сам не вызывает LLM и не содержит API-клиента. Подключаемая ML-функция отвечает за разрешённую модель, общий бюджет, безопасный профиль без person-level данных, cache и idempotence внешних вызовов. Не создавать новый paid run_id на каждый retry. В этом этапе paid/live inference не запускался.

## Запуск

После реализации ML-функции и настройки `.env`:

```bash
# Проверка конфигурации/импорта/таблиц, без получения задач:
docker compose --profile ml-worker run --rm recommendation-worker python -m radar_ai.workers.recommendations --check

# Постоянный процесс:
docker compose --profile ml-worker up -d recommendation-worker
```

Сервис opt-in: обычный `docker compose up` его не запускает. Restart=no намеренно, пока ML-адаптер не согласован; после подключения можно согласовать политику перезапуска. Контейнеру не нужен внешний входящий порт.

Локально, в Python-окружении проекта, с DATABASE_URL/ML_PROCESSOR/ML_PIPELINE_VERSION в окружении:

```bash
python -m radar_ai.workers.recommendations --once
```

`--once` делает не более одного claim. Нет задачи — exit 0; диагностические состояния работы видны в job/log. `--check` не вызывает processor, но импортирует его. При ненастроенном processor — exit 2 без изменения очереди. Go-вызов при входе и заполнение recommendation_jobs ещё отдельный следующий шаг; сам worker не придумывает компании/роли и не запускает задачи для всего датасета.

## Очередь и сбои

- Фильтр по ML_PIPELINE_VERSION не позволяет worker случайно забрать задачу другой версии алгоритма.
- Claim/lease/attempts соответствуют Go-очереди. SKIP LOCKED допускает несколько процессов, одна job достаётся одному.
- По умолчанию lease=60s, heartbeat=15s, процесс обработки максимум 120s; heartbeat должен быть короче половины lease.
- ML-функция работает в отдельном spawn-процессе. Таймаут/SIGTERM/потеря lease прекращают дочерний процесс; результат после потери token не записывается.
- Временная ошибка возвращает job в очередь с задержкой, максимум три попытки по умолчанию (max_attempts из БД). Постоянная ошибка/невалидный ответ завершается failed.
- SIGINT/SIGTERM прекращает получение новых задач, текущая попытка возвращается в очередь при наличии попыток. После жёсткого завершения job восстанавливается по lease expiry.
- Зависший/упавший processor не блокирует получение задач навсегда; родитель ограничивает время. Настройки времени должны учитывать длительность подключения к БД и сетевые задержки.
- Внешний LLM-вызов может повториться после аварии. Гарантии exactly-once inference нет, идемпотентная запись результата и fencing token не заменяют бюджет/кеш модели.
- Candidate и completed сохраняются одной транзакцией. При ошибке БД попытка остаётся на восстановление; логи не содержат input/output/credentials.

## Проверки

Из Python-окружения проекта:

```bash
# unit без БД:
python -m pytest tests/unit/test_recommendation_worker.py -q

# Все Python-тесты, с локальным Docker PostgreSQL; из корня репозитория:
python scripts/test-postgres.py --python
```

Интеграционные тесты создают отдельную схему и используют test-only processors. Проверяют полный хвост статьи >60k символов, компанию/роль, отсутствие публикации в insights, конкурентный claim, stale token, heartbeat/timeout, ограниченные повторы, фильтр версий, невалидные цитаты и безопасные ошибки. Реальные LLM-запросы не выполняются.

Проверка завершена 2026-10-25: 58 Python-тестов прошли с PostgreSQL, Go storage tests с race и миграциями up/down прошли, Ruff/golangci-lint без замечаний. Docker-образ собран с locked dependencies; внутри контейнера успешно обработана test-only задача с полным текстом >60k, компанией и ролью и сохранён candidate/2 в отдельной временной схеме. Опубликованных Insights и LLM-вызовов в проверке не было. Удалённый ML head повторно проверен: тот же fe63140, готовый full-text/role processor не появился.
