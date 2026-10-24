# ML MVP — передача команде (NE-09)

Готовый отслеживаемый пакет: **[fixtures/package.json](fixtures/package.json)**.
Back-1/Front могут читать его без установки Python, PostgreSQL и LLM.
12 кандидатов, реальные U_102920/U_10529/U_105459, **3 Gemma / 9 baseline**.
Не копировать в contracts/fixtures/insights: это другой тип, 0/12 полноценные Insight.
Порядок работы: [HANDOFF.md](HANDOFF.md); ограничения данных и публикации:
[DATA_USE.md](DATA_USE.md), [DELIVERY.md](DELIVERY.md).

После чистого clone нужен весь checkout, Python **3.13**; CSV организаторов,
bank PDF/OCR, секреты и старая .scratch не нужны. Создать окружение:

```powershell
py -3.13 -m venv ml/.scratch/delivery-venv
.\ml\.scratch\delivery-venv\Scripts\python.exe -m pip install -r ml/news_events_v1/requirements-tested.txt
```

Ниже замените `venv` на `delivery-venv`, если создали новое окружение. Установка
требует package index или wheel cache, воспроизведение работает offline.
На Unix: python3.13, venv/bin/python, `PYTHONPATH=services/py-ai/src:.`.
Новых зависимостей нет; Pydantic/HTTPX + стандартная библиотека, pytest/Ruff для проверок.
Детерминированный результат сверяется тестом с fixtures/package.json по JSON-содержимому;
путь output в данные не записывается. Output должен быть новым, чтобы сохранить evidence.

Готовый переносимый набор: `fixtures/candidates.jsonl` (12 исходных кандидатов,
три реальные ML-компании), `fixtures/events.jsonl` (два сохранённых принятых
NewsEvent одной публикации, необходимые для воспроизведения). Примеры взяты из NE-07, содержат 3 карточки
saved_extraction и 9 offline_baseline. Сохранены фактические model/prompt_version,
цитаты, URL и provenance признаков. Никакой новой банковской аналитики.

Из корня репозитория (существующий Python 3.13 + зависимости NewsEvent):

```powershell
$env:PYTHONPATH = 'services/py-ai/src;.'
.\ml\.scratch\venv\Scripts\python.exe -m ml.integration_v1.package --candidates ml/integration_v1/fixtures/candidates.jsonl --events ml/integration_v1/fixtures/events.jsonl --output ml/.scratch/ne09/reproduced
.\ml\.scratch\venv\Scripts\python.exe -m pytest ml/news_events_v1/tests ml/company_event_matching_v1 ml/integration_v1 -q
.\ml\.scratch\venv\Scripts\python.exe -m ruff check ml/integration_v1 ml/company_event_matching_v1 ml/news_events_v1
```

Output должен быть новым каталогом. Экспортёр пишет `package.json` (manifest,
candidates, compatibility) и неизменённые по содержанию карточки `candidates.jsonl`.
Manifest содержит SHA256 всех входов и схемы, число данных, происхождение и запрет
использования в published Insight. Compatibility содержит для каждой карточки
missing_required и пути ошибок настоящей модели Insight. Это диагностика
несовместимости, не альтернативный валидатор JSON Schema: отдельная JSON Schema
библиотека не добавляется. Перед проверкой модель должна точно генерировать
опубликованную схему. Все восемь штатных fixture Insight также проверяются моделью.

`export_package(candidates_path, events_path)` — единственный программный интерфейс.
Каждый candidate должен точно воспроизводиться существующим `rank` на текущих
727 новостях, 115 валидированных профилях и supplied NewsEvent. Дубликаты и любые
отличия отклоняются. Baseline воспроизводится только для публикаций без supplied
события. Для другого среза нужен согласованный snapshot/version; экспортёр NE-08
намеренно не является универсальным production import. Go-кластеров в текущем
срезе нет, поэтому пакет использует исходные publication IDs.

Ссылки на новости проверены сравнением с исходным snapshot и цитатами, без сетевых
запросов; доступность сайтов не проверялась. Evidence признаков сверяется повторным
получением карточки, включая source file/hash/row/column. Бизнес-гипотеза не становится
фактом. `saved_extraction` не означает автоматически Gemma для произвольного ввода:
смотрите processing.model; в приложенных примерах — сохранённая Gemma.

Контракты: [COMPATIBILITY.md](COMPATIBILITY.md). Выбор пути и задания команде:
[HANDOFF.md](HANDOFF.md). Спецификация и review: [VERIFICATION.md](VERIFICATION.md).
