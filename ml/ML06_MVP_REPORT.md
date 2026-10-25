# ML-06 — Working Full-Text ML MVP

2026-10-25, Windows, Python 3.13.15. Рабочий маршрут реализован и проверен
на настоящем GLM high. Получены **5 ролевых candidate/2 по трём экономическим
темам**. Они имеют `review_required`; опубликованных пользовательских Insights нет.

## Запуск

Из `C:\folder\Python\alpha_pokemons`:

```powershell
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --news-dir ml/.scratch/live-news --company U_19717 --role cfo --news-id cbr_press_42b35a14adfe --live
```

Уберите `--live` для точного offline replay. Весь выбранный корпус и все десять
ролевых заданий повторно воспроизведены без платных запросов. Полные команды
импорта, shortlist, batch, тестов и подключения описаны в
[README](fulltext_recommendations/README.md).

Runtime уже импортирован. На другой машине сначала:

```powershell
& .\ml\.scratch\venv\Scripts\python.exe -X utf8 -m ml.fulltext_recommendations --import-csv data/news/news.csv
```

Нужны Python 3.13, Pydantic и HTTPX. Проверенное Windows-окружение сохранено;
`macos-venv` не используется. Go отсутствует, новый сбор не запускался.
Использована существующая выгрузка; установка Go не блокировала ML.
Для отдельной проверки JSON Schema локально установлен jsonschema 4.26.0;
production processor его не импортирует.

## Git и восстановление

Исходный Windows checkout: `ml-04-3-semantic-feed`, HEAD `3d6753e`.
Единственный исходный untracked-файл — `ml/.scratch.zip`; он сохранён.
После `git fetch origin` подтверждена ML-04.5:
`310eac3dfe778c9ad59e25bb2049a663ff28a83e`.
От неё создана `ml-06-working-mvp`; main не сливался и не изменялся.

Коммиты реализации:

- `94541fa` — импорт, отдельный full-text route, processor, CLI и первые тесты.
- `1335865c18f39fafd70b17445ffc83f653b3e904` — live-приёмка,
  исправление блокировок replay, явные редакции и документация.

Все изменения исходников находятся в `ml/`. Добавление `ml/__init__.py`
устранило двойной импорт классов `ContextV2` при pytest: без него существующий
Gate5 ошибочно видел другой Python-класс и выдавал `missing_gaps`.
Сами доказательные правила Gate4/Gate5 не ослаблялись.

С архивом сверены **1582 исходные строки ledger и 4816 исторических файлов**:
нет изменённых или отсутствующих. Frozen 727 новостей, 424 Event и 115 профилей
сохранены. Повторный импорт runtime дал `added=0`, `versions=224`.

На Windows присутствуют 60 semantic-cache entries ML-04 и ledger до 1582.
Три поздних Mac Analyst-ответа ML-04.4 известны из закоммиченного отчёта,
но их original raw/ledger additions здесь отсутствуют, в ZIP тоже не найдены.
Они не запрашивались повторно. Gate5 проверен на сохранённых fixture-копиях
ответов и отрицательных мутациях; наличие fixture не выдаётся за перенос raw.

Windows новые attempt IDs 1583–1626 локальны для этой копии ledger. Mac-отчёт
тоже использует 1583–1585 в своей отдельной копии: при будущем объединении
нельзя сливать записи только по integer ID. Нужны run_id, host и exact request
fingerprint. История Mac не реконструировалась вымышленными строками.

## Реальные данные

Runtime news store/1 хранит **224 публикации, 677872 символа body**:

| Источник | Публикаций |
|---|---:|
| Interfax | 27 |
| CBR events / press | 1 / 1 |
| Ведомости | 20 |
| РБК | 30 |
| Прайм | 100 |
| Лента | 40 |
| Финмаркет | 5 |

222 записи помечены parser как `article`, две — `feed_summary`.
Эти две не переименованы в полные статьи. Используется `news.csv.body`,
не короткий lead из `news.ml.jsonl`. Исходный CSV и frozen benchmark не изменены.

Store: `ml/.scratch/live-news/news.sqlite3`. Отдельно сохраняются source identity,
source_version, content hash, полный текст и original CSV manifest/строка.
Новые версии дописываются; семидневная очистка parser не удаляет runtime-историю.
Сходство заголовков не используется для склейки.

## Выполненная партия

Это целевая MVP-проверка, не новый benchmark и не независимая оценка качества.
Пары выбирались по наблюдаемым признакам и разным темам, включая отрицательные
контроли. Полного News × Company декартова произведения не было.

| Показатель | Факт |
|---|---:|
| Импортированные публикации | 224 |
| Обработанные уникальные новости | 7 |
| Успешные full-text извлечения / Event versions | 7 / 7 |
| Уникальные пары компания–новость | 9 |
| Задания с учётом роли | 10 |
| Supported conditional | 5 ролевых / 4 уникальные пары |
| Thematic needs evidence | 3 |
| No match | 2 |
| Принятые Analyst/Critic карточки | 5 |
| Outcome candidate / not_relevant / insufficient_data | 5 / 2 / 3 |

Примеры конечных результатов:

| Компания | News ID | Роль | Результат / тема |
|---|---|---|---|
| U_19717 | cbr_press_42b35a14adfe | CFO | candidate: ключевая ставка |
| U_19717 | cbr_press_42b35a14adfe | CEO | candidate: та же применимость, другие вопросы |
| U_19717 | finmarket_c76d5f2efb80 | CEO | candidate: условный сценарий розничных цен на топливо |
| U_102920 | cbr_press_42b35a14adfe | Treasurer | candidate: условное планирование финансирования |
| U_107248 | lenta_economics_93515bdd98c1 | CEO | candidate: рынок труда / планирование оплаты |
| U_111822 | interfax_0938f5898c89 | Chief Accountant | not_relevant: разлив нефти у пляжей ОАЭ |
| U_19717 | interfax_03cb20e418ea | CFO | thematic: налоговый проект не доказывает статус плательщика |
| U_19717 | prime_1229aac323cf | CFO | thematic: страна ФТС не доказывает валюту |
| U_102920 | prime_4957c6a0c002 | CFO | not_relevant: британская рыболовная отрасль |
| U_102920 | lenta_economics_93515bdd98c1 | CFO | thematic, карточка не принята |

При смене CFO → CEO проверено равенство исходных facts и semantic decision,
а управленческие actions различаются. Оба ответа получены окончательным
fulltext Analyst prompt/4, при одном Event и одной применимости.

Три принятые темы: `key_rate`, `commodity_prices`, `labour_market`.
Отсутствие релевантности и thematic не маскируются под принятую аналитику.
Полные метрики, механизмы, пути traces, результаты проверки worker и hashes:
[live-evaluation.json](fulltext_recommendations/reports/live-evaluation.json).
Полные candidate JSON доступны локально в `ml/.scratch/ml06/verified-candidates/`.

## Pipeline и проверки источников

Full-text News → отдельный Event/1 → company-aware shortlist → GLM high
Semantic → Validator v2 → ContextV2 → Analyst7 → Gate5 → Critic7 → candidate/2.

Чанки до 10000 символов, overlap 300; исходный текст сохраняется без
нормализации, меняющей символы. Offset вычисляется кодом и проверяется
по оригинальному title/body. Полный хвост >60000 символов проверен тестом.
Facts сохраняют модальность, событие — предмет, юрисдикцию и временной статус.
Исходные URLs и source identities передаются в итоговую карточку.

Сначала реальные ответы блокировались неверными evidence IDs и числами в
аналитической прозе. Critic также остановил неверное направление эффекта
сохранения ставки и редакционный плейсхолдер. Эти ответы сохранены; они
не исправлялись задним числом и не выдаются за успешные.
Исправлен versioned prompt, предусмотрена одна явная доработка по замечаниям.
Каждая редакция имеет отдельный exact fingerprint и проходит те же проверки.
Нет обхода Gate или автоматического принятия Critic-отказа.

Список работников не превращён в точное число, продукт — в сумму долга,
зарубежная страна — в валюту, прогноз — в закон. Направления рисков и эффекты
остаются условными, финансовый размер не вычисляется.

Локально найден только `data/alfa-research/catalog.json`; PDF и извлечённые
страницы отсутствуют. Подтверждённого банковского фрагмента нет.
Позиция банка не выдумана, `bank_view=[]`, отсутствие evidence обозначено в gaps.

## Запросы, деньги и replay

**44 физических запроса**, все `z-ai/glm-5.3-flash`, все high reasoning:

| Этап | Запросов |
|---|---:|
| Full-text Event | 7 |
| Semantic, включая явные редакции | 12 |
| Analyst, включая разработку prompt и редакции | 14 |
| Critic | 11 |

Всего **274449 токенов**. Точная десятичная сумма `usage.cost` из оригинальных
raw API response text: **7.47579740677341019**.
Валюта API не указана; рубли/доллары этой сумме не приписываются.
Свежий `/key/info` после завершения:

- spend: `7.4757974067734`;
- max_budget: `500.0`;
- remaining: `492.5242025932266`;
- reset: `2026-10-26T00:00:00Z`, то есть 26 октября 03:00 Москвы.

Все 44 raw attempts и 44 exact cache entries сохранены. Итоговые 10 заданий
воспроизведены offline с **нулём новых inference requests**. Старые caches и
ledger сохранены. Исправлен только отрицательный floating-point zero в балансе
Gateway (`−7×10⁻¹⁵`): реальные отрицательные значения по-прежнему отвергаются.

Тарифы, валюта и формальная поддержка reasoning_effort отсутствуют в metadata.
Реальные ответы GLM high получены с `finish_reason=stop` и reasoning usage.
Используется существующий последовательный admission по свежему балансу >70,
не ложный cost upper bound. Серверный лимит ключа остаётся общим; локальный
lock не защищает от Mac и других внешних пользователей, баланс может обновляться
с задержкой. Это ограничение денежного контроля не скрывается.

## Smoke и интеграция Backend

**94 теста PASS**, Ruff PASS, `git diff --check` PASS.
Один унаследованный warning Pydantic в отрицательном тесте Gate5, ошибок нет.
Проверены импорт, сохранение full body, источники/offsets, company identity,
conditional/thematic/no_match, Critic refusal, cache integrity, отмена, budget stop
до отправки и resume, таймаут после отправки без повторной оплаты.

Через реальные `contracts.py` и `processing.py` из командного `origin/main`
проверены импорт `ml.fulltext_recommendations:process`, envelope, facts, роль,
source identity и execution в отдельном Windows spawn-процессе. Четыре
положительные пары прошли `insight-candidate-v2.schema.json` (Draft 2020-12)
и `.validate_for(job)` worker; отрицательная вернула `not_relevant`.
Cached spawn: около 1,3 секунды на пару, без LLM и PostgreSQL.
Worker-код был прочитан из Git и помещён только в ignored verification folder;
командные файлы не менялись.

Processor возвращает только candidate/not_relevant/insufficient_data, не пишет
в PostgreSQL и не создаёт опубликованные Insights. Секрет не найден в 180 новых
source/runtime-файлах при проверке по фактическому значению ключа; значение
не печаталось. Runtime/raw/cache/PDF не включаются в Git.

Backend для подключения должен:

1. Использовать актуальный worker main вместе с `ml/` этой ветки.
2. Задать `ML_PROCESSOR=ml.fulltext_recommendations:process`,
   `ML_PIPELINE_VERSION=fulltext-role/1`.
3. Передавать canonical профили `1.0` и настоящие immutable version IDs.
   Go HTTP Profile другого формата не преобразуется молча.
4. Сохранить общий ledger/cache и предоставить writable runtime mount поверх
   read-only source mount; пример Compose override есть в README.
5. Для live задать ключ, `ML_FULLTEXT_LIVE=1` и достаточный
   `WORKER_JOB_TIMEOUT_SECONDS` (рекомендовано 900 для последовательных этапов).

## Оставшиеся ограничения

PostgreSQL/Docker deployment и публикация Insights в этой задаче не запускались.
Сохранение candidate в БД остаётся ответственностью существующего worker.
Живой сбор Go не проверен: Go отсутствует. Полный batch 224×115 не выполнялся;
выбранная партия доказывает работоспособность, а не полноту покрытия.
Один чанк выделяет главное событие; recall второстепенных событий не измерен.
Legacy Validator v2 не является универсальным доказательством экономической
истинности: semantic и Critic остаются AI-assisted, независимой человеческой
оценки нет. Все карточки требуют review. Старые большие suites и широкий
benchmarking отложены; короткие проверки источника, компании и денег выполнены.

PR и merge не создавались. Коммиты находятся в собственной ML-06 ветке.
