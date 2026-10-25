# ML-06.2 — News Expansion & Alfa Research

Дата: 25 октября 2026, Europe/Moscow. Работа выполнена в ветке
`ml-06-2-news-research`, исходный HEAD —
`52f4d45a4d04ca657510b76e2bf65e3c771ebd9b`.
Код интеграции: `5db673c`; финальное уточнение prompt/7:
`876c73bd15da52762cd91b8561fc97568463aaa4`.

Два агента одновременно выполняли сбор новостей и подготовку Research;
root управлял Git, выполнял живые проверки и сводил результаты. Backend,
Frontend, PostgreSQL и публикация Insights не изменялись. Кандидаты имеют
`verification_status=review_required`, публикации не было.

## Новости

Frozen-корпус: 727 новостей, 424 Event, 115 профилей. До работы отдельный
полнотекстовый runtime содержал 224 публикации / 224 версии.

Использован неизменённый штатный parser из полученного через `git fetch`
`origin/main` — `3c5867948b92512d9dff145c16e29e02d47f35d1`, без merge.
Go в Windows отсутствует; запущен установленный Docker Desktop и собран
существующий Dockerfile. Запускался только parser, без PostgreSQL.

Интервал parser: **18 октября 10:15:58 — 25 октября 10:15:58 МСК**.
Точные UTC-границы находятся в parser report. `week` означает скользящие
168 часов от запуска, а не семь календарных дней. Ограничений числа страниц
или публикаций не задавали; попытка сбора сделана для всех девяти источников.

| Источник | Публикаций |
|---|---:|
| cbr_press | 4 |
| cbr_events | 5 |
| interfax | 25 |
| rbc | 30 |
| vedomosti_economics | 42 |
| prime | 100 |
| lenta_economics | 200 |
| finmarket | 20 |
| kommersant_economics | 0 — TLS handshake timeout |
| **Всего** | **426** |

CSV сохранён успешно, хотя parser вернул exit 1 из-за недоступности одного
источника. 426 строк имеют 426 уникальных ID, дубликатов ID внутри CSV нет.
Даты полученных публикаций: `2026-10-18T21:06:54Z` — `2026-10-25T07:10:00Z`.

Полнота текста: 425 `article`, 0 `feed_content`, 1 `feed_summary`,
0 `title_only`. У одной статьи RBC ошибка загрузки, сохранён анонс.
Body непустой во всех строках: минимум 18, медиана 1715, максимум 14792,
всего 1 034 852 символа. `article` не гарантирует чистое извлечение:
95 текстов содержат регистрационный boilerplate, преимущественно PRIME.
Тексты сохранены точно, без очистки или обрезания в legacy lead.

Начало интервала видно в лентах CBR и Ведомостей. Для пяти других СМИ
недельная история неполна или не подтверждена; RSS не доказывает сплошное
покрытие даже при `history_boundary_reached=true`.

Импорт выполнен существующим `ml.fulltext_recommendations --import-csv`:

| Метрика | Результат |
|---|---:|
| Новые news ID | 263 |
| Уже известные ID в CSV | 163 |
| Добавленные версии известных ID | 163 |
| Уникальных публикаций после импорта | 487 |
| Всего неизменяемых версий | 650 |
| Добавлено при повторном импорте | 0 |

Из 163 обновлений 162 отличаются только пробелами/CRLF, одно — содержанием
после нормализации пробелов. Byte-exact body намеренно имеет отдельный hash.
Importer дополнительно перестал создавать версии при изменении только
служебных метаданных и прежнем title/body; старые версии не переписываются.
Сохраняются news ID, URL, полный body, собственный content hash, исходная
CSV-строка с parser SHA256 и manifest/report. Похожие заголовки не объединяются.

Проверены точное совпадение body/URL/source ID, parser SHA256 тела, отсутствие
дублей при повторе и неизменность всех прежних 224 строк, включая manifest.
SQLite integrity: `ok`. Парсинг и импорт не выполняли запросов к LLM.
В корпусе представлены ставки/кредит, инфляция, труд, спрос, валюты,
нефть/топливо, торговля, налоги и регулирование; это тематическое покрытие,
а не доказательство применимости каждой новости к компании.

Артефакты локально:
`ml/.scratch/live-news/incoming/news.csv`, `news.ml.jsonl`,
`news.csv.report.json`; подробная статистика и provenance запуска —
`ml/.scratch/ml062-news/summary.json`, `FINDINGS.md`, `run.json`, `parser.log`.

## Alfa Research

Фактически найдены **9 из 9 PDF**, совпадающих с каталогом/manifest;
проверены SHA256 и число страниц. Извлечены все **64 страницы** с document ID
и номером страницы. Все исходные PDF остались побайтово неизменными.

Poppler, системный Tesseract и русский пакет отсутствовали. Поэтому исходный
`scripts/data/ocr_research.py`, требующий этих исполняемых файлов, не запускался.
Использован локальный PyMuPDF со встроенным Tesseract и rus+eng tessdata.
Скрипт извлечения и зависимости оставлены в игнорируемом runtime; зависимости
самого processor не расширены.

OCR всех страниц сохранён, но банковским evidence стали только три выдержки,
сверенные агентом с изображениями оригинальных страниц:

| Canonical reference | Дата документа | Проверенная тема / модальность |
|---|---|---|
| `alfa:key_rate_0911#p1` | 2026-09-11 | ключевая ставка / forecast |
| `alfa:macrostat_7m26#p1` | 2026-09-07 | рынок труда и ставка / opinion |
| `alfa:inflation_weekly_0831#p1` | 2026-09-02 | топливо и инфляция / opinion |

При нарушенном OCR-порядке колонок топливная выдержка транскрибирована по
оригинальному изображению. Исходный OCR оставлен в начале строки страницы;
дополнительные OCR/транскрипция приложены маркированными секциями к той же
странице. Hash страницы связывает всё это представление. Наличие цитаты в
таком тексте проверяется вместе с hash PDF, hash оригинального изображения
и локальной отметкой `visual_original`; один OCR не считается подтверждением.
Это AI-assisted сверка, не независимая человеческая рецензия.

Шесть слайдов имеют менее 100 OCR-символов. Непроверенные таблицы, графики
и числа из остальных страниц не используются как подтверждённые утверждения.
Обзор стали 2021 года сохранён как `stale=true`; его прогнозы не использованы.

Минимальный `ml.alfa_research.retrieve` выполняет тематический keyword retrieval
с ранжированием по дате и совпадению слов, без vector database. Проверяет темы
конкретной выдержки, а не только всего документа; различает топливо, золото
и сталь для commodity-сюжетов. Максимум две страницы на событие. Документы
позже даты новости исключаются, даты только с месяцем трактуются консервативно.
При отсутствии релевантной проверенной выдержки `bank_view=[]`.

Источник карточки содержит canonical ref, документ, страницу, дату,
SHA256 PDF/изображения/представления страницы и `historical=true`. Текст и
forecast/opinion должны точно совпадать с проверенным evidence; изменение
модальности отклоняется. Исторический банковский взгляд не объявляется текущим
ожиданием, фактом новости или наблюдаемой экспозицией компании.

PDF, OCR, изображения, цитаты, reviewed manifest и исследовательские тексты
остались локально в `data/alfa-research/` и `ml/.scratch/ml062-research/`.
В Git добавлены код и синтетические тесты, без реальных банковских выдержек.
Inventory и проверка неизменности: `ml/.scratch/ml062-research/summary.json`.

## ML и реальные проверки

Сохранён единственный API `ml.fulltext_recommendations:process`:
полный текст → Event → semantic company matching → опциональный Research →
существующие Analyst, Gate5, Critic7 → `insight-candidate/2`.

По умолчанию остаётся **`fulltext-role/1`**. Новый opt-in —
**`fulltext-role-alfa/1`**, CLI `--bank-research`, Analyst prompt/7,
Research context `alfa-reviewed-context/1`. Изменённые запросы имеют отдельные
fingerprints; извлечение/semantic requests могут использовать прежний точный
кэш. Gate5/Critic7 и контракты Business Analysis не ослаблялись.

Обработаны **10 новых уникальных публикаций**, выбранных через существующий
shortlist, включая семь экономических тем и отдельный нерелевантный контроль.
Итог последних вариантов: **2 candidate, 6 insufficient_data, 2 not_relevant**.
Принятые темы: `key_rate`, `commodity_prices`.

| company_id × news_id | Роль | Итог | Банковских цитат |
|---|---|---|---:|
| U_102920 × lenta_economics_a0faa2e36a60 | treasurer | candidate | 2 |
| U_19717 × lenta_economics_30a833718c65 | ceo | candidate | 0 |
| U_19717 × vedomosti_economics_b37454e1c524 | ceo | insufficient_data | 0 |
| U_102920 × lenta_economics_44ad8aeab2bc | ceo | insufficient_data | 0 |
| U_107248 × lenta_economics_26fbf47f7bc1 | ceo | insufficient_data | 0 |
| U_102920 × vedomosti_economics_4283e318cb5d | chief_accountant | insufficient_data | 0 |
| U_102920 × lenta_economics_a5de5b0d4446 | treasurer | insufficient_data | 0 |
| U_19717 × cbr_events_08aac01eeb6e | cfo | insufficient_data | 0 |
| U_107248 × lenta_economics_f3f87595fbc2 | cfo | not_relevant | 0 |
| U_111822 × cbr_events_e09305f50458 | chief_accountant | not_relevant | 0 |

Новая карточка U_102920 использует `alfa:key_rate_0911#p1` и
`alfa:macrostat_7m26#p1`. Её контекст, банковские цитаты и AI inference
разделены; Gate не нашёл нарушений, Critic принял для review. У нефтяной
карточки подходящей проверенной банковской выдержки нет — bank_view пуст.
Снижение ставки в Турции и студенческий конкурс не породили кандидатов.
Остальные отказы не превращались вручную в положительные результаты.

Дополнительно были два пилота на прежней новости CBR: CFO — отказ,
treasurer — candidate с одной банковской цитатой. Первые варианты выявили
сокращение цитаты, неподтверждённое ожидание снижения ставки и несовместимые
числовые метаданные. Эти ответы сохранены. Инструкции новых prompt уточнены:
полная дословная bank quotation, исходная модальность, отсутствие текущего
прогноза по исторической позиции; `source_numbers` в bank_view пуст, поскольку
существующий тип описывает числа новости. Числа в полной банковской цитате
проверяются её точным совпадением с evidence. Числовые выводы о компании
по-прежнему запрещены.

Всего **13 запусков вариантов**: 10 новых публикаций, два пилота и одна явная
редакция prompt для уже проверенной пары. Это 3 candidate, 8 insufficient_data,
2 not_relevant, включая ранние диагностические варианты; новая пара со ставкой
в таблице посчитана один раз по окончательному результату.

### LLM usage, бюджет и cache

- Модель во всех физических запросах: `z-ai/glm-5.3-flash`, reasoning `high`.
- 33 физических запроса: 10 Event, 10 semantic, 8 Analyst, 5 Critic.
  Все 33 завершились HTTP/model response `ok`; это не означает прохождения Gate.
- 201 199 токенов; сумма provider `usage.cost`:
  `5.67193004199965019`, валюта не указана.
- Свежая проверка Gateway перед dispatch, durable reservation в общем ledger,
  последовательные группы, без автоматического HTTP retry и без повторения
  прежних точных оплаченных запросов.
- Остаток Gateway перед работой: `492.5242025932266`; последний snapshot:
  `486.9592592424598` из 500, reset `2026-10-26T00:00:00Z`.
  Тариф/валюта не опубликованы; reported usage и изменение общего баланса
  не выданы за независимо сверенный расход в рублях.
- Обе новые карточки воспроизвелись офлайн: по 4 cache hit, 0 новых запросов.
  Все 33 новых точных запроса отдельно воспроизведены через cache с совпадением
  raw response, включая ранние версии prompt.
- До импорта воспроизведены 10 прежних ML-06 сценариев: 34 cache hit,
  все исходы совпали, новых запросов 0.

Подробные traces и результаты: `ml/.scratch/ml062/summary.json`, `plan.json`,
`results/`, `traces/`. Raw attempts/cache сохраняются в существующем
`ml/.scratch/ml06/`; ledger — `ml/.scratch/ml-quality-research/ledger.sqlite3`.

## Engineering и сохранность

104 smoke/regression tests прошли; один существующий Pydantic warning в
негативном тесте Gate5. После финального уточнения prompt дополнительно
прошли 29 targeted tests. Ruff check, Ruff format check и `git diff --check`
прошли. Проверяются также неверная страница/цитата/SHA, OCR-only evidence,
будущая дата, исторический статус, соседняя тема и изменение модальности.

Обе новые карточки прошли фактический offline `process()` и
`RecommendationInput` / `ProcessingResult.validate_for()` из текущего
`origin/main`. Контракт `recommendation-input/1` и candidate/2 совместимы;
это проверка worker boundary, не запуск очереди/БД в production.

Из 2819 исходных файлов сверены хэши: 2818 неизменны, включая оплаченные
responses, кэш, frozen-корпус, benchmarks и пользовательский `ml/.scratch.zip`.
Изменился только рабочий `dispatch/budgets.json` с последним snapshot баланса;
старые budget snapshots внутри immutable attempts сохранены. Все 1626 прежних
строк ledger побайтово по значениям совпали, добавлены 33 новые. Старые
224 строки новостного runtime не менялись. Все 9 PDF имеют прежние SHA256.

### Команды из корня репозитория

```powershell
# Каталог incoming должен существовать до запуска; не запускать второй parser.
docker build -t alpha-ml062-parser:3c58679 ml/.scratch/ml062-news/backend/services/go-api
docker run --rm --name alpha-ml062-news --entrypoint /app/parser --mount 'type=bind,source=C:/folder/Python/alpha_pokemons/ml/.scratch/live-news/incoming,target=/output' alpha-ml062-parser:3c58679 -storage csv -period week -output /output/news.csv -ml-output /output/news.ml.jsonl

# CSV mode отклоняет -report-output: используется автоматический news.csv.report.json.
& ml/.scratch/venv/Scripts/python.exe -X utf8 -m ml.fulltext_recommendations --import-csv ml/.scratch/live-news/incoming/news.csv

# Точный повтор принятой новой карточки, по умолчанию offline.
& ml/.scratch/venv/Scripts/python.exe -X utf8 -m ml.fulltext_recommendations --company U_102920 --role treasurer --news-id lenta_economics_a0faa2e36a60 --bank-research

& ml/.scratch/venv/Scripts/python.exe -X utf8 -m pytest ml/alfa_research ml/fulltext_recommendations ml/business_analysis_v1/test_gate_v5.py ml/semantic_feed_v1/test_semantic_validation_v2.py ml/semantic_feed_v1/test_runner_continuation.py -q
& ml/.scratch/venv/Scripts/ruff.exe check ml/alfa_research ml/fulltext_recommendations
& ml/.scratch/venv/Scripts/ruff.exe format --check ml/alfa_research ml/fulltext_recommendations

# Локальная assert-based сверка preservation, cache и реального Backend boundary.
& ml/.scratch/venv/Scripts/python.exe -X utf8 ml/.scratch/ml062/verify.py
```

Для разрешённых новых живых запусков CLI требует `--live`, processor —
`ML_FULLTEXT_LIVE=1`. Backend должен выбрать
`ML_PROCESSOR=ml.fulltext_recommendations:process` и
`ML_PIPELINE_VERSION=fulltext-role-alfa/1`, передав ту же версию во входе.
Нужны существующий canonical profile, полный body и сохранённые runtime
ledger/cache/reviewed manifest. Локальные PDF должны быть доступны read-only,
`ml/.scratch` — writable. Развёртывание, очередь, leases и сохранение в БД
остаются задачей Backend; в этой работе они не запускались.

Не выполнялись push, PR, merge, изменение main, PostgreSQL или публикация
Insights. Не добавлялись vector DB или второй processor. Не проводилась
независимая человеческая проверка качества карточек и всех таблиц PDF.
Ограничения: неполный RSS, один недоступный источник, boilerplate в части
текстов, только три подтверждённые банковские выдержки и всего десять новых
публикаций в E2E; готовность к unattended production этим не доказана.
