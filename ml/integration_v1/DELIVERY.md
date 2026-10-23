# NE-09 — поставка и публикация

Цель закрыта поставкой существующего MVP, без новых ML-функций. Начальное состояние:
branch codex/ml-news-events-v1, HEAD 19bfa76; NE-07/NE-08 были untracked.
В локальный delivery commit входят только ml/company_event_matching_v1 и
ml/integration_v1: существующий matcher/CLI/tests/docs и integration verifier/tests/
compatibility/handoff + fixtures/package.json, candidates.jsonl, events.jsonl.
Новые fixtures — 12 кандидатов, три реальные компании, 3 Gemma / 9 baseline,
два обязательных saved NewsEvent одной публикации вместо прежних 17.
Полная .scratch и исходные organizer CSV/bank PDF/OCR не добавляются.

## Воспроизводимость и безопасность

README описывает чистую установку Python 3.13 из существующего pinned requirements,
реальные импорты ml.* и radar_ai.schemas через PYTHONPATH. Backend читает fixture
без Python. Tests сравнивают результат export_package с отслеживаемым package.json.
Хеши текстовых входов нормализуют CRLF→LF, политика явно указана в manifest.
Исторические raw SHA256 в NE-08 evidence не меняются: это другие, байтовые хеши
рабочих файлов. Ни исходные данные, ни схемы для исправления EOL не менялись.

Security verification: все индексированные файлы и изменённые blobs четырёх ранее
неопубликованных коммитов проверяются по private-key/provider-key/JWT signatures и
совпадению с реальными локальными значениями секретов, без вывода самих значений.
Новые fixtures отдельно проверяются на абсолютные локальные пути. Содержимое
пакета ограничено описанным в DATA_USE.md; отсутствие лицензии на публичную
redistribution не подменяется результатом secret scan. Проверка эвристическая,
не математическая гарантия отсутствия любого секрета.

## Review

Независимые Spec и Standards/Ponytail reviews нашли один общий blocker:
raw hashes зависели от LF/CRLF checkout. Исправлено canonical LF digest, добавлен
тест эквивалентного LF/CRLF пакета и перегенерирован tracked fixture. Новых
ML-функций/зависимостей не добавлено. Smoke/проверки записываются ниже по результату.

## Что будет опубликовано после отдельного разрешения

Сохранённая origin/codex/ml-news-events-v1 отстаёт на четыре исторических коммита:

- a2b90b9 — NE-04 preflight.
- aa14223 — bounded Gemma smoke.
- 3d7a2c3 — NE-05 experiment.
- 19bfa76 — NE-06 audit.

К ним добавляется новый локальный delivery commit; его SHA смотрите `git log -1`.
Команды ниже ничего не публикуют:

```powershell
git log --oneline origin/codex/ml-news-events-v1..HEAD
git diff --name-only origin/codex/ml-news-events-v1..HEAD
git log --oneline main..HEAD
git diff --name-only main...HEAD
```

Относительно локального main дополнительно присутствуют b476113, cab6b91,
461581f, aa82c0c (профили) и 590b430 (News→Events). То есть PR этой ветки в main
содержит также ранние ML/profile изменения, не только NE-09. Полный список файлов
предоставляет `git diff --name-only main...HEAD`; новый delivery commit затрагивает
только две перечисленные ML-директории. Исторические пути вне ml также проверяются.
Remote refs не обновлялись; реальное текущее состояние сервера неизвестно.

Рекомендуемый процесс: после подтверждения прав и отдельного разрешения на сеть/
публикацию обновить refs, согласовать с владельцем main включение профилей и ранних
NewsEvent-коммитов, проверить актуальный diff и открыть один review PR ML-ветки.
Не cherry-pick только delivery commit в main без зависимостей NewsEvent/profiles.
Не менять чужие backend/front/contracts, не force-push. Конфликты и пересечения с
новыми коммитами других участников можно оценить только после обновления refs;
по локальному diff функциональные изменения изолированы внутри ml, но PR затрагивает
существующую ML-документацию и профили. Публичная передача до разрешения DATA_USE
заблокирована, push/PR/merge в NE-09 не выполняются.

## Следующие действия команды

Back-1: protected demo candidate API + отдельная схема и production-off.
Front: помеченный candidate preview на fixtures, затем на Back-1 API.
Back-2: source context/очередь/хранение кандидатов и отдельный review→Insight gate.
Зависимости, acceptance и smoke — в HANDOFF.md. ML-разработка после этой передачи
останавливается; следующий шаг — сквозной пользовательский сценарий команды.

## Итоговая verification NE-09

- Чистый checkout из Git HEAD archive + индекс подготовленных файлов, без старой
  .scratch: **98 pytest PASS**, включая существующие Python Insight contract tests.
- Ruff check PASS; format check 17 Python files PASS. Новый EOL regression test
  подтверждает равенство пакета для LF/CRLF inputs. Точное равенство fixtures/package.json
  проверено тестом; 12/3 companies/3 Gemma/9 baseline; publishable Insight=0.
- Независимые Spec и Standards/Ponytail повторно подтвердили устранение EOL blocker;
  оставшихся блокирующих замечаний нет. Tests исполнял основной агент.
- Secret scan: 463 tracked/staged/history blobs, 4 pending historical commits;
  private-key/provider-key/JWT и реальные локальные secret values не обнаружены.
  Fixtures проверены на локальные абсолютные пути. Полный локальный report:
  ml/.scratch/ne09/security.json. Финальная история delivery commit проверяется после commit.
- Список каждого файла нового коммита (21), всех путей будущего PR к локальному main
  (90) и push к сохранённой remote-ветке: PUBLICATION_FILES.txt. Весь delivery и
  исторический diff к локальному main ограничен ml/. Состояние сервера не проверялось.
- Исходные новости/профили не изменены. Реальный Go/DB/Front E2E и доступность внешних
  URL не проверялись; права публичного распространения не подтверждены.
