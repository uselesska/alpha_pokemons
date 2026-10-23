# NE-07: handoff для Back-2

Локальный путь: NewsSnapshot → NewsEvent → объяснимое соответствие профилю →
`insight-candidate/1`. Это демонстрационный кандидат с `verification_status=review_required`,
не опубликованный Insight. PostgreSQL, HTTP и новые LLM-запросы этому пути не нужны.

## Вход и интерфейсы

- `load_profiles(path)` читает исходные ML-профили, сохраняя их структуру.
- `read_events(path, news_by_id)` загружает сохранённые события и проверяет их
  относительно исходных публикаций; отвергнутые ответы не исправляются.
- `rank(profile, events, news_by_id, clusters=None)` возвращает список словарей
  кандидатов для одной компании. `clusters` — необязательное отображение
  `news_id -> cluster_id`, полученное из Go, а не вычисленное по тексту в ML.
- CLI принимает повторяемый `--company-id`, `--events` (JSONL), явный `--baseline`
  и `--clusters` (JSON-объект). Baseline не заменяет события молча.

Карточка сохраняет company_id, news_id/event_id, title, facts, matched_features
(path/value/evidence/weight/rule), score, provenance, verification_status,
hypothesis, limitations и sources. Score выражает относительную релевантность,
не вероятность, силу эффекта или ущерб. Даже прошедшая evidence validation
Gemma может ошибаться в категории/модальности. Baseline имеет отдельное
происхождение; гипотезы не превращаются в подтверждённые выводы.

## Как читать news_annotations и кластеры

В [0006](../../services/go-api/migrations/0006_agent.up.sql) одна запись
`news_annotations` относится к одной публикации. Брать нужно **payload целиком**:
он содержит NewsEvent, включая status, processing, assertion_status и evidence.
Внешних колонок summary/facts/event_type недостаточно для восстановления
валидированного события. Сопоставить `payload.news_id` с ключом строки,
проверить `schema_version=news-event/1` и валидировать NewsEvent и evidence
относительно соответствующего NewsSnapshot. `insufficient_data` не ранжируется
как подтверждённое событие. Адаптер записи уже существует:
[to_annotation](../news_events_v1/pipeline.py).

Backend экспортирует payload в JSONL и отдельную карту кластеров. В
[0005](../../services/go-api/migrations/0005_news.up.sql) `news.cluster_id` — FK
на event_clusters, `is_duplicate=false` обозначает первую публикацию кластера;
очередь обогащает первые публикации, перепечатки используют их аннотацию.
Нельзя просто JOIN-ить annotations по ID каждой перепечатки и считать отсутствие
строки отсутствием события. Нужно выбрать исходную аннотированную публикацию
кластера и сохранить её news_id/evidence; не перепривязывать цитаты к другой
новости. В экспортированном snapshot кластеры могут отсутствовать — тогда
доступна только дедупликация идентичных пар, без заявления о семантическом dedup.

DB `news.body` не равен контрактному `lead`: Backend явно готовит выдержку
не более 500 символов, сохраняет published_at/date_guessed и использует ту же
выдержку для проверки evidence. См.
[предыдущий handoff](../news_events_v1/docs/backend-handoff.md) и
[контракты NewsEvent](../news_events_v1/contracts.py).

## Совместимость с Insight 1.0

Источник истины — [Python-модели](../../services/py-ai/src/radar_ai/schemas/insight.py),
экспорт — [JSON Schema](../../contracts/schemas/insight.schema.json).
Автоматический полный адаптер намеренно отсутствует: обязательные значения
impact и confidence нельзя честно вывести из relevance score.

| Candidate / вход | Insight 1.0 | Действие Back-2 |
|---|---|---|
| company_id | company_id | Сохранить `U_<digits>` |
| title, event_type, исходная дата | event.title/event_type/published_at | Сохранить фактический заголовок и UTC дату; guessed date указать в gaps |
| facts с цитатами | event.facts[] | Claim `kind=fact`, source_ids с существующим `news:<id>`; не выдавать прогноз за свершившееся событие |
| score | relevance.score | Использовать только как релевантность, диапазон 0–1 |
| matched_features | relevance.matched_features | Создать уникальные ref и label, weight в 0–1; path с точками/индексами не копировать слепо: ref должен соответствовать FEATURE_REF_PATTERN |
| rule, hypothesis | why_it_matters[] | Осмысленное непустое утверждение `ai_inference` со ссылками на признаки и источники |
| sources + evidence | sources[] | Создать уникальные news:/profile: IDs с корректным type, excerpt и реальными URL; разрешить все source_ids/feature_refs |
| limitations, gaps | data_gaps[] | Сохранить ограничения и отсутствие аналитики банка |
| provenance, review_required | нет прямых полей | Сохранить отдельно в аудите/трассе; дополнительные поля запрещены Insight-моделями |
| нет роли/ID/трассы | role, id, created_at, trace_id | Backend назначает реальную роль, `ins_…`, UTC время, `tr_…`; сохраняет agent_traces |
| нет оценки эффекта | impact.direction/level/score, confidence | Требуется отдельная утверждённая политика/проверка; не подставлять relevance и не выдумывать оценку |
| нет обоснованной позиции банка | bank_view | `[]` и причина в data_gaps; никаких фиктивных alfa: ссылок |
| гипотеза без оценки значимости | risks/opportunities/actions | Можно оставить `[]`; Consequence требует level, Action требует action_type и bank_product |

`headline` — вывод до 200 символов, а не обязательно title; он требует проверки
смысла. Все обязательные поля должны присутствовать, включая пустые массивы.
Перед записью валидировать модель Insight, включая разрешение ссылок внутри
карточки (одной структурной JSON Schema недостаточно).

## Семантика профилей

ML `raw/derived/provenance/data_gaps` и Go Profile `industry/scale/location/
bank_products/foreign_trade/group/counterparties` различны. Безопасное соответствие
немонетарных полей: raw.MAINOKVED_CODE/NAME → industry; raw.REGION/CITY →
location; derived.products → bank_products; derived.fts.flag/reported_countries →
foreign_trade; derived.group → group. Неизвестное остаётся неизвестным,
FTS_FLAG не подтверждает любую страну. ФНС/СПАРК содержат категории численности,
не точное число сотрудников.

Денежные значения и внешние экспозиции не переносить автоматически.
[Существующий адаптер](../company_profiles_v1/integration.py) требует полных
платёжных рёбер и явного подтверждения RUB units. Go исключает self, но включает
intragroup; ML external_confirmed исключает intragroup и group_unknown. Различаются
знаменатели, охват и известность отраслей; долю нельзя выдавать за зависимость
выручки. См. [методику профилей](../company_profiles_v1/README.md) и
[Go Profile](../../services/go-api/internal/companies/profile.go).

## Задачи Back-2 и принятые решения

1. Подключить загрузку аннотаций/публикаций/кластеров и согласовать словарь
   признаков по [feature-map](../feature-map/README.md); не заменять ML-профиль Go-профилем.
2. Реализовать транзакции, очередь, аудит, политику повторов и идемпотентность.
   Для insights существующий ключ — `(cluster_id, company_id, role)` при
   непустом cluster_id; ID стабилен, agent_traces записывается до карточки.
3. Проверять кандидаты отдельно от published Insight. Текущий
   [/feed storage](../../services/go-api/internal/storage/insights.go) читает
   только published, сортирует по **impact_score**, а не relevance.score.
   Запись кандидата в insights с дефолтом published недопустима; до полноценной
   адаптации нужна отдельно согласованная очередь/хранилище кандидатов.
4. Провести реальные DB/FK/upsert и service integration tests, затем подключить
   Front к утверждённому контракту. В NE-07 этих изменений и проверок нет.

Противоречие версии: запрос называет v3/production, но фактический
[extractor](../news_events_v1/extractor.py) задаёт `PROMPT_VERSION="extract/2"`,
а [NE-06 handoff](../news_events_v1/docs/handoff.md) явно оставляет extract/3
непродвинутым кандидатом. Решение: ничего не продвигать, не менять extractor,
сохранять фактические model/prompt_version каждого сохранённого события.
Существующие результаты не перезаписывать; новых API-запросов нет.

Исследование выполнено по локальному первичному коду/схемам, без обращения
к внешним источникам. Production остаётся ограничен неполным evidence/словарём,
ошибками семантики Gemma и отсутствием калиброванной оценки эффекта. Отсутствие
совпадения означает недостаток подтверждённой связи, а не отсутствие риска.
