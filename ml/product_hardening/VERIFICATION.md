# P01 verification — 2026-10-23

## Scope и результаты

Изменены matching.checked/read_events, profile integration import, их regression tests и product_hardening docs. Callers перед изменением найдены через rg: matching CLI, integration.package, tests; profile integration используют offline verify_results и profile tests. Существующие fixtures/results не менялись. Нового runtime facade/API/queue нет.

- RED: 5 новых параметризованных regression cases (2 blank quote, 3 envelope conflicts) — 5 failed / 4 existing passed до изменения matching.
- GREEN: после исправления 76 тестов news_events/matching/integration passed.
- RED: новый subprocess package-import test — ImportError до исправления integration import.
- GREEN: 77 тестов news_events/matching/integration passed; profile tests отдельно — 7 passed.
- Общий прогон: 84 passed с `--import-mode=importlib` и socket connect/connect_ex/create_connection, заменёнными на AssertionError. Добавленная проверка nonnull storage metadata повышает итог до 85 (итог ниже).
- Fixtures integration: сохранённые реальные events, 12 candidates (3 saved_extraction, 9 baseline), exact package parity и все publishable_insights=0. 115 профилей проверяются load_profiles, 727 snapshot publications читаются existing fixtures/tests. Candidate tampering/duplicates отвергаются.
- Ruff check: news_events_v1, company_event_matching_v1, integration_v1 и изменённый company_profiles_v1/integration.py — PASS. Ruff format --check: первые три каталога — PASS; старые profile files целиком не переформатировались.
- git diff --check — PASS. Нет изменений вне ml/.

## Воспроизведение

Python: `ml/.scratch/venv/Scripts/python.exe`, Python 3.13.15. Зависимости профилей из committed requirements.txt установлены в ignored venv (pandas 3.0.1, numpy 2.3.5 и зафиксированные transitive packages). Установка скачивала пакеты PyPI; тесты/ML не выполняли внешних запросов. Git fetch также был сетевым действием по заданию.

```powershell
$env:PYTHONPATH='ml/company_profiles_v1;.'
ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib -q ml/news_events_v1/tests ml/company_profiles_v1/tests ml/company_event_matching_v1 ml/integration_v1
ml/.scratch/venv/Scripts/ruff.exe check ml/news_events_v1 ml/company_event_matching_v1 ml/integration_v1 ml/company_profiles_v1/integration.py
ml/.scratch/venv/Scripts/ruff.exe format --check ml/news_events_v1 ml/company_event_matching_v1 ml/integration_v1
git diff --check
```

Для network-denial прогона тот же pytest запускается через локальный ignored `ml/.scratch/p01-offline-tests.py`: socket.socket.connect, connect_ex и socket.create_connection заменены функцией, вызывающей AssertionError; profile directory добавляется к sys.path для старых script-mode tests. Это не изменение runtime. MockTransport tests проверяют schema/evidence failures, budget/retry/cache без реального шлюза. Subprocess import test импортирует только stdlib/profile contracts, HTTP в нём отсутствует.

## Ограничения проверок

Полный published batch verifier `verify_results.py --results ml/company_profiles_v1/results --data-dir data/raw` остановился на отсутствии results/manifest.json. Это не подменено успехом: schema validation всех115 профилей и unit tests успешны, но полная сверка batch с исходными миллионными CSV в P01 не подтверждена. Pipeline rebuild не выполнялся, results сохранены.

Первый общий pytest без importlib столкнулся с одинаковым именем test_pipeline.py; importlib разрешает это без переименования файлов. До установки зависимостей profile tests не собирались из-за отсутствия pandas. Эти проблемы окружения устранены для тестового запуска.

Не запускались Go/DB/deployment/browser tests, реальные LLM-запросы, paid evaluation и runtime нагрузка. Не проверено production качество и реальный shared budget enforcement. Предыдущие NE06 цифры — исторические результаты, не новая оценка модели.

## Review

Независимый Standards review (agent standards): подтверждённых замечаний нет; script/bare-event compatibility сохранена, существующий adapter переиспользован, code smells не обнаружены. Static review, собственный запуск тестов reviewer не делал.

Независимый Spec review (agent spec): замечаний, требующих исправления, нет; P01 scope соблюдён, P02/P03 не внедряются. Reviewer не подтверждает tests-first chronology и финальный verification report: это свидетельства исполнителя из запусков выше.

Ponytail self-review: три минимальные правки без новых зависимостей runtime/абстракций/схем. Подтверждённые случаи проверяются через существующие публичные read_events/rank и package import. Отсутствие semantic verification остаётся явно ограниченным, candidates не публикуются.

Итог финального network-denial прогона: **85 passed in 20.72s**. Повтор Ruff check/format и git diff --check после добавления compatibility case — PASS. Push, PR, merge и локальный commit не выполнялись; результат оставлен для просмотра в рабочем дереве ветки P01.
