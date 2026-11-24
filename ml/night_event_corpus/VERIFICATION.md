# Проверка первого офлайн-среза

Дата — 24 ноября 2026 г. База — `origin/main@bd9d74f`. Ветка — `ml-night-event-corpus`. Изменения находятся в `ml/night_event_corpus/`.

| Проверка | Результат |
| --- | --- |
| Red → Green | Два поведенческих теста сначала упали из-за отсутствующего CLI, затем прошли. Проверены повторяемость отчёта, неизменность файла, продолжение после плохой строки, одинаковая версия повторной строки и отказ на неправильном заголовке |
| Срез и смежные регрессии | 91 тест прошёл на новом main. Модули — новый intake, полнотекстовый конвейер и News → Events. На предыдущей ветке отдельный прогон дал 126 passed / 1 skipped / 1 deselected после исключения существующего теста с symlink (WinError 1314) |
| Репозиторный CSV | 11 записей. 0 невалидных, 0 на удержании по качеству, 2 направлены к Extraction, 9 к Light LLM Screening. Это решения о маршруте, извлечение и LLM не запускались |
| Ruff | Проверки стиля и формата прошли |
| Background и demo snapshot | Сбор тестов остановился из-за отсутствующего `psycopg` в локальном ML-окружении |
| PostgreSQL/Go/Web E2E | Не выполнен. Docker CLI установлен, движок недоступен. Контрольные сценарии зафиксированы в [TASKS.md](TASKS.md) |

Первый срез читает файл и выдаёт отчёт. Сохранение и дедупликация заданий относятся к следующим этапам. Идентификатор версии в отчёте уже позволяет отличать повтор от изменения. Регрессии проверялись без новых внешних вызовов, записи в рабочую БД и запуска сборщика.

## Fast Screening v2 — 24 ноября 2026 г.

Сравнение с прежней политикой сделано на неизменных входах. Отпечатки исходных версий совпали во всех строках.

| Вход | Строк | Quality hold | Extract v1 → v2 | Light v1 → v2 | Переходы Light → Extract / Extract → Light |
| --- | ---: | ---: | ---: | ---: | ---: |
| Репозиторный CSV | 11 | 0 | 2 → 4 | 9 → 7 | 2 / 0 |
| Локальный рабочий CSV | 426 | 1 | 89 → 66 | 336 → 359 | 22 / 45 |

В обоих файлах 0 ошибок входа. На этом компьютере полный CSV-проход занял около 0,62 с для 426 строк после импорта модулей. Это один локальный замер подготовки и маршрутизации, без сетевого ввода, БД или LLM.

Просмотр изменившихся маршрутов подтвердил полезные примеры. Уведомление об отзыве банковской лицензии и возобновление поставок дизеля пошли на Extraction. Высказывание о санкциях без нового решения ушло на Light. Анонс повышения пенсий и прогноз цен на нефть тоже ушли на Light. Последние два примера показывают, что запасной маршрут должен получать бюджет и сохранять очередь при остановке. Новостные снимки пересекаются и не представляют независимый контроль. Числа описывают маршрутизацию, без оценки точности, реального расхода или качества будущего корпуса.

Новый регрессионный сценарий сначала упал на v1 из-за ложного прохода статьи с общим упоминанием инфляции. После внедрения v2 весь офлайн-набор из 92 тестов прошёл. В сценарии проверены вопрос в заголовке, разные предложения, экономические изменения, количественный показатель, календарный год и сигнал за пределом начала статьи.

Независимый Ponytail review проверил маршрутизатор и передачу интеграции. Исправлены вопросы в кавычках и числовые показатели вида «2 п. п.». В инструкции уточнены совместный атомарный резерв бюджета, ручная сверка неизвестных исходов и использование сохранённого Go-отпечатка. После исправлений повторно прошли все 92 теста, распределение маршрутов на обоих снимках совпало с таблицей.


## Worker implementation — 24 November 2026

Implemented on top of c2f0336; operational details and limitations in OPERATIONS.md.
Focused tests: 15 passed against an isolated local PostgreSQL 17 container, including
real wall-clock cutoff, transactional events+sources, replay, stale leases and unknown
requests. Legacy intake/fulltext/News→Events baseline: 92 passed before worker changes.
Ruff and shell syntax checks pass. No Go/Web source changes. No full product E2E claimed.
Provider /models authenticated successfully. First live GLM smoke consumed 4096 reasoning
tokens, returned finish_reason=length with no JSON; correctly rejected, zero events saved.
The gateway-reported usage.cost has unknown denomination and is not reported as RUB.
User subsequently removed the request-count and local output-token caps and retained
thinking, explicitly accepting unknown spend until 03:00 MSK 24 November. A fixed deadline
and concurrency one remain. Live/server success must be recorded only after observation.

Second live GLM request (no local max_tokens, thinking retained) finished with stop:
1,445 prompt tokens, 15,532 completion tokens, including 14,737 reasoning tokens.
Its saved response replay produced **3 events / 3 source links**, zero rejected quotes
and zero offset corrections. No additional paid request during replay. Total live
provider attempts so far: 2. A local test fixture reset the smoke DB while the second
HTTP request was in flight, invalidating its lease; the response-capture row was
restored, the received response preserved and replayed through a fresh fenced job.
This is a local test-coordination mistake, not a production restart test. Production
DBs were never used for tests. The focused reset-based tests are not run alongside
live requests again. No server deployment has yet been observed.

Model thinking behavior reference: https://docs.z.ai/guides/capabilities/thinking
GLM-5.3-Flash requires thinking; no attempt to disable it is deployed.

## Совместимость с main и безопасность тестов — 24 ноября 2026 г.

Ревизия поверх cb8f27c. Проверено на PostgreSQL 16 + pgvector.

| Проверка | Результат |
| --- | --- |
| Сборщик на схеме main 0012+ | До правки вставка версии ролью `radar_night_collector` падала: `permission denied for table news_input_heads` (триггер `track_news_input`). Права вынесены в идемпотентный `deploy/grants.sql`, `test_deploy_grants.py` проигрывает запись Go-парсера main, включая исправленную статью и триггеры 0012, от имени роли. Без новых прав тест падает, с ними проходит |
| `grants.sql` | Применяется на схеме 0001–0011, затем повторно после 0012–0013. Отказ на базе не `radar_ml_dev` |
| Тесты с БД | Запускаются только при `public.night_test_disposable`. Без маркера 10 тестов останавливаются до изменений, посторонние данные целы |
| Полный набор | Пустая БД: 41 passed, 2 skipped. Схема main 0001–0011: 42 passed, 1 skipped. Схема main 0001–0013: 43 passed. Офлайн: 32 passed, 11 skipped |
| `control.sh run-batch` | Проверен с заглушками docker/systemd-run: отказ без активации, без смещения времени, с прошедшим дедлайном, с неверным ID, при работающих контейнерах. Переменные обновляются с режимом 600, отсутствующие добавляются |
| Ruff, `bash -n` | Прошли |

Go-сборщик собрать не удалось: в среде проверки нет доступа к прокси модулей Go, поэтому его SQL воспроизведён по `internal/storage/parser.go`. Docker/Compose и сервер не запускались.
