# Кратчайший честный путь в приложение

| Путь | Сейчас | Что требуется |
|---|---|---|
| A: API_MOCKS + существующие insights fixtures | Не принимает наш тип; mockdata.Load читает insights/*.json, Summarize ожидает impact/event/confidence; роль пересчитывает impact.score | Полный проверенный Insight и соответствующий viewer/profile. Нельзя просто скопировать кандидаты в insights/ |
| B: Python → PostgreSQL → Go feed/detail | DB/store уже есть, но Python worker/handler не реализован, оценка эффекта отсутствует | source/profile adapters, jobs, trace/audit, candidate storage, review/publish gate, реальные IDs/roles, транзакции и DB smoke |

**Выбран A с минимальным отдельным candidate-preview режимом**, а не фиктивная
совместимость Insight: Go читает package.json из выделенной fixture-директории и
отдаёт кандидаты отдельным demo-only API; Front показывает label «Кандидат, требует
проверки», baseline/Gemma и score релевантности, без бейджа силы влияния.
Это предложение для команды, НЕ уже реализованный endpoint. Оно быстрее B: не нужны
SQL/worker/новые вызовы или policy оценки эффекта. Обычные /feed и /insights остаются
для полного Insight. Для них текущего контракта достаточно только после достоверной
адаптации; для честного показа нынешних кандидатов нужны отдельный ответ и небольшой
Front preview. ML не дублирует API/хранилище.

Три синтетические компании можно использовать для отдельного демонстрационного
прогона matcher на явно помеченных synthetic profiles с собственной provenance,
но таких ML-профилей в пакете нет, Go fixtures не являются их заменой. Это покажет
механику, а не результат на 115 реальных профилях. Перепривязка готовых 12 карточек
к U_9000001..3 запрещена. Для самого быстрого показа используйте реальные IDs из manifest
в отдельном локальном preview selector, не меняйте текущие seeded аккаунты.

## Back-1 / Go: fixture-backed candidate preview

Вход: отслеживаемый ml/integration_v1/fixtures/package.json версии ml-integration-package/1.
Back-1 согласует с Front отдельную схему contracts/schemas/ml-candidate-preview.schema.json;
проверяет этой схемой 12 fixtures в Go contract test. Она сохраняет company_id/news_id/event_id,
provenance/processing, review status, facts/features/evidence/sources, hypothesis/limitations,
score 0..100. Текущий Insight не ослаблять. Выход (предлагаемый, не существующий
контракт): GET /demo/ml-candidates?company_id=U_102920 →
`{company_id, items:[исходный insight-candidate/1]}`; detail по company_id+event_id
можно выбрать из уже загруженного ответа без второго endpoint. Полный package.json —
готовый payload для offline contract test, 12 исходных карточек без адаптации.

Точки: internal/mockdata (новый отдельный loader, не readFixture), internal/httpapi/router.go
и новый handler, internal/config/config.go (использовать API_MOCKS + отдельный путь
ML_CANDIDATES_FILE). Эти файлы меняет Back-1, не ML. Loader проверяет версию/counts,
review_required, уникальность пар, отсутствие подмены IDs. Нельзя запустить loader
кандидатов в production режиме. Endpoint доступен только локальному demo viewer или
авторизованному admin, не произвольному company user; при admin доступе проверять
существующий middleware. Demo-переключатель компаний отдельный, не обход viewer для
штатного /feed. Не включать API_MOCKS как способ отключить auth.

Приёмка: 12 карточек/3 компании, 3 saved_extraction +9 baseline, фактический
processing.model, цитаты, profile source_row/hash, score 0..100, гипотезы видны;
неизвестный company_id даёт пустой список; обычному company user отказ; production
route отсутствует; штатные fixture feed/detail не регрессируют.
Минимальный E2E после реализации: создать пакет командой README; локально включить
API_MOCKS, указать ML_CANDIDATES_FILE; под разрешённым viewer запросить три IDs,
проверить counts и открыть реальный URL/цитату в preview; production/чужой viewer
должны быть недоступны. Никаких LLM-вызовов.
Блокеры: согласовать имя endpoint/авторизацию и Front preview. Нельзя обещать
«уже работает через API_MOCKS» до этих изменений.

## Back-2 / Python: использовать готовые функции, добавить orchestration

Вход: сохранённый NewsSnapshot + news_annotations.payload (news-event/1), ML Profile
1.0 по неизменённому company_id, Go mapping news_id→cluster_id; job role/user_id/request_id.
Выход сначала: insight-candidate/1 + trace/audit, в отдельное candidate хранилище.
Функции уже готовы: news_events_v1.pipeline.read_snapshot/to_annotation,
company_event_matching_v1.matching.load_profiles/read_events/rank. Pure rank не делает
запросов; при insufficient_data кандидата нет. Production не должен молча включать
baseline. Экспортёр NE-08 — локальный delivery verifier, не DB worker.

Файлы Back-2: services/py-ai/src/radar_ai/workers/, storage/, api/__init__.py;
модели schemas/insight.py не ослаблять. Совместно с Back-1 согласовать migration
для candidate + provenance/review status и request source context; contracts/internal-api/
ai-api.yaml менять только владельцами после решения. Пока использовать DB-resolved
source context, не подменять Go Profile ML Profile. Хранить ML-профили отдельно по ID.

Очередь: обрабатывать исходную аннотированную публикацию Go-кластера; цитаты не
перепривязывать к дубликату. Ключ идемпотентности candidate — cluster/news + company
+ role + версия matcher/input; claim/lease/commit в транзакциях, reuse существующего
Go admin_analyses flow только после согласования input/result context. Он не является
автоматически очередью news_annotations. Учитывать lease expiry и audit; не запускать
новый paid run_id на каждый retry. В NE-08 никакой paid работы не требуется.

Приёмка: повтор job не дублирует запись; неизвестный профиль/insufficient_data остаётся
явным диагностическим результатом; source/model/provenance сохранены. Не писать
candidate в insights, даже hidden: текущая таблица предназначена для полного Insight,
status допускает только published/hidden. Для reviewed Insight назначить ins_*/tr_*,
role и UTC время, проверить Python модель и JSON Schema/Go client, записать trace до
FK, card+проекции атомарно. Ключ insights unique(cluster_id,company_id,role) применять
при ненулевом cluster_id; news_id должен существовать. /feed сортирует impact_score,
а не relevance. Relevance нельзя выдавать за оценку ущерба.

Минимальный E2E после реализации: загрузить фактическую публикацию/аннотацию/профиль,
двукратно выполнить offline job; получить одну candidate запись с теми же evidence и
origin. Затем отдельно reviewed schema-valid Insight записать с trace/правильной ролью:
API_MOCKS=false, вход viewer реальной компании → /feed содержит запись →
/insights/{id} совпадает с сохранённой карточкой, другая компания получает 404;
непроверенный candidate в /feed отсутствует. Проверить rollback и повтор.
Блокеры B: нет достоверного impact/confidence; нет ML→Go monetary mapping; нет
source context в HTTP; worker/candidate storage ещё не реализованы; DB smoke не выполнен.

## Front

Для полного Insight типы /feed и /insights достаточны, однако baseline/Gemma и review
status в них отсутствуют. Для выбранного preview добавить demo-only экран/режим
существующего layout: читать items кандидатов, выбирать реальную компанию, показывать
processing.model, provenance, review_required, цитаты, feature evidence и гипотезу.
Никаких fake impact/confidence и банковской позиции. Не отправлять candidate IDs в
штатный /insights/{id} и не предлагать неработающий chat/trace как production функции.

Вход Front: fixtures/package.json, затем согласованный ответ Back-1. Выход: demo-only
preview в существующем layout. Точки: services/web/src/shared/api (отдельные type/fetch),
services/web/src/pages/feed или отдельный demo route; точный UI-файл выбирает Front.
Acceptance: три реальных ID в selector, «Кандидат — требует проверки», Gemma/baseline
и модель, гипотеза/limitations, source URLs/цитаты/profile evidence; loading/empty/error;
нет придуманного impact/confidence, штатная лента не регрессирует, preview выключен
в production. Текст экранировать, ссылки только HTTP(S), provider HTML не исполнять.
Smoke: открыть 12 fixtures, выбрать каждую компанию (4 карточки на компанию), затем
повторить через защищённый API, сверить общий origin count 3/9 и отсутствие оставшихся
карточек прежней компании после переключения. API smoke зависит от Back-1.

## Порядок выполнения и зависимости

1. Владелец проекта проверяет DATA_USE.md и разрешённый канал передачи.
2. Back-1 и Front согласуют отдельный response/schema. Front начинает на fixtures
   параллельно Go; общий UI/API smoke зависит от обоих. Python не нужен для preview.
3. Back-2 параллельно подключает готовые ML-интерфейсы, очередь и candidate storage;
   это не зависимость fixture preview. Production E2E зависит от source context,
   migration/queue, review/publish gate, затем от Go/Front.
4. Полный Insight — только после достоверной impact/confidence и референсной валидации.
   Дальнейшая ML-разработка/оптимизация промптов для preview не нужна.
