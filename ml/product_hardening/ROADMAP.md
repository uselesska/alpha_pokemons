# Roadmap до работающего продукта

## P02 — Runtime Integration (первым)

Проблема: py-ai не исполняет ML, worker и annotation writer отсутствуют; wheel не поставляет ml. Результат: backend вызывает существующие ML функции и сохраняет annotation/candidate/failure, не выдавая их за Insight.

Владелец Back-2; ML консультирует imports/validation; Back-1 отвечает за lease/idempotency/cluster mapping. Зависит от P01. Вход: job ID, NewsSnapshot, company_id, validated profile, Go cluster map. Выход: persisted annotation/candidate или безопасный диагностический отказ.

Приёмка: deployment импортирует ML без scratch/sys.path hacks; migration 0006 roundtrip; restart/retry не дублируют annotation; неизвестные company/news ID не получают fallback; ошибки не создают published Insight; token accounting подключён к общей квоте, секреты не логируются. Тесты: offline MockTransport, DB roundtrip, parallel lease/timeout/restart, package import в deployment image. Back-1 может параллельно проверить уникальность writer key и jobs, Front готовить empty/error/review states. Без отдельного согласования P02 не реализуется.

## P03 — Personalized Insight Generation

Проблема: совпадение признаков не объясняет влияние на бизнес и роль ЛПР. Результат: содержательный draft с цепочкой факт → exposure компании → возможное следствие → действие/вопрос для выбранной роли, с цитатами и явными ограничениями.

Владелец ML + Back-2; Front отображает роль/доказательства. Зависит от runtime P02 и предоставленного проверяемого корпуса материалов Альфа-Банка с датами/источниками/правами использования. Вход: candidate, профиль, role, реальный source context, материалы банка. Выход: draft совместимый с согласованным Insight; факт/гипотеза/позиция банка различимы. Нет материалов → gap/отказ, не выдуманная alfa_view. Никаких синтетических impact/confidence: отдельная согласованная интерпретация полей и калибровка; неподдержанный вывод не заполняется случайным числом ради схемы.

Приёмка: два ЛПР одной компании получают обоснованно разные фокусы; выводы имеют проверяемые refs; forecast/proposed не представлены свершившимися событиями; отсутствующий контекст приводит к gaps; нет автоматической публикации. Тесты: role pairs, conflicting/stale bank material, missing lead/full article, semantic category/modality errors, insufficient profile. Замороженный новый holdout вне наблюдавшихся NE04/NE05 публикаций, review labels и критерии качества до эксперимента; платные попытки требуют отдельного бюджета. Corpus preparation/метрики можно параллельно P02, генерация после runtime seam.

## P04 — Evidence Verification / Review Gate

Проблема: source support не доказывает семантическую корректность. Результат: verified/rejected/review_required с причинами, publish только по разрешённому переходу.

Владельцы ML — policy, Back-2 — verifier, Back-1 — persistence/authorization, Front — review UI. Зависимость: draft и refs P03; policy/UI возможны параллельно P02. Вход: draft+source snapshots+bank material versions+review decision. Выход: evidence report, решение и audit trail. Приёмка: запрет обхода gate, различение факта/предложения/прогноза, недоступные или устаревшие источники не подтверждают claim, повтор review идемпотентен. Тесты: forged quote/URL, wrong company/role, missing refs, stale source, conflicting evidence, unauthorized publish, concurrent/repeated decision.

## P05 — End-to-End Product Readiness

Проблема: локальные ML тесты не доказывают готовность продукта. Результат: ingest → annotation → role draft → review → published feed/trace с наблюдаемыми отказами и качеством.

Владельцы Back-1/Back-2/ML/Front. Зависит от P02–P04. Вход: реальные новости/компании/разрешённые bank materials и review. Выход: проверяемая персонализированная опубликованная карточка или диагностированный отказ. Приёмка: согласованные latency/cost/quality thresholds по измерениям, restart/outage/budget exhaustion не теряют jobs и не публикуют недостоверное; роли и tenant authorization соблюдены; trace позволяет воспроизвести вывод на сохранённых версиях. Тесты: E2E с DB, browser flow, outages, quotas, retries, bounded load, quality holdout. Нагрузочные данные и dashboard spec можно готовить параллельно P03/P04.

```mermaid
flowchart LR
  P01 --> P02 --> P03 --> P04 --> P05
  P01 --> Corpus[Bank corpus and fresh labels] --> P03
  P01 --> Policy[Review policy and Front states] --> P04
  P02 --> Load[Load and monitoring preparation] --> P05
```

Начать с P02: Back-2 проверяет deployment imports и один annotation job roundtrip; Back-1 параллельно уточняет writer uniqueness и lease/retry; Front готовит review-required, no-match, failure и trace состояния. Не блокировать подготовку corpus и review policy ожиданием нового LLM вызова.
