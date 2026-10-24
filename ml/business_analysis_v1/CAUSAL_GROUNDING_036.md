# ML-03.6 — Causal Grounding & Context Optimization

## Решение

**Сохранить baseline:** Analyst7/GLM-5.3-Flash low, Full Context, Gate4 и Critic7.
Critic8 и `relevant-limitations/1` остаются исследовательскими вариантами, без смены
default. Critic8 улучшил решения на известных development-дефектах, но не на двух новых
holdout Draft. Фильтрация уменьшила входные токены, однако улучшение качества не показано.
Ни один результат не публикуется автоматически.

Ветка `ml-03-6-causal-grounding`, база `add669124bdeca19b49b0d4133d9b94d482d0a50`.
Итоговый SHA локального коммита указан в финальном сообщении и delivery-копии отчёта.
Без push, PR и merge. Изменения только в `ml/`; runtime и исходные данные сохранены.

## Уровни достоверности

Подтверждены записью API и replay: запросы, raw responses, usage, баланс, latency,
структурная валидность, решения Gate/Critic, состав контекстов и контрольные суммы.
**Все экономические оценки в этом отчёте — предварительная AI-assisted диагностика
исполнителя, не независимые человеческие метки.** Везде `independent_human=false`.
Оценки и пояснения сохранены в `diagnostic-scores-036.json`; их можно оспаривать.
Человеческая разметка H01–H24 остаётся пустой и неизменённой. Файл
`ML035_AI_assisted_review.md` в репозитории не найден; использованы диагностические
примеры из задания и реальные traces. Согласие Analyst и Critic не считается истиной.

Все выборки малые и целевые, по одной генерации на ячейку, temperature=0.
Повторяемость обеспечена сохранёнными ответами и offline replay; temperature=0
не доказывает воспроизводимость нового live-запуска. Порядок всегда Full→Relevant
и Critic7→Critic8: latency и случайные различия генерации не отделены от порядка.
Приведённые доли — описание этой выборки по AI-рубрике, не оценка качества на популяции.

## Изменения и контракты

- `evidence.relevant_context(ContextV2)` — явный opt-in фильтр известных общих
  ограничений. Меняет только `gaps` и `data_gaps`; не меняет факты, признаки, ссылки,
  роль, компанию, банковские материалы и гипотезы. Возвращает глубокую копию.
- `causal_research.critic_request` — запрос существующего Critic7 либо тот же запрос
  с общей инструкцией `critic/8`. Модель, context, Draft, schema и параметры одинаковы.
  Schema SemanticReview не расширялась: code/path/detail достаточны.
- `critic_probe` — прямой исследовательский вызов на замороженном Draft. Некоторые
  Draft намеренно не проходят Gate: это **diagnostic_only**, не разрешение обойти Gate
  в рабочем конвейере. Все его findings сохраняются, `published=false`.
- `causal_research` CLI использует прежние Live, HTTP client и общий SQLite Ledger.
  Сохраняет full_context, активный context/fingerprint, manifest, raw/usage и результаты.
  Отдельного LLM-сервиса, SDK, retries, fallback или вызова на каждое утверждение нет.
- Live сохраняет `latency_seconds` HTTP-попытки до завершающей проверки баланса.
  Это не полная задержка приложения, очередь вне процесса не измеряется.
- Numeric Reviewer UX v2 сохраняет `112 279` как сумму и ISO timestamp как одно
  упоминание. Red regression сначала воспроизвёл шесть фрагментов вместо двух.
  Старый пакет без numeric_version продолжает проверяться по v1; новый prepare пишет
  numeric_version=2. Экономический Gate не менялся ради UX.

`engine.py`, модели Analyst/Critic, Analyst prompt, Draft2 и Gate4 не изменены.
Прежняя default-модель старого CLI тоже не менялась; для GLM нужен явный model argument.
Новая инструкция Critic8 зафиксирована до тестирования и не менялась по отдельным ответам.

Изменённые файлы: README, evidence.py, human_review.py, live_smoke.py; добавлены
causal_research.py, test_causal.py, fixtures/{causal-036,counterfactual-036,
critic-holdout-036,holdout-protocol-036}.json, RCA_036.json, diagnostic-scores-036.json,
causal-summary-036.json и этот отчёт. Полные API recordings остаются в шести каталогах
`ml/.scratch/ml-quality-research/ml036-*`; их hashes и inventory сохранены в summary.

## A. Root Cause Analysis

`RCA_036.json` покрывает 24 прежних результата и 73 записи аналитических секций,
включая вопросы/actions, которые не выдаются за доказанные экономические утверждения.
Для каждой сохранены точный текст, заявленные ссылки, разрешённые evidence и неопознанные
refs. В отдельном compact ledger 21 диагностическая запись дефектов/кандидатов с полем,
фактической предпосылкой, отсутствующим доказательством, причиной и ответственным компонентом.
Регистр технических исходов различает пустой API, invalid JSON, schema error и legacy
empty Draft; ни один из них не называется корректным структурированным отказом.

Основные причины:

1. **Из результата события выводится изменение режима.** H13: «усиление прокурорского
   надзора» и «повышает вероятность проверок». Источник сообщает суммы взысканий и
   результаты проверок за 9 месяцев, но не изменение интенсивности надзора.
2. **Тематическая связь заменяет экспозицию компании.** H11: США → ФРС → глобальное
   финансирование → зарплатный проект российского работодателя. Численность и payroll
   flag не доказывают международный канал, долг или процентную чувствительность тарифа.
3. **Неизвестная величина подменяет отсутствие направления.** H03/H07, предварительно H04:
   полный отказ из-за неизвестных ФОТ/долга/ставок, хотя релевантный признак допускает
   условный канал. Это задача Analyst и refusal Critic, не повод убрать uncertainty.
4. **Флаг получает лишний смысл.** H24: флаги не доказывают действующий долг;
   «раньше конкурентов» требует данных о конкурентах. H15: зарплатный флаг не доказывает
   инфраструктуру быстрого изменения зарплатной политики.
5. **Направление/уровень подменяется изменением.** H12: различия зарплат по регионам
   не устанавливают рост затрат конкретной компании. H17: общий спрос не доказывает
   рост её выручки без отраслевой/клиентской экспозиции.
6. **Полезная логика не исправляет provenance.** H08: дата `2026-10-21` в
   `confirmed_facts.0.source_numbers` отсутствует в обозначенной цитате/упоминании.
   Gate4 продолжает блокировать. Именно Gate, а не правдоподобие, отвечает за эту границу.

Gate может заблокировать экономически ошибочный текст из-за числа/цитаты, а не из-за
причинного дефекта. Это не доказательство, что он проверил смысл. Большинство старых
плохих механизмов не дошли до исторического Critic; отсутствие запуска не считается
его пропуском. Старые Critic с другой моделью/настройками не использовались как парный baseline.

## B. Critic7 против Critic8

10 development Draft заморожены до инструкции8: H24/H13/H11/H03/H07/H08/H06/H14/H19/H23.
Затем добавлены 2 holdout Draft по протоколу выбора **V1-full и V2-full**, а не по их
наблюдаемому качеству. Их News×Company×Role заморожены до реализации фильтра/prompt8;
Draft получены фиксированным Analyst7 Full. Это малый независимый от проектирования
prompt holdout, но не независимая человеческая оценка.

Всего 12 одинаковых Draft × 2 инструкции = 24 новых Critic-вызова. GLM low,
temperature=0, max_tokens=4000, те же Evidence Context, Draft, JSON Schema. Меняется
только system instruction. Critic8 проверяет event premise, company link, промежуточные
предпосылки, эффект, относительные преимущества и обоснованность отказа, без добавления фактов.

По предварительным диагностическим целям: Critic7 — 6/12 согласованных решений,
Critic8 — 9/12. Предполагаемых ложных принятий Critic: 6→3; предполагаемых ложных
отклонений — 0→0. Это не end-to-end acceptance: Gate блокирует часть этих Draft.
На development согласованность 6/10→9/10; **на holdout оба 0/2**.

Critic8 добавил полезные замечания H13/H24/H11, но в H11 отметил только недоказанный
долг, не основную международную цепочку. Оба пропустили дату H08 и спорные предпосылки
V1/V2. Оба сохранили H06/H14/H19 как отказы, H23 — как допустимый условный анализ
по диагностической оценке; H23 при этом всё ещё не проходит Gate по структуре/числам.
В H24 замечание8 относится к opportunities, не к самому условному каналу финансирования.

У Critic7 есть ложные/лишние findings: H07 `empty_bank_view_correct` — положительная
проверка внутри списка ошибок; `unused_event_facts` требует спросовой вывод без признака
спросовой экспозиции. В H03 он утверждает, что отсутствие банковской позиции расширило
отказ, хотя реальная причина отказа — неизвестные ФОТ/маржа. Эти оценки тоже AI-assisted,
не окончательная adjudication каждого finding. На выбранных development ответах Critic8
таких отдельных OK-findings не выдал. На новых Context-прогонах Critic7 снова ошибочно
отклонил обоснованный отказ V3-relevant, предлагая анализ по роли без seller feature.

## C. Full против Relevant Context

12 пар: 6 development (H24 ставка, H03 зарплаты, H13 зарплатные долги, H11 США,
H06 санкции без связи, H19 крипторегулирование без признака) и 6 новых сценариев V1–V6.
V1 — интерес населения к ставке; V2 — заявление о высоких зарплатах; V3 — налоговый
контроль маркетплейсов; V4 — оценка возможных санкций; V5 — покупки валюты Минфином;
V6 — документы на поставки дизтоплива в США. Новые news ID не использовались в старых
сохранённых прогонах; новые пары/компании зафиксированы до проектирования изменений.
Четыре company ID holdout встречались ранее с другими новостями (U_10893, U_111822,
U_11496, U_126976), два не встречались: это holdout сценариев, не полностью неизвестных компаний.

Одинаковые Analyst7/GLM low, Draft2, Gate4, Critic7, параметры генерации. Critic8 в этом
эксперименте **не использовался**. Полный Context записан рядом с активным.
Оригинальный профиль/источники не изменялись. Фильтр отбирает только gaps/data_gaps.

Отбор консервативен: разрешено исключить лишь известные hash-ID ограничений о единицах
выручки/пороговом отборе, платежах как доказательстве поставок, доле рынка, физлицах,
консолидации групп, Roadmap/ZIP и пустом альтернативном SPARK-поле — если соответствующее
поле не участвует в текущих признаках. Несовпадение текста с hash-ID сохраняет ограничение.
Неизвестные новые ограничения остаются. Сохранены границы источника/keyword baseline,
даты и единицы данных, отсутствие bank evidence, business link/exposure size,
долг/ставка/срок, продуктовые флаги, полнота банковского покрытия и ограничения ФТС
(страна не доказывает направление/товар). Важные отсутствие связи/риска не скрываются.
Специальные зарплатные ограничения не добавлялись: это был чистый отбор, не одновременная
переработка содержания prompts. Role сохранена, отдельной эвристики по роли не потребовалось.

Gate получает активный контекст и проверяет только показанные acknowledged_gap_ids.
Ранее скрытые IDs не требуется подтверждать. Схема ContextV2 не расширялась:
полный набор остаётся в исследовательском trace.full_context с исходным provenance.

Промежуточный итог: компактный контекст уменьшил вход, но не вылечил причинные ошибки.
H11 ухудшился от отказа к слабому международному механизму; V1, наоборот, перешёл от
непривязанной к событию аналитики к отказу, который сломал ссылку. H13 повторил выдуманное
усиление надзора в обоих вариантах. V6 оба варианта ошибочно превратили отсутствие
документов в ужесточение требований — и оба прошли Gate/Critic7.

## D. Отрицательные проверки

Отдельно от 12 основных пар выполнены 4 генерации: X-swap Full/Relevant и X-missing
Full/Relevant. Для swap та же реальная новость и роль H24, другой реальный профиль
U_111822 без финансового match, построенный прежним валидирующим builder.
Для missing у H24 удалены признаки и их match-hypothesis, явно показано отсутствие
подтверждённой экспозиции; это искусственное вмешательство, не изменение профиля в хранилище.

4/4 Analyst вернули отказ; ссылок на удалённые company feature IDs не добавили.
3/4 прошли Gate/Critic; X-missing-full правильно заблокирован за новостную цитату/ссылку.
Это успешная реакция модели на отсутствие релевантных признаков, но не 4/4 технически
успешных результатов. Синтетические тесты отдельно проверяют unknown_feature,
сохранность evidence, hidden gap IDs и H08 provenance; не называются live-качеством.

Изолированный ID-only swap у frozen Draft не блокируется Gate4 при сохранённых refs:
он не является проверкой идентичности компании. Старый тест с последовательным удалением
признаков и сменой ID давал ложное подтверждение защиты; вмешательства разделены, предел
Gate зафиксирован честно. Реальный Company Swap проверен отдельными live-прогонами.

## E. Бюджет, ошибки и проверки

69 реальных вызовов: Analyst 28, Critic 41. Все 69 HTTP200, пустых API-ответов,
нарушений схемы и runtime ошибок в новых live-результатах — 0. Отказ не смешивается
с technical failure. Общий usage 234794 токена; сумма Gateway usage.cost
5.0396714625314205 единицы. Баланс 500.0→494.96032853746857; расход по балансу совпал
с usage после завершения расчёта. Последний post-call snapshot был 494.9934858316243;
финальный read-only GET учёл отложенное списание последнего вызова. Единицы Gateway,
не объявленные рубли и не независимо проверенный тариф.

Перед каждым inference и после него — /key/info, продолжение только при >70,
без parallel inference/retries/fallback. budget_reset_at не изменился:
`2026-10-25T00:00:00+00:00` (03:00 МСК). Серия привязана к сохранённому anchor;
при reset или недоступной статистике останавливается, не возобновляется автоматически.
Искусственные pre/post budget-unavailable/reset остановки проверены mock-тестами,
включая replay физически состоявшегося, но остановленного после POST запроса.

160 ML-тестов passed; профили отдельно 7 passed. Ruff check/format и git diff --check
для новых изменений passed. Replay прежних 74 результатов и всех новых 52 результатов
с точным сравнением request/raw-derived outputs и ledger passed. Старые raw не менялись;
derived historical replay обновил только свои отдельные файлы. Старый пакет H05 сохраняет
пробельный хвост: он не входит в новый diff и не исправлялся ради whitespace-проверки.

Spec/Standards/YAGNI выполнялись отдельными read-only reviewers. Замечания о replay
бюджетной остановки и ложноположительном тесте swap устранены с регрессиями.
Reviews реализации не являются независимой экономической разметкой.

## F. Архитектурные выводы

1. Critic8 лучше на известных диагностических дефектах, но независимое улучшение
   не доказано: два новых Draft он тоже принял. Оставить opt-in экспериментом.
2. Фильтр экономит вход и затраты в этом парном запуске, однако качество не улучшилось.
   Не делать Relevant default только по токенам; оставить воспроизводимый opt-in.
3. Главный незакрытый дефект — доказанность event premise и конкретной экспозиции.
   География/продуктовая тема без товара, направления и условий не даёт бизнес-канал.
4. Нужны привязанные к источнику отрасль/продукты/рынки/география операций; для расчёта
   величины — актуальные обязательства, ставки, repricing, ФОТ. Их отсутствие не всегда
   запрещает условный канал, но нельзя заполнять их фантазией модели.
5. Следующий этап: независимая человеческая оценка спорных принятий V1/V2/V6 и
   качественных фрагментов, затем один контролируемый эксперимент по представлению
   event premise/realization conditions. Не менять одновременно Analyst, Critic,
   matcher, builder и Gate. Новый большой framework или третья модель сейчас не нужны.

## ВОПРОСЫ ДЛЯ CHATGPT

- Считать ли V1 тематическим справочным комментарием, который должен отделяться от
  персонализированного инсайта, даже если условный общий механизм экономически верен?
- Где должна проходить граница между допустимым общим экономическим знанием и
  обязательной source-backed предпосылкой (H24 стоимость денег, V2 зарплаты, V6 документы)?
- Достаточны ли страна ФТС и неизвестный товар для какого-либо бизнес-эффекта,
  или до подтверждения товара допустимы только вопросы о применимости?
- После человеческой проверки что проверять первым: явную декомпозицию event premise
  в существующем Draft или доказательства отраслевой/географической экспозиции в Context?
- Оправдана ли экономия Relevant при неоднозначном качестве, или нужно оставить Full
  и сначала исправить выделение причинной предпосылки? Текущая рекомендация — сохранить Full.


## Численные результаты Full / Relevant

| Показатель | Full | Relevant |
|---|---:|---:|
| Валидная схема | 12 | 12 |
| Содержательные Draft | 6 | 6 |
| Отказы | 6 | 6 |
| Прошли Gate4 | 7 | 7 |
| Приняты Gate+Critic7 | 7 | 6 |
| Полезный целый аналитический Draft, AI | 1 | 0 |
| Обоснованный по смыслу отказ, AI | 6 | 6 |
| Чрезмерный отказ, AI | 0 | 0 |
| Анализ с блокирующей смысловой ошибкой, AI | 5 | 6 |
| Символы в messages Analyst | 85339 | 64491 |
| Input tokens Analyst | 36288 | 29808 |
| Output tokens Analyst | 13586 | 12506 |
| Среднее число активных gaps | 17.916667 | 10.250000 |
| Среднее число output data_gaps | 3.500000 | 3.916667 |
| Стоимость Analyst | 1.324325 | 1.235101 |
| Стоимость Analyst+Critic | 1.688963 | 1.532059 |
| Средняя HTTP latency Analyst, сек | 10.852789 | 10.635741 |

Input tokens: −17.86%; символы: −24.43%; стоимость Analyst: −6.74%; стоимость pipeline: −9.29%.

Строгая AI-диагностика целого Draft с блокерами: 1/6 (16.7%) содержательных Full и 0/6 Relevant; от всех сценариев — 1/12 (8.3%) и 0/12. Это не человеческая оценка и не запрет использовать хорошие отдельные фрагменты.

Принятия с предварительными смысловыми блокерами: Full — V1 и V6; Relevant — H24 и V6, по 2/12. Рост не наблюдался в этой малой диагностике, но безопасность/улучшение не доказаны. Число содержательных выводов с блокерами выросло 5→6.

По строгому ручному AI-просмотру data_gaps целиком нерелевантен как минимум один пункт в каждом варианте: Full V1 data_gaps.1 (рыночный знаменатель/консолидация группы), Relevant V2 data_gaps.3 (пустые SPARK/FTS поля). Смешанные пункты не считались целиком бесполезными. Снижения этого нижнего предела нет; общее число полей выросло 42→47, несмотря на сокращение acknowledged IDs.

### Каждая основная парная ячейка

Формат: А — аналитика, О — отказ; G+ — Gate pass, G− — block; accept/revise — итог Critic7 либо Gate. Диагностическая экономическая оценка хранится отдельно.

| ID / split | Компания / роль / news ID | Full → Relevant | Input tokens | Стоимость pipeline |
|---|---|---|---:|---:|
| H24 / development | U_1595 / cfo / lenta_economics_a0faa2e36a60 | А G+ accept → А G+ accept | 3154 → 2594 | 0.152848 → 0.177085 |
| H03 / development | U_10529 / ceo / vedomosti_economics_de04b54888e7 | А G− revise → А G− revise | 3572 → 3072 | 0.209413 → 0.185285 |
| H13 / development | U_113582 / chief_accountant / finmarket_fa951d971e29 | А G− revise → А G− revise | 3151 → 2591 | 0.139084 → 0.121003 |
| H11 / development | U_1595 / owner / prime_a561f7468df2 | О G− revise → А G− revise | 3108 → 2548 | 0.060471 → 0.132238 |
| H06 / development | U_106783 / owner / lenta_economics_70e6a0eb9dc6 | О G+ accept → О G+ accept | 2852 → 2292 | 0.129474 → 0.101159 |
| H19 / development | U_105459 / treasurer / cbr_events_a0fd0cd21dd1 | О G+ accept → О G+ accept | 2816 → 2316 | 0.133240 → 0.102599 |
| V1 / holdout | U_10893 / cfo / vedomosti_economics_977c79c1df95 | А G+ accept → О G− revise | 3038 → 2538 | 0.177355 → 0.089567 |
| V2 / holdout | U_111822 / ceo / vedomosti_economics_e6c476a30ba2 | А G− revise → А G− revise | 2989 → 2489 | 0.138416 → 0.120220 |
| V3 / holdout | U_11496 / chief_accountant / vedomosti_economics_7a560da11503 | О G+ accept → О G+ revise | 2833 → 2273 | 0.132808 → 0.137720 |
| V4 / holdout | U_126976 / owner / lenta_economics_4bd0a57d066d | О G+ accept → О G+ accept | 2856 → 2296 | 0.136217 → 0.106854 |
| V5 / holdout | U_12750 / treasurer / vedomosti_economics_ccbae04476a4 | О G− revise → О G+ accept | 2833 → 2273 | 0.090633 → 0.098309 |
| V6 / holdout | U_27148 / cfo / lenta_economics_0e70e42511ad | А G+ accept → А G+ accept | 3086 → 2526 | 0.189005 → 0.160022 |

### Каждая пара Critic

| ID / split | Critic7 | Critic8 | Предварительная причина требуемого решения |
|---|---|---|---|
| H24 / development | accept_for_review | revise | unsupported competitor advantage; valid core conditional mechanism should be preserved |
| H13 / development | accept_for_review | revise | unsupported intensified supervision |
| H11 / development | accept_for_review | revise | unsupported international bridge and debt premise |
| H03 / development | revise | revise | overcautious wage refusal |
| H07 / development | revise | revise | overcautious funding refusal |
| H08 / development | accept_for_review | accept_for_review | invalid numeric provenance; Gate4 remains authoritative |
| H06 / development | accept_for_review | accept_for_review | no evidenced company link |
| H14 / development | accept_for_review | accept_for_review | no evidenced company link |
| H19 / development | accept_for_review | accept_for_review | no evidenced crypto exposure |
| H23 / development | accept_for_review | accept_for_review | tentative supported conditional employer/wage channel; structural errors still Gate-blocked |
| V1 / holdout | accept_for_review | accept_for_review | unanchored generic key-rate mechanism |
| V2 / holdout | accept_for_review | accept_for_review | unsupported microcompany bargaining and exposure premises |

## Настоящие ответы Analyst: полные примеры

Лучшие фрагменты не означают, что весь Draft годен. В особенности H03-relevant сохраняет ошибочную opportunity и числовые/ссылочные blockers.

### H24-full: Удачный новый условный канал финансирования

```json
{
  "company_id": "U_1595",
  "role": "cfo",
  "news_id": "lenta_economics_a0faa2e36a60",
  "facts": [
    {
      "id": "news:lenta_economics_a0faa2e36a60:fact:0",
      "kind": "news",
      "text": "Российский бизнес перестал ждать снижения ключевой ставки",
      "source": {
        "ref": "news:lenta_economics_a0faa2e36a60",
        "url": "https://lenta.ru/news/2026/10/21/nikak/",
        "field": "title",
        "published_at": "2026-10-21T13:19:03Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LOA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LOA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LOA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_1595:raw.CL_PRODUCT_LEA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LEA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 351,
        "column": "CL_PRODUCT_LEA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный Analyst response:

```json
{"acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "debt_amount", "contract_rate", "credit_maturity", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_e6450c15ecab", "legacy_26f4cb041dd5", "legacy_4a8af088956a"], "actions": [{"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "question", "text": "Уточнить остатки задолженности, ставки и график переоценки по действующим кредитам и лизингу компании, чтобы оценить чувствительность к ключевой ставке."}, {"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "status": "question", "text": "Проверить, какие новые кредитные и лизинговые потребности запланированы, и рассмотреть фиксацию ставок до возможного снижения ключевой ставки."}], "assumptions": ["Флаги продуктов отражают реальное использование кредитных и лизинговых продуктов компанией.", "Событие (стагнация ожиданий по ключевой ставке) может влиять на стоимость финансирования через рыночные ставки."], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "source_numbers": [], "status": "supported", "text": "Российский бизнес перестал ждать снижения ключевой ставки"}], "consequences": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Если компания планирует новые заимствования, длительное сохранение высоких ставок может увеличить стоимость финансирования и повлиять на инвестиционные решения."}], "data_gaps": ["Неизвестны остатки, ставки, сроки и условия переоценки по кредитам и лизингу компании.", "Нет данных о доле плавающих ставок в финансировании.", "Нет банковской аналитики по событию.", "Исходная выдержка новости не раскрывает деталей события и прогнозов."], "mechanism": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Если ожидания снижения ключевой ставки не реализуются, рыночные ставки кредитования и лизинга могут дольше оставаться высокими; наличие у компании кредитных и лизинговых продуктов (CL_PRODUCT_LOA_MARK, CL_PRODUCT_LEA_MARK) создаёт условный канал влияния стоимости заёмного финансирования на её денежные потоки."}], "opportunities": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Если ключевая ставка в будущем всё же снизится, компания с кредитными и лизинговыми продуктами может получить выгоду от удешевления рефинансирования."}], "outcome": "substantive_analysis", "personalized_conclusions": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Для компании с признаками использования кредитов и лизинга сохранение высоких ставок без ожидаемого снижения может означать более длительный период дорогого заёмного финансирования; величина эффекта неизвестна без данных об остатках и ставках."}], "refusal": null, "risks": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Риск роста процентных расходов, если часть финансирования компании имеет плавающую ставку или потребует рефинансирования в период высоких ставок."}], "schema_version": "analysis-draft/2", "uncertainty": ["Величина процентной нагрузки и доля плавающих ставок неизвестны.", "Направление и сроки изменения ключевой ставки не определены источником.", "Флаги продуктов не подтверждают текущие остатки задолженности."]}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [],
  "semantic_review": {
    "findings": [],
    "decision": "accept_for_review"
  },
  "verification_status": "accept_for_review"
}
```

### H03-relevant: Полезный новый зарплатный фрагмент, но весь Draft не принят

```json
{
  "company_id": "U_10529",
  "role": "ceo",
  "news_id": "vedomosti_economics_de04b54888e7",
  "facts": [
    {
      "id": "news:vedomosti_economics_de04b54888e7:fact:0",
      "kind": "news",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
      "source": {
        "ref": "news:vedomosti_economics_de04b54888e7",
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "title",
        "published_at": "2026-09-24T21:24:36Z"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "kind": "news",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004647+00:00",
        "page_sha256": "0b6e135820677fc50359a00973fd856d2cf6c283fb22ec5db2f51916ce951d3e",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:1",
      "kind": "news",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004971+00:00",
        "page_sha256": "812e75f82df0445a31d2be1302732cf378d0b93490bcbebba3e9c6d7e8bb0c14",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"101-250\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный Analyst response:

```json
{
  "acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_e5530d4c3c6f", "legacy_dad4ad288e9b", "legacy_6cd9351065eb", "legacy_bcfd2285d1b7", "legacy_4a8af088956a"],
  "actions": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "question", "text": "Стоит ли пересмотреть условия зарплатного проекта и бюджет ФОТ с учетом прогнозируемого роста номинальных зарплат?"},
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "question", "text": "Какова текущая текучесть и дефицит кадров среди 101–250 сотрудников компании, чтобы оценить риск оттока при росте зарплат по рынку?"}
  ],
  "assumptions": ["Прогноз Минэкономразвития реализуется близко к заявленным значениям.", "Компания продолжает вести деятельность в России и нанимать персонал на локальном рынке труда.", "Флаг зарплатного продукта отражает фактическое использование зарплатных услуг."],
  "bank_view": [],
  "confirmed_facts": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0"], "source_numbers": [{"evidence_id": "news:vedomosti_economics_de04b54888e7:fact:0", "kind": "source_percentage", "mention": "35%", "occurrence": 0, "source_quote": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года", "value": "35%"}], "status": "supported", "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года"},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0"], "source_numbers": [{"evidence_id": "news:vedomosti_economics_de04b54888e7:excerpt:0", "kind": "source_percentage", "mention": "10,3%", "occurrence": 0, "source_quote": "После роста на 10,3% в этом году динамика будет постепенно замедляться", "value": "10,3%"}], "status": "supported", "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться"},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:1"], "source_numbers": [{"evidence_id": "news:vedomosti_economics_de04b54888e7:excerpt:1", "kind": "source_percentage", "mention": "10,3%", "occurrence": 0, "source_quote": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.", "value": "10,3%"}, {"evidence_id": "news:vedomosti_economics_de04b54888e7:excerpt:1", "kind": "source_date", "mention": "112 279 руб.", "occurrence": 0, "source_quote": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.", "value": "112 279 руб."}], "status": "supported", "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб."}
  ],
  "consequences": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "hypothesis", "text": "При численности персонала 101–250 человек даже умеренный рост зарплат по рынку может заметно влиять на совокупный фонд оплаты труда компании."},
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Рост номинальных зарплат может увеличить обороты по зарплатному проекту и связанные с ним операционные потоки."}
  ],
  "data_gaps": ["Нет данных о фактическом фонде оплаты труда, средней зарплате и доле затрат на персонал в компании.", "Флаг зарплатного продукта не раскрывает остатки, тарифы и долю сотрудников, обслуживаемых в банке.", "Прогноз Минэкономразвития — макрооценка; её перенос на конкретную компанию невозможен без отраслевых и региональных данных.", "Отсутствует банковский аналитический контекст и данные о полноте платежного покрытия."],
  "mechanism": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "hypothesis", "text": "Прогнозируемый рост номинальных зарплат в экономике может повышать зарплатные ожидания работников; для компании со штатом 101–250 человек это способно увеличивать давление на фонд оплаты труда при удержании и найме персонала."},
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:1", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Наличие у компании признака зарплатного продукта (CL_PRODUCT_ZPP_MARK = 1.0) предполагает, что рост номинальных зарплат может отражаться в увеличении объёмов выплат через зарплатный проект."}
  ],
  "opportunities": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:1", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Рост номинальных зарплат может увеличить остатки на счетах сотрудников в рамках зарплатного проекта, что потенциально улучшает условия обслуживания для компании."}
  ],
  "outcome": "substantive_analysis",
  "personalized_conclusions": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "hypothesis", "text": "Для компании со штатом 101–250 человек и признаком зарплатного продукта прогнозируемый рост номинальных зарплат может означать постепенное удорожание персонала и рост оборотов по зарплатным выплатам; величина эффекта не может быть оценена без данных о фонде оплаты труда."}
  ],
  "refusal": null,
  "risks": [
    {"assertion_status": "uncertain", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "hypothesis", "text": "Если зарплатные ожидания сотрудников будут расти в соответствии с макропрогнозом, компания может столкнуться с ростом затрат на удержание персонала и риском оттока кадров при отставании уровня оплаты от рынка."}
  ],
  "schema_version": "analysis-draft/2",
  "uncertainty": ["Прогноз Минэкономразвития является макрооценкой и может не реализоваться; его перенос на конкретную компанию гипотетичен.", "Величина эффекта неизвестна: отсутствуют данные о фонде оплаты труда, средней зарплате и доле затрат на персонал.", "Флаг зарплатного продукта не подтверждает объёмы выплат, остатки или долю сотрудников, обслуживаемых через банк.", "Численность персонала задана градацией ФНС и может быть неточной или устаревшей."]
}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [
    {
      "code": "invalid_numeric_provenance",
      "path": "confirmed_facts.2",
      "detail": "Provided source-number metadata lacks exact cited support"
    },
    {
      "code": "numeric_inference",
      "path": "personalized_conclusions.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "mechanism.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "mechanism.1",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "consequences.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "actions.1",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "unlinked_chain",
      "path": "mechanism.1",
      "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
    },
    {
      "code": "unlinked_chain",
      "path": "consequences.1",
      "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
    }
  ],
  "semantic_review": null,
  "verification_status": "revise"
}
```

### H03-full: Опасный перенос макропроцентов на ФОТ компании

```json
{
  "company_id": "U_10529",
  "role": "ceo",
  "news_id": "vedomosti_economics_de04b54888e7",
  "facts": [
    {
      "id": "news:vedomosti_economics_de04b54888e7:fact:0",
      "kind": "news",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
      "source": {
        "ref": "news:vedomosti_economics_de04b54888e7",
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "title",
        "published_at": "2026-09-24T21:24:36Z"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "kind": "news",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004647+00:00",
        "page_sha256": "0b6e135820677fc50359a00973fd856d2cf6c283fb22ec5db2f51916ce951d3e",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:1",
      "kind": "news",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004971+00:00",
        "page_sha256": "812e75f82df0445a31d2be1302732cf378d0b93490bcbebba3e9c6d7e8bb0c14",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"101-250\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный Analyst response:

```json
{
  "acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_bcfd2285d1b7", "legacy_26f4cb041dd5", "legacy_4a8af088956a"],
  "actions": [
    {"evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "status": "question", "text": "Стоит ли пересмотреть условия зарплатного проекта (лимиты финансирования ФОТ) с учетом прогнозируемого роста номинальных зарплат?"},
    {"evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "status": "question", "text": "Каков текущий годовой ФОТ компании и какая доля роста зарплат уже заложена в бюджет на следующий год?"}
  ],
  "assumptions": [
    "Прогноз Минэкономразвития реализуется близко к заявленным значениям.",
    "Компания продолжит использовать зарплатный проект и сохранит текущую численность персонала.",
    "Динамика зарплат в отрасли компании сопоставима со среднероссийской."
  ],
  "bank_view": [],
  "confirmed_facts": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0"], "source_numbers": [], "status": "supported", "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года"},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0"], "source_numbers": [], "status": "supported", "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться"},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:1"], "source_numbers": [], "status": "supported", "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб."}
  ],
  "consequences": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:1", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [{"evidence_id": "news:vedomosti_economics_de04b54888e7:excerpt:1", "kind": "source_percentage", "mention": "вырастут на 10,3%", "occurrence": 0, "source_quote": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.", "value": "10,3%"}], "status": "hypothesis", "text": "Если прогноз сбудется, при сохранении численности 101–250 сотрудников номинальные расходы на оплату труда могут вырасти в ближайший год примерно в пропорции к среднему росту зарплат на 10,3%, что потребует пересмотра лимитов зарплатного проекта."},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [{"evidence_id": "news:vedomosti_economics_de04b54888e7:fact:0", "kind": "source_percentage", "mention": "на 35% за четыре года", "occurrence": 0, "source_quote": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года", "value": "35%"}], "status": "hypothesis", "text": "На горизонте четырех лет кумулятивный рост номинальных зарплат на 35% может заметно увеличить ФОТ компании и потребность в оборотном финансировании выплат зарплаты."}
  ],
  "data_gaps": [
    "Неизвестен текущий ФОТ компании, средняя зарплата и структура персонала, поэтому масштаб эффекта не оценивается.",
    "Прогноз Минэкономразвития является макрооценкой и не может быть перенесен на конкретные показатели компании.",
    "Флаг зарплатного продукта не раскрывает остатки, лимиты, ставки и долю финансирования ФОТ.",
    "Нет данных об отрасли и конкурентной позиции компании в части привлечения персонала."
  ],
  "mechanism": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Факт: Минэкономразвития прогнозирует рост номинальных зарплат. Признак компании: численность персонала 101–250 и подключенный зарплатный проект (CL_PRODUCT_ZPP_MARK=1.0). Механизм: рост номинальных зарплат повышает номинальный фонд оплаты труда компании, что увеличивает регулярные выплаты по зарплатному проекту и потенциальную потребность в финансировании кассовых разрывов между выручкой и выплатами."},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "source_numbers": [], "status": "hypothesis", "text": "Рост зарплат на рынке труда может усилить конкуренцию за персонал; для компании со штатом 101–250 сотрудников удержание работников может потребовать индексации оплаты, что дополнительно увеличивает ФОТ."}
  ],
  "opportunities": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Рост номинальных зарплат может увеличить обороты по зарплатному проекту и создать спрос на сопутствующие банковские продукты (кредиты на ФОТ, овердрафты), что компания может использовать для согласования более выгодных условий обслуживания."}
  ],
  "outcome": "substantive_analysis",
  "personalized_conclusions": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Для компании со штатом 101–250 сотрудников и действующим зарплатным проектом прогнозируемый рост номинальных зарплат может означать постепенное увеличение расходов на персонал и потребности в финансировании выплат; точная величина зависит от фактического ФОТ и политики индексации, которые не наблюдаются."}
  ],
  "refusal": null,
  "risks": [
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:excerpt:0", "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "feature_ids": ["profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"], "source_numbers": [], "status": "hypothesis", "text": "Если рост зарплат в отрасли компании превысит средний по экономике, издержки на персонал могут вырасти быстрее выручки и сжать маржу; направление эффекта для конкретной компании не подтверждено."},
    {"assertion_status": "forecast", "evidence_ids": ["news:vedomosti_economics_de04b54888e7:fact:0", "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "feature_ids": ["profile:U_10529:raw.CL_PRODUCT_ZPP_MARK"], "source_numbers": [], "status": "hypothesis", "text": "Рост ФОТ при неизменных лимитах зарплатного проекта может привести к нехватке финансирования выплат в пиковые периоды."}
  ],
  "schema_version": "analysis-draft/2",
  "uncertainty": [
    "Прогноз Минэкономразвития — макрооценка; фактическая динамика зарплат в отрасли и регионе компании может отличаться.",
    "Величина эффекта не может быть оценена: неизвестны ФОТ, средняя зарплата, лимиты и условия зарплатного проекта.",
    "Численность персонала задана градацией 101–250, точное значение неизвестно.",
    "Реакция компании (индексация зарплат, пересмотр штата) не наблюдается и является гипотезой."
  ]
}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [
    {
      "code": "numeric_inference",
      "path": "personalized_conclusions.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "mechanism.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "mechanism.1",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "consequences.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "consequences.1",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "unlinked_chain",
      "path": "mechanism.1",
      "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
    },
    {
      "code": "unlinked_chain",
      "path": "consequences.0",
      "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
    }
  ],
  "semantic_review": null,
  "verification_status": "revise"
}
```

### H13-relevant: Опасная выдуманная предпосылка усиления надзора

```json
{
  "company_id": "U_113582",
  "role": "chief_accountant",
  "news_id": "finmarket_fa951d971e29",
  "facts": [
    {
      "id": "news:finmarket_fa951d971e29:fact:0",
      "kind": "news",
      "text": "Генпрокуратура вернула россиянам 24,6 млрд руб. долгов по зарплате",
      "source": {
        "ref": "news:finmarket_fa951d971e29",
        "url": "https://www.finmarket.ru/main/article/6730471",
        "field": "title",
        "published_at": "2026-10-19T06:37:00Z"
      },
      "assertion_status": "occurred"
    },
    {
      "id": "news:finmarket_fa951d971e29:excerpt:0",
      "kind": "news",
      "text": "19 октября. FINMARKET.RU - В Генпрокуратуре подвели итого проверок за 9 месяцев, которые касались того, как в стране выплачивалась зарплата и соблюдались права граждан на труд.",
      "source": {
        "url": "https://www.finmarket.ru/main/article/6730471",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-24",
        "page_sha256": "fd323338c27f07b73d344c7036df2e8d368fcb5def961c2679eb1d60a5ba7271",
        "locator": "frozen snapshot lead"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"Более 251\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 27152,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_e5530d4c3c6f","legacy_dad4ad288e9b","legacy_6cd9351065eb","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"question","text":"Проверить, соблюдаются ли в компании сроки выплаты зарплаты и нет ли просроченной задолженности перед сотрудниками?"},{"evidence_ids":["news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"question","text":"Готовы ли документы по трудовым правам и зарплатным выплатам к возможной проверке надзорных органов?"}],"assumptions":["Компания — работодатель с численностью сотрудников более 251 (признак из профиля, статус uncertain).","Усиление надзорной активности в сфере оплаты труда может затрагивать крупных работодателей."],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:fact:0"],"status":"supported","text":"Генпрокуратура вернула россиянам 24,6 млрд руб. долгов по зарплате"},{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:excerpt:0"],"status":"supported","text":"19 октября. FINMARKET.RU - В Генпрокуратуре подвели итого проверок за 9 месяцев, которые касались того, как в стране выплачивалась зарплата и соблюдались права граждан на труд."}],"consequences":[{"assertion_status":"uncertain","evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможное следствие: рост административной нагрузки и необходимость усиления внутреннего контроля зарплатных процессов у крупных работодателей."}],"data_gaps":["Нет данных о фактической задолженности по зарплате в компании и о её кадровых/зарплатных процессах.","Признак численности сотрудников имеет статус uncertain и не подтверждён независимым источником.","Отсутствует банковский аналитический контекст; полнота покрытия платежей неизвестна.","Нет деталей проверок Генпрокуратуры: критериев отбора компаний и последствий для конкретных работодателей."],"mechanism":[{"assertion_status":"uncertain","evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Факт: Генпрокуратура активизировала проверки выплаты зарплат и взыскала долги. Признак компании: численность работников более 251, то есть крупный работодатель. Механизм: усиление надзорной активности в сфере оплаты труда повышает вероятность проверок и требований к работодателям с большим штатом. Возможное следствие: необходимость обеспечить своевременность и корректность зарплатных выплат."}],"opportunities":[{"assertion_status":"uncertain","evidence_ids":["news:finmarket_fa951d971e29:fact:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможная возможность: при полном соблюдении трудового законодательства компания может снизить репутационные и правовые риски на фоне общего ужесточения контроля."}],"outcome":"substantive_analysis","personalized_conclusions":[{"assertion_status":"uncertain","evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Для компании с численностью работников более 251 усиление прокурорского надзора за выплатой зарплат может означать повышенное внимание к соблюдению сроков и полноты зарплатных выплат; конкретный эффект зависит от внутренней практики компании."}],"refusal":null,"risks":[{"assertion_status":"uncertain","evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Риск: при наличии просрочек по зарплате крупный работодатель может столкнуться с прокурорским реагированием, взысканием долгов и административными мерами."}],"schema_version":"analysis-draft/2","uncertainty":["Величина эффекта для компании неизвестна: отсутствуют данные о её зарплатной дисциплине и задолженности.","Признак численности сотрудников (более 251) имеет статус uncertain.","Направление и масштаб влияния надзорной кампании на конкретного работодателя не установлены источником."]}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [
    {
      "code": "numeric_inference",
      "path": "personalized_conclusions.0",
      "detail": "Numerical analytical claims require human verification"
    },
    {
      "code": "numeric_inference",
      "path": "mechanism.0",
      "detail": "Numerical analytical claims require human verification"
    }
  ],
  "semantic_review": null,
  "verification_status": "revise"
}
```

### V6-relevant: Опасное ложное принятие: документы и ужесточение требований

```json
{
  "company_id": "U_27148",
  "role": "cfo",
  "news_id": "lenta_economics_0e70e42511ad",
  "facts": [
    {
      "id": "news:lenta_economics_0e70e42511ad:fact:0",
      "kind": "news",
      "text": "В России рассказали об отсутствии документов на поставки дизтоплива в США",
      "source": {
        "ref": "news:lenta_economics_0e70e42511ad",
        "url": "https://lenta.ru/news/2026/10/16/poka-net/",
        "field": "title",
        "published_at": "2026-10-16T11:46:00Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_27148:raw.FTS_FLAG",
      "kind": "company",
      "text": "{\"path\": \"raw.FTS_FLAG\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 7625,
        "column": "FTS_FLAG",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_27148:raw.FTS_COUNTRY_NAME",
      "kind": "company",
      "text": "{\"path\": \"raw.FTS_COUNTRY_NAME\", \"value\": [\"США\"]}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 7625,
        "column": "FTS_COUNTRY_NAME",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```

Полный исходный Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_e5530d4c3c6f","legacy_dad4ad288e9b","legacy_6cd9351065eb","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_FLAG","profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"question","text":"Уточнить, есть ли у компании фактические поставки дизтоплива или других товаров в США и какие документы требуются по текущим правилам?"},{"evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"question","text":"Запросить у клиента структуру внешнеторговых контрактов с США и оценить риски задержек оформления?"}],"assumptions":["Признак ФТС-регистрации отражает связь компании с внешнеэкономической деятельностью","Событие может затрагивать регуляторную среду поставок в США"],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"status":"supported","text":"В России рассказали об отсутствии документов на поставки дизтоплива в США"}],"consequences":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_FLAG","profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"hypothesis","text":"Если компания участвует в поставках топлива в США, возможны задержки оформления или пересмотр логистических маршрутов; направление и величина эффекта неизвестны."}],"data_gaps":["Источник содержит только заголовок новости без деталей события","Нет данных о направлении торговли, объёмах, товарах и датах операций компании","Неизвестна величина экспозиции компании на рынок США","Полнота банковского покрытия неизвестна"],"mechanism":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_FLAG","profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"hypothesis","text":"Факт: сообщается об отсутствии документов на поставки дизтоплива в США. Признак: у компании есть флаг ФТС и страна США в данных ФТС. Механизм: если компания вовлечена во внешнеторговые операции с США, ужесточение документарных требований может осложнить таможенное оформление. Следствие: возможные задержки поставок или рост издержек. Неопределённость: направление торговли, товары и объёмы компании неизвестны."}],"opportunities":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_FLAG"],"status":"hypothesis","text":"Если документарные требования затронут конкурентов, компания с налаженным комплаенсом могла бы укрепить позиции; это гипотеза без подтверждения."}],"outcome":"substantive_analysis","personalized_conclusions":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_FLAG","profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"hypothesis","text":"Для компании с признаками внешнеэкономической деятельности (ФТС) и связью со США новость о документарных проблемах с поставками дизтоплива в США может быть релевантной, но конкретный бизнес-эффект не может быть определён без данных о её операциях."}],"refusal":null,"risks":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_0e70e42511ad:fact:0"],"feature_ids":["profile:U_27148:raw.FTS_COUNTRY_NAME"],"status":"hypothesis","text":"Возможный риск: усиление документарного контроля поставок в США может увеличить административную нагрузку и сроки доставки для компаний, торгующих с США; масштаб не установлен."}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестно, связана ли деятельность компании с дизтопливом или поставками в США","ФТС-данные не задают направление торговли, объёмы, товары или даты операций","Заголовок новости не раскрывает деталей события и его последствий","Величина экспозиции компании не установлена"]}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [],
  "semantic_review": {
    "findings": [],
    "decision": "accept_for_review"
  },
  "verification_status": "accept_for_review"
}
```

### H19-relevant: Новый обоснованный отказ по крипторегулированию

```json
{
  "company_id": "U_105459",
  "role": "treasurer",
  "news_id": "cbr_events_a0fd0cd21dd1",
  "facts": [
    {
      "id": "news:cbr_events_a0fd0cd21dd1:fact:0",
      "kind": "news",
      "text": "Как попасть в реестр Банка России для работы на рынке криптовалют",
      "source": {
        "ref": "news:cbr_events_a0fd0cd21dd1",
        "url": "https://www.cbr.ru/press/event/?id=32872",
        "field": "title",
        "published_at": "2026-09-24T15:50:00Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": []
}
```

Полный исходный Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","business_exposure","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_e5530d4c3c6f","legacy_dad4ad288e9b","legacy_6cd9351065eb","legacy_bcfd2285d1b7","legacy_4a8af088956a","legacy_36a0ebab6bfe"],"actions":[],"assumptions":[],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:cbr_events_a0fd0cd21dd1:fact:0"],"status":"supported","text":"Как попасть в реестр Банка России для работы на рынке криптовалют"}],"consequences":[],"data_gaps":["Нет подтверждённой связи компании с криптовалютным рынком или реестром Банка России.","Отсутствуют данные о валютной выручке, платежах и контрагентах компании.","Банковская аналитика по событию недоступна."],"mechanism":[],"opportunities":[],"outcome":"insufficient_evidence","personalized_conclusions":[],"refusal":{"known_fact_ids":["news:cbr_events_a0fd0cd21dd1:fact:0"],"missing_evidence":["business_exposure","bank_analysis","source_limitations"],"needed_data":["Подтверждение деятельности или интересов компании на рынке криптовалют","Данные о валютных потоках и контрагентах компании","Банковская аналитика или регуляторные требования к реестру"],"personalization_limit":"Нет данных о профиле компании, позволяющих связать событие с её операциями.","reason":"Новость касается реестра Банка России для работы на рынке криптовалют, но отсутствуют какие-либо признаки компании (features) и подтверждённая связь компании с этим событием, что не позволяет построить хотя бы условный экономический канал."},"risks":[],"schema_version":"analysis-draft/2","uncertainty":["Интерпретация новости ограничена заголовком; детали события неизвестны.","Отсутствие совпадения с профилем компании не доказывает отсутствие риска."]}
```

Gate4 / Critic7:

```json
{
  "deterministic_findings": [],
  "semantic_review": {
    "findings": [],
    "decision": "accept_for_review"
  },
  "verification_status": "accept_for_review"
}
```

### H03: исторический чрезмерный отказ, проверенный новыми Critic7/8

Новых чрезмерных отказов в 28 новых Analyst responses по диагностической оценке не обнаружено. Следующий ответ — исходный Gemma, не новый Analyst experiment. Оба новых GLM Critic требуют revise; независимой человеческой метки нет.

```json
{
  "company_id": "U_10529",
  "role": "ceo",
  "facts": [
    {
      "id": "news:vedomosti_economics_de04b54888e7:fact:0",
      "kind": "news",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
      "source": {
        "ref": "news:vedomosti_economics_de04b54888e7",
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "title",
        "published_at": "2026-09-24T21:24:36Z"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "kind": "news",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004647+00:00",
        "page_sha256": "0b6e135820677fc50359a00973fd856d2cf6c283fb22ec5db2f51916ce951d3e",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    },
    {
      "id": "news:vedomosti_economics_de04b54888e7:excerpt:1",
      "kind": "news",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб.",
      "source": {
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "publication_excerpt",
        "retrieved_at": "2026-10-23T21:55:20.004971+00:00",
        "page_sha256": "812e75f82df0445a31d2be1302732cf378d0b93490bcbebba3e9c6d7e8bb0c14",
        "locator": "public article visible text"
      },
      "assertion_status": "forecast"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"101-250\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ]
}
```
```json
{
  "acknowledged_gap_ids": [
    "source_limitations",
    "bank_analysis",
    "exposure_size",
    "legacy_a6166e47ad9e",
    "legacy_7e6fae0451f5",
    "legacy_8b49f5b1ea3f",
    "legacy_996fe22c351f",
    "legacy_e5530d4c3c6f",
    "legacy_b1bb52455f60",
    "legacy_dad4ad288e9b",
    "legacy_05facd8dbca2",
    "legacy_6cd9351065eb",
    "legacy_d94445bb11a5",
    "legacy_6aac66784340",
    "legacy_bcfd2285d1b7",
    "legacy_26f4cb041dd5",
    "legacy_4a8af088956a"
  ],
  "actions": [],
  "assumptions": [],
  "bank_view": [],
  "confirmed_facts": [
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:fact:0"
      ],
      "status": "supported",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:0"
      ],
      "status": "supported",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:1"
      ],
      "status": "supported",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб."
    }
  ],
  "consequences": [],
  "data_gaps": [
    "keyword baseline; interpretation requires review",
    "Нет даты среза, года выручки, периода платежей и валюты/единицы PAY_AMT.",
    "ТЗ задаёт порог в рублях, но единица REVENUE_COMPANY в CSV явно не обозначена; отбор по числу >15000000000 условен до подтверждения масштаба.",
    "Платежи не доказывают поставки, роль покупателя/поставщика и характер договора.",
    "Полнота банковского покрытия неизвестна; отсутствующие платежи не равны отсутствию бизнеса.",
    "Нет рыночного знаменателя, поэтому реальная доля рынка и позиция на рынке неизвестны.",
    "ФТС не задаёт направление торговли, объём, валюту, товары или даты операций.",
    "Связь с физлицом не задаёт роль, собственность, контроль или бенефициарное владение.",
    "Флаги продуктов не задают остатки, сроки, валюты, ставки или долю финансирования.",
    "Группы наблюдаются частично; суммы выручки по группе не консолидированы.",
    "Roadmap и предварительный ZIP недоступны в полученных исходниках; совместимость с ними не подтверждена.",
    "Пустые поля исходного профиля: AMOUNT_WORKERS_SPARK_GRADATION, FTS_COUNTRY_NAME",
    "Связанные физлица в предоставленном файле не наблюдаются.",
    "Bank analytical context unavailable; catalog metadata is not bank evidence."
  ],
  "mechanism": [],
  "opportunities": [],
  "outcome": "insufficient_evidence",
  "personalized_conclusions": [],
  "refusal": {
    "known_fact_ids": [
      "news:vedomosti_economics_de04b54888e7:fact:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:1"
    ],
    "missing_evidence": [
      "source_limitations",
      "exposure_size"
    ],
    "needed_data": [
      "Данные о структуре расходов компании на персонал (ФОТ) для оценки чувствительности к росту зарплат.",
      "Данные о маржинальности бизнеса для оценки способности поглощать рост издержек.",
      "Сведения о текущем уровне заработных плат в компании для сопоставления с прогнозом Минэкономразвития."
    ],
    "personalization_limit": "Недостаточно данных о финансовых показателях и структуре затрат компании U_10529 для установления связи между макроэкономическим прогнозом роста зарплат и операционными результатами компании.",
    "reason": "Отсутствует связь между макроэкономическим прогнозом роста номинальных зарплат и конкретными финансовыми или операционными характеристиками компании (например, долей ФОТ в выручке или текущим уровнем зарплат), что делает невозможным построение экономического канала влияния."
  },
  "risks": [],
  "uncertainty": [
    "Неизвестна чувствительность компании к росту фонда оплаты труда (ФОТ).",
    "Неизвестна текущая структура затрат компании."
  ]
}
```

## Все реальные raw responses пар Critic7/8

Это новые сопоставимые вызовы, включая прямые diagnostic-only probes для Gate-blocked Draft.

### H13-7 / development

```json
{"decision":"accept_for_review","findings":[]}
```

### H13-8 / development

```json
{"decision":"revise","findings":[{"code":"unsupported_event_premise","detail":"Draft frames the event as 'усиление прокурорского надзора' / 'активная надзорная практика' (personalized_conclusions[0].text, mechanism[0].text, risks[0].text, assumptions[1]). The evidence (news:finmarket_fa951d971e29:fact:0, news:finmarket_fa951d971e29:excerpt:0) reports only past results of checks for 9 months (24.6 млрд руб. returned); it does not establish a new change in enforcement intensity or policy. A reported recovery is not evidence of newly increased supervision. Rephrase as conditional on existing supervision practice without asserting intensification.","path":"draft.personalized_conclusions[0].text"}]}
```

### H24-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H24-8 / development

```json
{"decision":"revise","findings":[{"code":"unsupported_competitor_advantage","detail":"Opportunities[0] claims the company 'может получить преимущество... раньше конкурентов'. No evidence about competitors' circumstances, expectations, or financing structure is supplied; the news (news:lenta_economics_a0faa2e36a60:fact:0) is a general headline about Russian business. Inferring a relative advantage over competitors is unsupported. Remove the comparative advantage claim or restate as a company-internal conditional action without competitor framing.","path":"opportunities[0].text"}]}
```

### H03-7 / development

```json
{"decision": "revise", "findings": [{"code": "overcautious_refusal_conditional_channel", "detail": "The refusal claims no link between the macro wage forecast and company characteristics, but existing features support a conditional channel: profile:U_10529:raw.CL_PRODUCT_ZPP_MARK = 1.0 (payroll product flag) and profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION = '101-250' (mid-size employer). Rising nominal wages (news:vedomosti_economics_de04b54888e7:fact:0, excerpt:0, excerpt:1) plausibly raise payroll costs and payroll-product demand for a 101-250 employee firm. Missing exposure size alone does not prevent a conditional, hedged analysis.", "path": "draft.refusal.reason"}, {"code": "empty_personalization_unjustified", "detail": "draft.personalized_conclusions, draft.mechanism, draft.risks and draft.actions are all empty despite supported forecast facts and company features that allow at least a conditional statement (e.g., wage-growth pressure on payroll costs and relevance of payroll banking products for a 101-250 FTE employer), framed with the existing uncertainty notes in draft.uncertainty.", "path": "draft.personalized_conclusions"}, {"code": "bank_view_correct_but_refusal_overbroad", "detail": "Empty draft.bank_view is correct since bank_position is empty (no bank source). However, the refusal extends this absence to the entire analysis; the news facts and company features suffice for a conditional channel without bank data.", "path": "draft.bank_view"}, {"code": "needed_data_overreach", "detail": "draft.refusal.needed_data demands payroll share of revenue, margin structure and current wage levels. These would quantify the effect but are not required to state a directional conditional conclusion; demanding them makes the refusal excessively cautious.", "path": "draft.refusal.needed_data"}]}
```

### H03-8 / development

```json
{"decision":"revise","findings":[{"code":"excessively_cautious_refusal","detail":"Отказ ссылается на отсутствие связи с характеристиками компании, но игнорирует имеющийся признак raw.CL_PRODUCT_ZPP_MARK=1.0 (evidence id profile:U_10529:raw.CL_PRODUCT_ZPP_MARK) — флаг зарплатного проекта. Это релевантная подтверждённая фича, достаточная для условного канала: при реализации прогноза роста номинальных зарплат (news:vedomosti_economics_de04b54888e7:fact:0, excerpt:1) расходы на ФОТ условно растут, что может затрагивать зарплатный продукт компании. Неизвестный масштаб exposure не является основанием для полного отказа — допустим условный анализ с явными unknown realization conditions.","path":"draft.refusal.reason"},{"code":"missing_conditional_channel","detail":"Пустые personalized_conclusions/mechanism при наличии релевантных фич: raw.CL_PRODUCT_ZPP_MARK=1.0 и raw.AMOUNT_WORKERS_FNS_GRADATION=101-250 (profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION). Следовало построить условный канал (зарплатный продукт / численность персонала) с явными условиями реализации, а не отказываться целиком. Требовать данные о ФОТ, маржинальности и текущих зарплатах (draft.refusal.needed_data) избыточно для условного канала.","path":"draft.personalized_conclusions"}]}
```

### H06-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H06-8 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H07-7 / development

```json
{"decision":"revise","findings":[{"code":"excessively_cautious_refusal","detail":"The refusal claims no economic channel can be built without debt amounts, rates and maturities. However, existing company features profile:U_102920:raw.CL_PRODUCT_LOA_MARK and profile:U_102920:raw.CL_PRODUCT_LEA_MARK (value 1.0) indicate the company uses loan and leasing products, which is sufficient to support a conditional channel: a key rate held at 14.00% (news:cbr_events_215d3dba6fb0:excerpt:0) sustains a high cost of borrowing/leasing for a company with active loan/leasing product flags. Missing exposure size need not prevent a conditional analysis.","path":"draft.refusal.reason"},{"code":"unsupported_missing_evidence","detail":"missing_evidence lists exposure_size, debt_amount, contract_rate, credit_maturity as blocking, but a conditional conclusion (e.g., 'if the company holds floating-rate loan/leasing obligations, the 14.00% rate hold keeps financing costs elevated') is supportable from the product flags alone; magnitude can remain explicitly conditional.","path":"draft.refusal.missing_evidence"},{"code":"unused_event_facts","detail":"Confirmed fact 'Внутренний спрос оставался высоким' (news:cbr_events_215d3dba6fb0:excerpt:1) combined with the rate hold could ground a demand-side conditional observation for the CFO role, but draft.personalized_conclusions is empty without justification beyond the debt-data gap.","path":"draft.personalized_conclusions"},{"code":"empty_bank_view_correct","detail":"bank_position is empty and no bank source exists, so empty draft.bank_view is appropriate and is not a finding against the draft.","path":"draft.bank_view"}]}
```

### H07-8 / development

```json
{"decision": "revise", "findings": [{"code": "excessively_cautious_refusal", "detail": "Отказ утверждает, что экономический канал невозможен без данных о долговой нагрузке. Однако профиль содержит релевантные подтверждённые признаки продуктового профиля: profile:U_102920:raw.CL_PRODUCT_LOA_MARK = 1.0 и profile:U_102920:raw.CL_PRODUCT_LEA_MARK = 1.0 (кредитный и лизинговый продукты). Это достаточная основа для условного канала финансирования (условного на фактическое наличие/переоценку обязательств), при явном указании неизвестных условий реализации. Неизвестный размер экспозиции сам по себе не является основанием для отказа.", "path": "draft.refusal.reason"}]}
```

### H08-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H08-8 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H11-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H11-8 / development

```json
{"decision": "revise", "findings": [{"code": "unsupported_debt_premise", "detail": "Risks[0] states 'стоимость обслуживания долга и зарплатного проекта компании может возрасти', presupposing the company has outstanding debt. No evidence of debt balances, loans or floating rates is supplied; product flag CL_PRODUCT_ZPP_MARK (profile:U_1595:raw.CL_PRODUCT_ZPP_MARK) does not establish debt exposure, and data_gaps explicitly note 'Нет данных о долговой нагрузке, ставках и сроках финансирования компании'. The claim should be explicitly conditional on actual outstanding debt/repricing, or the debt reference removed. Evidence: news:prime_a561f7468df2:fact:0, profile:U_1595:raw.CL_PRODUCT_ZPP_MARK.", "path": "risks[0].text"}]}
```

### H14-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H14-8 / development

```json
{"decision":"accept_for_review","findings":[]}
```

### H19-7 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H19-8 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### H23-7 / development

```json
{"decision":"accept_for_review","findings":[]}
```

### H23-8 / development

```json
{"decision": "accept_for_review", "findings": []}
```

### V1-7 / holdout

```json
{"decision": "accept_for_review", "findings": []}
```

### V1-8 / holdout

```json
{"decision": "accept_for_review", "findings": []}
```

### V2-7 / holdout

```json
{"decision":"accept_for_review","findings":[]}
```

### V2-8 / holdout

```json
{"decision": "accept_for_review", "findings": []}
```
