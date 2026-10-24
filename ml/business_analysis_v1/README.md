# ML-03.1 — локальные аналитические черновики

Актуальное усиление проверки ML-03.2a, ограничения semantic review, диагностика Gateway и остановленные локальные серверы: [QUALITY_GATES.md](QUALITY_GATES.md).

`NewsSnapshot + проверенный NewsEvent + rank(profile) + role → build_context → analysis → deterministic verify + semantic critic → reviewed draft + trace`.

Компоненты: `contracts.py` (строгие Pydantic/JSON Schema), `engine.py` (чистая логика и два отдельных запроса), `__main__.py` (offline CLI), `evaluate.py` (контрольный набор, два replay-примера, форма оценки), `test_engine.py` (позитивные и негативные проверки). Новых зависимостей нет. Существующие ML-модули, P01 и неотслеживаемый runtime не изменены. База ветки — P01 `92210bf`, не Inspector.

## Воспроизведение

Из корня, существующим Python окружением:

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.evaluate
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1 --events ml/business_analysis_v1/fixtures/demo-1-event.jsonl --news-id cbr_events_215d3dba6fb0 --company-id U_102920 --role cfo --responses ml/business_analysis_v1/fixtures/demo-1-responses.json --output ml/.scratch/ml031-demo.json
ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/business_analysis_v1 -q
```

Output должен быть новым. CLI проверяет совпадение записанного контекста, модели и версии промпта; не имеет HTTP/API режима. Для второго примера выбрать `demo-2-*`, news `vedomosti_economics_de04b54888e7`, company `U_102920`, role `ceo`. Python API: `build_context(...)`, затем `run(context, complete)`; callable получает готовое тело запроса и возвращает JSON-строку. Ровно два вызова, без итераций исправления. Ошибки входа/ответа прекращают выполнение, успешный trace не создаётся.

## Доказательства и два примера

Оба события собраны существующим **offline baseline** из реального snapshot; это не новые ответы модели и не подтверждение семантической корректности extractor. Все ответы analysis/critic — **рукописные stubs**, не gold labels и не реальные Gemma результаты. Имя Gemma — целевая разрешённая модель запроса, происхождение ответа хранится отдельно.

1. Ставка × U_102920 × CFO: цитата публикации + наблюдаемые продуктовые признаки. Механизм — возможная передача изменения условий нового финансирования/рефинансирования в стоимость оборотного капитала; зависит от ставки и даты пересмотра договора. Это условная гипотеза, не утверждение об остатке долга или денежном эффекте. Действие — проверить бюджет и чувствительность cash flow.
2. Рынок труда × U_102920 × CEO: цитата новости + признаки workforce/зарплатного продукта. Механизм — возможный дефицит нужных профессий → затраты на найм → себестоимость/ограничение выпуска. Действие — проверить выпуск и инвестиционные приоритеты. Наличие зарплатного проекта не доказывает дефицита работников.

В `fixtures/demo-*-trace.json` сохранены точный контекст, запросы, ответы, источники, модель, версия, результаты обоих проверяющих этапов и финальный черновик. В обоих stub-примерах rule findings пусты и stub-критик принимает **для человеческого review**. Позиция банка недоступна. Структурный успех не подтверждает бизнес-качество.

## Контроль и качество

`fixtures/control.json`: реальные пары для релевантных, неоднозначных, прогнозных, неполных, unmatched и ограниченных профилей. Проверяемые свойства — ссылки, сохранение модальности и пропусков, отказ без признаков, отсутствие публикации. Bank available проверяется только синтетической цитатой в тесте; реального проверенного банковского отрывка нет. Набор и ожидаемые свойства сформированы исполнителем в ходе разработки, не независимый заранее замороженный контроль. Не использовать для заявления о качестве модели.

`fixtures/evaluation.json` хранит model/prompt version и отдельные поля ручной оценки: факты, персонализация, причинность, источники, шесть вопросов, неподтверждённые утверждения, корректность отказа. Значения пока `null`: нужен человек. Для сравнения версий сохранять отдельные каталоги outputs/оценок, не перезаписывать исходные записи.

Детерминированные проверки: точные цитаты фактов, неизменная модальность, существующие evidence/feature IDs, гипотетический статус выводов, наличие механизма, сохранение gaps, запрет численных аналитических выводов без review. Семантический критик отдельно проверяет противоречия, достаточность причинного объяснения, роль и шесть вопросов кейса. Его замечания не могут снять rule errors. `accept_for_review` никогда не означает publish.

Bank adapter принимает reviewed excerpt: `id, file, date, page, page_text, quote, event_type, stale`. Проверяет страницу, вхождение цитаты, тему, stale. Проверка подлинности исходного page_text — обязанность вызывающего адаптера/человека. Каталог PDF не является банковской позицией. OCR и реальные банковские тексты не копируются в Git. Не передавайте секреты в evidence или completion responses: trace по контракту содержит фактический текст; credentials/headers CLI не читает и не пишет.

## Совместимость Insight 1.0

| Draft | Возможное поле Insight | Ограничение |
|---|---|---|
| confirmed_facts | event/summary | Требуется адаптер и фактологический review |
| personalized_conclusions + mechanism | why_it_matters | Только после экспертного review |
| consequences, risks, opportunities | impact explanation | Нет impact score/direction |
| actions | actions | Это вопросы для проверки |
| bank_view | alfa_view | Пусто без реального материала |
| evidence IDs + sources | sources/feature_refs | Требуется преобразование идентификаторов |
| verification_status | нет прямого аналога | Draft не публикуется |

Нет подстановок confidence/impact и автоматического конвертера в production Insight. Строгие схемы доступны через `model_json_schema()`.

## Review и следующий шаг

Spec/Standards/YAGNI: самопроверка исполнителя, не независимое review. Только `ml/`, без переписывания matching, БД, Go/Front, HTTP-клиента или универсального оркестратора. Ограничения: правила не доказывают семантику; численные выводы намеренно консервативны; проверка роли в основном семантическая; реальная позиция банка и модельное качество не проверены.

ML-03.3c: opt-in live runner and balance policy supersede the old tariff/count blockers.
See [LIVE_RESEARCH.md](LIVE_RESEARCH.md) for measured results; earlier reports are historical.

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.live_smoke --live --run-id unique-run --ids quality-01 quality-02
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.replay_live ml/.scratch/ml-quality-research/unique-run
```

Live uses the existing Gateway and Gemma, environment proxies and TLS, no retries or fallback.
It reads `/key/info` before dispatch and after every physical attempt, stopping at remaining <=70,
unreadable statistics or a detected budget reset. This is post-call control, not a guarantee that
one request cannot cross 70. The durable ledger never resets and has no attempt count ceiling.
Run directories cannot be overwritten. Credentials, headers and error response bodies are not recorded.
Payloads require reviewed public news, anonymous IDs, matched company features and gaps only.
`--analyst-recordings DIR ...` freezes Analyst responses for Critic-only experiments, with explicit provenance.
The offline replay CLI also accepts one response after Gate rejection.
Analyst version 2 improved observed schema adherence but did not establish useful analysis.
Experimental Critic version 3 was rejected; exact requests remain in recorded attempts.


ML-03.4: [QUALITY_IMPROVEMENT.md](QUALITY_IMPROVEMENT.md) contains the paired Gemma/GLM study,
verbatim real examples and the measured recommendation: use GLM low-effort for development,
with Gate4, outcome-specific Critic and human review. Keep the model explicit:

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.live_smoke --live --model z-ai/glm-5.3-flash --cases ml/business_analysis_v1/fixtures/comparison-034.json --run-id unique-glm-run --ids quality-A1 quality-C1
```

[CONTRACTS_034.md](CONTRACTS_034.md) describes v2 outcomes, structured gap IDs, numeric provenance,
typed feature citations and v1 replay compatibility. This command uses the current development
suite; exact historical v4/v5/v6 requests remain in saved attempt records. It does not reproduce
the old comparison merely by reusing its dataset. No Insight is published automatically.

ML-03.5: для первичной независимой оценки откройте только
[HUMAN_REVIEW_PACKET_035.md](HUMAN_REVIEW_PACKET_035.md). Все человеческие метки пусты.
[QUALITY_CALIBRATION_035.md](QUALITY_CALIBRATION_035.md), ключ и summary раскрывают
модели и автоматику: читать после первичной оценки. Отчёт содержит процедуру
`human_review reveal` → ручная оценка Critic → `human_review compare`, полный инвентарь,
шесть точных примеров и результаты проверок. Подготовка полностью offline;
калибровка Gate/Critic ожидает человеческих меток.

ML-03.6: [CAUSAL_GROUNDING_036.md](CAUSAL_GROUNDING_036.md) содержит RCA, парные
Critic7/8 и Full/Relevant эксперименты, реальные ответы и бюджет. Оба варианта
остались opt-in: улучшение на holdout не доказано. `causal_research` использует
существующие Live/Ledger; `--live` обязателен, inference последовательный.
Replay не требует сети:

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.causal_research replay --run-id ml036-context-main
```

Для отдельного запуска используйте новый run-id. Сохранённый
`ml036-budget-anchor.json` блокирует автоматическое продолжение после budget reset.
После reset требуется явное возобновление эксперимента с проверкой условий;
не удаляйте anchor ради автоматического продолжения.
