# Ночной Event Corpus

Рабочая папка VS Code восстановлена из Open Recent как `C:\folder\Python\alpha_pokemons`. Новую копию репозитория не создавали. Рабочая ветка `ml-night-event-corpus` ответвлена от обновлённого `origin/main` на `bd9d74f`. Предыдущая ветка `ml-06-3-coverage-demo` сохранена на `c8f4762`. До переключения она была на 26 коммитов впереди и на 29 позади нового main. Существующий `ml/.scratch.zip` оставлен на месте.

1. Прочитать [правила ML](../AGENTS.md), [ADR](ADR.md) и [спецификацию](SPEC.md).
2. Сверить [контракты](CONTRACTS.md) с текущими входами и [задачами](TASKS.md).
3. Начать с автономного прохода по снимку. Зафиксировать базовую совместимость до включения любого нового пути в работающий стек.
4. После сверки с исходным ТЗ утвердить правила качества, нормализации, планировщика и критерии ночной готовности. Затем расширять автономный проход по задачам.

Полный `EVENT_CORPUS_NIGHT_PIPELINE_SPEC.md` из исходного чата пока недоступен. Черновик использует текст ответа в чате, найденный локально `radar-architecture-comparison.md` и код обновлённого main. Схема сохранения, статусы и начальные пороги здесь являются проектными решениями. Точную копию исходного ТЗ этот черновик не заменяет.

Набор Matt Pocock подтверждён файлом `ml/semantic_feed_v1/MACOS.md` из ветки `ml-06-3-coverage-demo`. Локально доступны `grill-with-docs`, `grilling`, `domain-modeling`, `codebase-design`, `improve-codebase-architecture`, `to-spec`, `to-tickets`, `tdd`, `implement-spec`, `code-review`, `diagnosing-bugs`, `handoff`, `setup-matt-pocock-skills`, а также используемые в прошлой работе `writing-for-agents` и `wayfinder`. Спецификация и задачи ведутся локально по [прежнему процессу](../news_events_v1/docs/development-workflow.md). Навык с точным именем Mapbox не найден. Найденные одноимённые модули относятся к геокодированию geopy. Matt Pocock — подтверждённый набор, расшифровка «mapbox» остаётся предположением.

Быстрый отбор и проверка его качества описаны в [SCREENING.md](SCREENING.md). Агенту интеграции начать с [DEPLOY_HANDOFF.md](DEPLOY_HANDOFF.md).

Команды из корня проекта в PowerShell

```powershell
$python = 'ml/.scratch/venv/Scripts/python.exe'
& $python -X utf8 -m ml.night_event_corpus data/news-ml-snapshot/news.csv
& $python -X utf8 -m pytest --import-mode=importlib ml/night_event_corpus -q -p no:cacheprovider
```

Ветка продолжения — **ml-event-corpus-architecture** (прежнее имя ml-night-event-corpus, база 3d03c86). Сопоставление событий описано в [спецификации](event_matching/SPEC.md), команды и доступ — в [инструкции оператора](event_matching/OPERATIONS.md).
