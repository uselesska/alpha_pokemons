# Radar. Карта баз данных, версий и карточек

Срез проверен на сервере 26 ноября 2026 года около 18:59 МСК. Счётчики PostgreSQL сняты запросами только на чтение. Карточки из экспериментов сверены по итоговым файлам, индексам и сохранённым заданиям. Значения рабочих баз могут измениться после этого среза.

## Откуда брать данные

| Если нужны | Начать здесь |
|---|---|
| Карточки, которые реально опубликованы на основном сайте | База `radar`, таблица `public.insights`, фильтр `status = 'published'`. На срезе **11**. |
| События, на которые настроен основной ML-сервис | База `radar_ml_dev`, схема `night_event_corpus`. На срезе **640** событий. В `radar` отдельно хранится снимок из **154** событий. |
| Самая свежая подборка реальных региональных новостей и размеченные связи | `radar_benchmark_real_2026`, представления `benchmark_v03.regional_news` и `benchmark_v03.company_links`. Схема включает релизы до **v0.5-extra**. Всего **113** новостей и **574** связи-кандидата. |
| Последний эксперимент восстановления охвата | `/var/lib/radar-zero-priority-v1/final`. **205** зафиксированных публикаций, **260** событий, **12** проверок применимости по **8** публикациям. |
| Проверить примеры карточек на реальных новостях | Старый прогон в `/var/lib/radar-real-news-2026-run-01/roles/`. **552** сохранённых карточки по двум публикациям, прогон остановлен на 607 из 745 заданий. |
| Карточки синтетического контроля | `/srv/radar-benchmarks/card-coverage-v1-run-01/cards-index.json` и `roles/`. **61** кандидат из **110** ролевых заданий. |
| Baseline V1 Low для сравнения Semantic и E2E | `radar_benchmark_v1_low.public.baseline_records`, один `run_id = 'radar-baseline-v1-low'`. **920** результатов по парам и **2 770** записей всех типов. |

Рабочая конфигурация Go API и Python AI указывает основную базу `radar`. Отдельное соединение Python AI для корпуса указывает `radar_ml_dev`. Базы пилотов Discovery имеют собственные таблицы публикации. Статус `published` в них относится к тестовому контуру.

## Инвентарь PostgreSQL

Обозначения: «новости» — строки `public.news`, «версии» — строки `public.news_input_versions`, «события» — строки `night_event_corpus.events`, «карточки» — строки `public.insights` со статусом `published`.

| База | Назначение | Новости / версии / события | Профили | Карточки / кандидаты |
|---|---|---:|---:|---:|
| `radar` | Production. Парсинг, рабочая очередь, публикация карточек. Содержит собственный снимок Event Corpus. | 418 / 464 / 154 | 115 версий профилей | **11** опубликованных / **18** кандидатов, из них 9 `approved`, 9 `review_required` |
| `radar_ml_dev` | Dev Radar и корпус, который читает Python AI. Содержит архив новостей и корпус для ML-проверок. | 849 / 860 / 640 | 115 версий профилей | **2** опубликованные / **0** кандидатов |
| `radar_discovery_v3` | Старый изолированный пилот Discovery v3. Скопированы 33 точные версии новостей и 154 события из `radar`. Ролевой пилот на 4 компаниях и 8 контекстах. | 33 / 33 / 154 | 115 версий профилей | **3** опубликованные / **3** одобренных кандидата |
| `radar_discovery_v3_low` | Более поздний пилот GLM Low. Те же 33 версии и 154 события, 115 профилей с ролью CFO. Прогон остановлен с необработанной очередью. | 33 / 33 / 154 | 115 версий профилей | **11** опубликованных / **12** кандидатов, из них 11 `approved`, 1 `review_required` |
| `radar_benchmark_real_2026` | Архив и разметка реальных бенчмарков. Схемы `benchmark`, `benchmark_v02`, `benchmark_v03`. | По релизам ниже | 115 в `benchmark.profiles` | Карточки соответствующих прогонов лежат в файловых артефактах |
| `radar_benchmark_v1_low` | Журнал результатов платного Baseline V1 Low. | 56 записей `extraction` | Снимки во входах прогона | 19 ролевых кандидатов по отчёту прогона, результаты внутри `baseline_records` |
| `postgres` | Служебная база PostgreSQL. | Прикладных таблиц Radar нет | — | — |

### Таблицы рабочих и пилотных контуров

| Таблица или схема | Что искать | `radar` | `radar_ml_dev` | `radar_discovery_v3` | `radar_discovery_v3_low` |
|---|---|---:|---:|---:|---:|
| `public.news_input_heads` | Указатели на текущие версии | 464 | 860 | 33 | 33 |
| `public.news_input_versions` | Точные входные версии для ML | 464 | 860 | 33 | 33 |
| `public.event_clusters` | Кластеры новостного контура | 414 | 822 | 33 | 33 |
| `public.news_annotations` | Результаты прежнего контура аннотации | 0 | 0 | 0 | 0 |
| `night_event_corpus.event_versions` | Версии событий | 154 | 640 | 154 | 154 |
| `night_event_corpus.source_refs` | Связь события с источником | 154 | 640 | 154 | 154 |
| `night_event_corpus.jobs` | Задания Event Corpus | 100 | 860 | 33 | 33 |
| `night_event_corpus.requests` | Журнал запросов Event Corpus | 84 | 989 | 0 | 0 |
| `night_event_corpus.event_match_members` | Членство событий в группах матчера | 0 | 0 | 0 | 0 |
| `public.ml_common_news` | Рабочие версии для сопоставления | 460 | — | 33 | 33 |
| `public.ml_common_pairs` | Очередь «версия новости × компания» и артефакты Semantic | 13 210 | — | 12 | 282 |
| `public.ml_feed_contexts` | Контексты ролевой ленты | 8 | 1 | 8 | 115 |
| `public.recommendation_jobs` | Ролевые задания | 33 | 0 | 8 | 14 |
| `public.ml_candidate_reviews` | Записи проверки кандидатов | 9 | — | 3 | 11 |

Прочерк означает, что таблица отсутствует в проверенном каталоге этой базы. Офлайн-срез A/B/C ранее брал из `radar_ml_dev` **138 версий**, **639 проверенных событий** и **115 профилей**. Текущие **640 строк** в таблице событий относятся к живому хранилищу. Для повторения прежнего опыта нужен зафиксированный срез. В Low-пилоте **282** строки очереди агрегировали **796** пар «событие × компания», из которых **232** имели сохранённый Semantic-вердикт к остановке.

### Как связать записи

- В приложении начинать с `public.insights.news_version_id` и `company_id`. Поля `role`, `status`, `schema_version` и `card` описывают опубликованное представление. Черновики и их статусы находятся в `public.insight_candidates.payload` и `verification_status`.
- Для истории пары брать `public.ml_common_pairs`: `news_id`, `version`, `company_id`, `profile_hash`, `status`, `artifact` и `artifact_hash`. В одной строке могут быть результаты по нескольким событиям.
- При сравнении разных баз сначала сверять `source_news_id` и `input_hash`, затем fingerprint версии события и fingerprint профиля. Числовые ключи строк из разных баз могут совпадать случайно.
- В реальном бенчмарке использовать `article_id`, `event_id`, `company_id` и `link_id`. `benchmark.source_versions` сохраняет происхождение точной версии. В файловом прогоне использовать его `manifest.json` или `frozen.json` вместе с локальными идентификаторами и fingerprint.

## Реальные данные 2026. Старая, расширенная и последняя версии

Все схемы ниже находятся в `radar_benchmark_real_2026`. Региональные релизы добавлялись в одну схему. Перечисленные объёмы v0.3–v0.5-extra — приращения, поэтому для последнего полного регионального среза нужно читать все **113** строк схемы.

| Версия | Куда записали | Новости | Связи | Дополнительные данные |
|---|---|---:|---:|---|
| v0.1, исходный архив | `benchmark` | **1 028** в `news`, из них **94** в `selected_news` | **1 423** в `company_links` | **718** записей `events`, **115** профилей, **1 324** версии источников. Из них 464 из `radar` и 860 из `radar_ml_dev`. |
| v0.2, расширение архива | `benchmark_v02` | **55** в `news`, **149** в объединённом `selected_news` | **244** в `links` | Манифест в `benchmark_v02.releases`. Поля `card_gold` и `semantic_gold` имеют значение false. |
| v0.3, первый региональный выпуск | `benchmark_v03` | 47 | 183 | `benchmark_v03.release`, ID `radar-real-news-regional-v0.3` |
| v0.4, добавление | `benchmark_v03` | 51 | 333 | ID `radar-real-news-regional-v0.4` |
| v0.5, добавление | `benchmark_v03` | 14 | 57 | ID `radar-real-news-regional-v0.5` |
| v0.5-extra, последнее добавление | `benchmark_v03` | 1 | 1 | ID `radar-real-news-regional-v0.5-extra` |
| Последний объединённый региональный срез | `benchmark_v03.regional_news`, `benchmark_v03.company_links` | **113** | **574** | `benchmark_v03.article_inputs` для входов, `benchmark_v03.coverage` для покрытия |

Связи `review_worthy` задают пары для проверки Discovery. Для этих пар нет полного эталона Semantic или карточек. `benchmark.events` — архивные записи исходной схемы. Объём извлечённых событий конкретного запуска берётся из его `completion.json` или `progress.json`.

Копии и промежуточные материалы подготовки лежат под `/var/lib/radar-real-news-2026*`. Например, у v0.2 есть `news.jsonl`, `links.jsonl`, `rejected.jsonl`, `releases.jsonl`. Актуальный объединённый список региональных публикаций проверен непосредственно в PostgreSQL.

## Серверные прогоны и карточки

| Прогон | Что сохранилось | Где открывать |
|---|---|---|
| Baseline V1 Low, Gold v0.4 | 56 записей извлечения, 920 пар — 256 E2E и 664 изолированных Semantic, 24 ролевых задания, **19 кандидатов** | `radar_benchmark_v1_low.public.baseline_records`. Входы и сохранённые результаты в `/var/lib/radar-baseline-v1-low/`, каталоги `gold-v04-paid-input`, `gold-v04-paid-all-extraction`, `gold-v04-paid-all-downstream`. |
| Card Coverage v1, синтетика | 281 публикация, 203 события, 23 345 пар Discovery, 327 проверок Semantic, **61 кандидат** из 110 заданий | Входы, разметка и манифест в `/srv/radar-benchmarks/card-coverage-v1/`. Результаты в соседнем `card-coverage-v1-run-01/`. Манифест входов ссылается на `eccaae5`. |
| Реальные новости v0.1, первый прогон | 94 публикации, 107 событий, 12 305 пар Discovery, 454 Semantic, **552 карточки** из 607 обработанных ролевых заданий. Всего было запланировано 745. | `/var/lib/radar-real-news-2026-run-01/`. `roles/*.json` для карточек, `progress.json` для итогового состояния `paused`, `manifest.json` для состава и коммита `eccaae5`. |
| Общая карточка, первичная проверка | 4 общих события, 149 связей «событие × компания», 745 ролевых представлений, из них 180 исторических и 565 кандидатов на проверку | `/var/lib/radar-shared-card-experiment-v1/`, файлы `shared_events.jsonl`, `company_links.jsonl`, `role_views.jsonl`, `comparison_actions.jsonl`. |
| Общая карточка, платное сравнение v1 | Остановлено на ручной проверке. 4 общих кандидата, 323 подготовленных ролевых варианта, 9 из 122 сравнений | `/var/lib/radar-shared-paid-ab-v1/`, `frozen_cohort.json`, `results/`, `progress.json`. |
| Общая карточка, платное сравнение v2 | Завершено. На живом срезе из 426 ролевых строк есть 383 прежних карточки и 399 новых персонализированных вариантов. На историческом срезе из 180 есть 168 прежних и 130 новых. | `/var/lib/radar-shared-paid-ab-v2/`, `completion.json`, `judge/`, `repair/`, `model_comparison.json`. Это пересекающиеся варианты для сравнения. |
| Региональный baseline v0.3–v0.5-extra | 113 публикаций, 86 событий, 9 890 пар Discovery, 28 Semantic, **0 карточек**. Все 28 пар дошли до Semantic по одному событию. | `/var/lib/radar-regional-shared-baseline-01/`, `inputs/`, `extractions/`, `discovery.jsonl`, `semantic/`, пустой `cards-index.json`. Коммит `5c4f4d3`. |
| Поиск пропусков и диагностические проверки | 87 пар в платном объединении, 18 размеченных пар для диагностики и 30 для сравнения типизированных проверок | `/var/lib/radar-recall-paid-v1/`, `radar-recall-blind-v1/`, `radar-recall-check-v1/`, `radar-recall-strict-critic-v1/` и `radar-recall-typed-{v1,area-v1,role-v2}/` под `/var/lib`. Сравнение в [отчёте об экспериментах](REPORT.md). |
| Последний прогон по публикациям без карточек | 205 публикаций — 113 региональных и 92 из v0.1. 260 событий, 556 пар Discovery, 59 платно проверенных, **7 точных и 5 модельных проверок применимости**, 8 публикаций с проверками | `/var/lib/radar-zero-priority-v1/final/`. `frozen.json`, `article-outcomes.json`, `extractions/`, `exact-checks.json`, `reviews/`, `completion.json`. Подкаталоги `offline`, `paid` и `recovery` рядом с `final` относятся к предыдущим этапам этого эксперимента. |

Карточка, ролевой вариант, проверка применимости и строка очереди — разные единицы измерения. Прогон по 205 публикациям завершился на проверках применимости. Продуктовый цикл Analyst → Gate → Critic → публикация в рамках этого прогона не выполнялся. Суммировать число карточек и вариантов из разных прогонов нельзя, поскольку входы и ролевые задания пересекаются.

### Типы записей Baseline V1 Low

| `kind` | Строк |
|---|---:|
| `pair` / `job` / `rule_recheck` | 920 / 24 / 1 |
| `extraction` / `article_failure` / `control` | 56 / 2 / 5 |
| `extraction_reservation` / `extraction_response` | 57 / 57 |
| `downstream_reservation` / `downstream_response` | 825 / 823 |
| Всего | **2 770** |

Таблица хранит `run_id`, `kind`, `record_key`, `sha256`, `payload` и `stored_at`. Для ролевого результата читать `kind = 'job'`, для итогов пары — `kind = 'pair'`. Резервы и ответы нужны для телеметрии и сверки повторных запросов.

## Запросы для быстрой сверки

Открывать нужную базу в разрешённом подключении. Перед сравнением записать имя базы и время среза. Запросы ниже выводят агрегаты.

```sql
BEGIN READ ONLY;
SELECT current_database(), now();
SELECT status, count(*) FROM public.insights GROUP BY status ORDER BY status;
SELECT verification_status, count(*) FROM public.insight_candidates
GROUP BY verification_status ORDER BY verification_status;
COMMIT;
```

Для `radar_benchmark_real_2026`:

```sql
BEGIN READ ONLY;
SELECT release_id, record->>'news_count' AS news, record->>'link_count' AS links
FROM benchmark_v03.release ORDER BY release_id;
SELECT count(*) FROM benchmark_v03.regional_news;
SELECT count(*) FROM benchmark_v03.company_links;
COMMIT;
```

Для `radar_benchmark_v1_low`:

```sql
BEGIN READ ONLY;
SELECT run_id, kind, count(*) FROM public.baseline_records
GROUP BY run_id, kind ORDER BY run_id, kind;
COMMIT;
```
