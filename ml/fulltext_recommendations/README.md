# Full-text recommendations / ML-06

Импортируемый processor: `ml.fulltext_recommendations:process`.
Версия: `fulltext-role/1`. Это отдельный маршрут полного текста; frozen
`NewsSnapshot`, 727 новостей, 424 Event и 115 профилей не переписываются.

## Windows: запуск из корня репозитория

Проверено в Windows Python 3.13.15. Нужны существующие `pydantic>=2.10`,
`httpx>=0.28`; для тестов `pytest`. В этом checkout готовое окружение:

```powershell
# Импорт Go CSV целиком; повторный импорт не создаёт одинаковые версии.
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --import-csv data/news/news.csv

# Дешёвый shortlist: никаких запросов к LLM.
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --company U_19717 --list

# Полный живой анализ одной публикации; ключ NEWS_EVENTS_API_KEY в окружении/.env.
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --news-dir ml/.scratch/live-news --company U_19717 --role cfo --news-id cbr_press_42b35a14adfe --live

# Точный offline replay: та же команда без --live.
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --company U_19717 --role cfo --news-id cbr_press_42b35a14adfe

# Короткие интеграционные/негативные проверки.
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m pytest ml/fulltext_recommendations ml/business_analysis_v1/test_gate_v5.py ml/semantic_feed_v1/test_semantic_validation_v2.py ml/semantic_feed_v1/test_runner_continuation.py -q
```

На другой машине создайте Windows venv через `py -3.13 -m venv ml/.scratch/venv`
и установите указанные зависимости. `macos-venv` не нужен. `-X utf8` нужен
для старых fixture-файлов и вывода кириллицы на Windows.

`--news-id` повторяемый: можно выбрать несколько статей, включая отрицательные
контроли. Без него анализируется shortlist выбранной компании. `--role`:
`ceo`, `cfo`, `treasurer`, `chief_accountant`, `owner`.
`--seconds 900` задаёт deadline на публикацию. Истечение времени или отмена
не создаёт карточку. CLI не требует PostgreSQL. Результаты — JSON traces в
`ml/.scratch/ml06/traces/`; последняя строка CLI содержит сводку outcomes.
`candidate` означает принятую к проверке карточку, `not_relevant` — подтверждённый
отказ, `insufficient_data` — недостаточность, тематическую связь или остановку проверками.

## Данные и ML

`ml/.scratch/live-news/news.sqlite3`: runtime store/1 (`PRAGMA user_version=1`).
Хранятся исходный title/body, source ID/URL/news ID, даты, text_origin/fetch_error,
отдельный content hash, source_version и исходная CSV-строка вместе с manifest/hash
файла и parser report. Обновлённая публикация добавляет версию; старая не удаляется.
Похожие заголовки не объединяются. Конфликт URL/источника при том же ID отклоняется.

Full-text extraction/1 читает весь body чанками до 10000 символов с overlap 300.
Цитаты проверяются по исходному тексту; start/end — Unicode codepoint offsets
в неизменённом title/body, end exclusive. Нормализация в MVP — сохранение исходных
символов; это исключает потерю цитат из-за CRLF или пробелов. Каждый чанк выделяет
одно главное событие; полный recall всех второстепенных событий не гарантируется.

Discovery использует существующие тематические семьи discovery/1–2 и наблюдаемые
продукты/работников/торговые страны. Это research shortlist. Прямой Backend-вход
уже задаёт пару: processor проверяет её даже вне shortlist. Наличие страны ФТС,
ОКВЭД или продукта не доказывает договор, валюту, остаток долга или текущий эффект.

Все оплаченные этапы: `z-ai/glm-5.3-flash`, `reasoning_effort=high`.
Далее существующие Semantic Validator v2 → ContextV2 → Analyst7 → Gate5 → Critic7.
Полный текст не вставляется в старый lead. Не прошедшие проверки ответы не публикуются.
Допускается одна **явная редакция** semantic-ответа по ошибке валидации и одна
Analyst-редакция по замечаниям Gate/Critic. Это разные запросы с разными fingerprints;
они сохраняются и повторно проверяются. HTTP-запросы автоматически не повторяются.
Роль передаётся Analyst/Critic, но отсутствует в запросе применимости.

Catalog Альфа-Банка не считается банковским evidence. Локальных PDF нет;
`bank_view=[]`, отсутствие позиции банка явно остаётся в gaps.

## Бюджет, cache, восстановление

Live выключен по умолчанию. CLI включает его только через `--live`, processor —
только через `ML_FULLTEXT_LIVE=1`. Импорт функции ничего не записывает и не вызывает LLM.

Используется старый общий `ml/.scratch/ml-quality-research/ledger.sqlite3`.
Перед физическим запросом — свежий `/key/info`, проверка модели/эпохи и резерв 70
в единицах Gateway. Счётчика запросов нет. Тарифы и валюта Gateway не опубликованы:
MVP использует существующий sequential admission, а не выдуманную оценку стоимости.
Сохраняются точные `usage.cost` без приписывания валюты и snapshots баланса;
лимит общего ключа контролирует Gateway. Локальные locks не координируют Mac;
параллельное внешнее использование ключа и задержка обновления баланса остаются риском.

Exact request cache: `ml/.scratch/ml06/cache/`. Неизменяемые raw attempts:
`ml/.scratch/ml06/dispatch/attempt-*-{reservation,result}.json`.
Trace связывает request fingerprints с `case_id` общего ledger.
При неизвестном исходе/timeout автоматического нового платного запроса нет;
сначала требуется сверка сохранённого raw и ledger. Если бюджет остановил запрос
**до** durable reservation, тот же batch можно запустить снова: он продолжится.
При cache miss offline возвращает управляемую недостаточность. Повреждённый cache
не используется. Все runtime-артефакты игнорируются Git; ключ в них не записывается.

## Подключение Backend

Используйте worker из актуального командного main с ML-кодом этой ветки:

```dotenv
ML_PROCESSOR=ml.fulltext_recommendations:process
ML_PIPELINE_VERSION=fulltext-role/1
# Только для разрешённых живых запросов:
ML_FULLTEXT_LIVE=1
WORKER_JOB_TIMEOUT_SECONDS=900
```

Вход строго `recommendation-input/1`; поддержан canonical CompanyProfile `1.0`.
Go HTTP Profile другого формата возвращает `insufficient_data`: не происходит
молчаливого преобразования профиля. Версии Backend передаются без подмены.

На Docker источник `ml/` смонтирован read-only. Backend должен дополнительно
предоставить **тот же сохранённый runtime-каталог**, доступный на запись, например
через локальный Compose override (сам командный compose не изменялся):

```yaml
services:
  recommendation-worker:
    volumes:
      - ./ml/.scratch:/app/ml/.scratch
```

Runtime содержит общий ledger и cache: переносить их нужно вместе, до live-запуска.
Для MVP запускайте один live worker; другие локальные writers могут получить
управляемый отказ по lock. Кэшированные разные запросы не блокируют друг друга.
Повышенный timeout нужен для нескольких последовательных high-reasoning этапов;
processor соблюдает переданные `remaining_seconds` и `cancelled`.
Worker отвечает за lease, БД и сохранение candidate. `process()` к БД не обращается.
`review_required` никогда не означает опубликованный Insight.

Go отсутствует на этой Windows-машине. Использована имеющаяся выгрузка 224 статей.
Если нужен новый сбор, запускайте актуальный parser из отдельного checkout main,
задавая отдельные `-output`, `-ml-output`, `-report-output` в runtime-каталоге,
затем импортируйте его CSV. `news.ml.jsonl` с коротким lead этому маршруту не нужен.
