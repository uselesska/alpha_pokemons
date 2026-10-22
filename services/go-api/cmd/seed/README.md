# cmd/seed — загрузка данных

Разово наполняет БД после миграций: CSV организаторов из `data/raw`, если там все три файла, иначе синтетика из `data/synthetic` (те же имена файлов и формат). Логика — в `internal/seed`.

В docker-compose запускается сервисом `seed` до старта `go-api`. Повторный запуск с теми же файлами ничего не делает: sha256 файлов и версия правил очистки сверяются с последней успешной загрузкой в `data_load_runs`. Данных нет совсем — пишет предупреждение и выходит с кодом 0, чтобы чистый `git clone` поднимался.

```bash
# из services/go-api, DATABASE_URL из .env.example
go run ./cmd/seed             # загрузить
go run ./cmd/seed -force      # перезагрузить те же файлы
go run ./cmd/seed -dry-run    # разобрать файлы и показать отчёт, без БД
go run ./cmd/seed -dataset synthetic -data ../../data
docker compose run --rm seed -force
```

Тестовые учётки создаются отдельным явным запуском после миграций; CSV при этом не загружаются:

```bash
# Задайте DEMO_AUTH_PASSWORD в .env (12–1024 байт), затем из корня репозитория:
docker compose run --rm seed -demo-users
# Или вне Docker из services/go-api (DATABASE_URL и DEMO_AUTH_PASSWORD уже экспортированы):
go run ./cmd/seed -demo-users
```

| Логин | Компания | Бизнес-роль | Права |
|---|---|---|---|
| `demo_cfo_1` | `U_9000001` | cfo | company_user |
| `demo_owner_1` | `U_9000001` | owner | company_user |
| `demo_treasurer_1` | `U_9000001` | treasurer | company_user |
| `demo_cfo_2` | `U_9000002` | cfo | company_user |
| `demo_cfo_3` | `U_9000003` | cfo | company_user |
| `demo_admin` | — | — | admin |

Пароль у новых тестовых учёток — `DEMO_AUTH_PASSWORD`. Значение не печатается. Пустой или короткий пароль отклоняется. Повторный запуск не меняет существующие учётки и пароли. Создаются только пользователи для демо-компаний; данные организаторов не изменяются. Профиль этих компаний есть и в фикстурах (`API_MOCKS=true`), и в синтетике (`API_MOCKS=false`, [data/synthetic](../../../../data/synthetic/README.md)) — одинаковый.

Загрузка идёт одной транзакцией (TRUNCATE + COPY): при ошибке в БД остаются прежние данные, запуск помечается `failed`. Полные данные организаторов — около 20 секунд.

## Что делается с кривыми данными

| Ситуация | Что делаем | Где видно |
|---|---|---|
| UTF-8 с BOM, Windows-1251 после Excel, разделитель `,` или таб вместо `;` | определяем по началу файла | `encoding`, `delimiter` в отчёте |
| Колонки в другом порядке, лишние колонки | сопоставляем по заголовку, лишние пропускаем | `extra_columns` |
| Нет необязательной колонки | NULL во всей колонке | `missing_columns` |
| Нет ключевой колонки (`SYNTHETIC_U`, `PAYER`…) | файл не грузим, загрузка падает | ошибка |
| Незакрытая кавычка, не то число полей | строку отбраковываем, остальной файл читаем дальше | `rejected` + `data_load_rejects` |
| Пусто, `nan`, `н/д`, `Не определено`, `ИНН не определён` | NULL | `empty`, `issues` |
| Флаги `1.0` / `1` / `true` / `да` | boolean; непонятное значение → NULL | `issues: invalid_flag` |
| Числа `1 234,5`, `1,234.5`, `1.2E7` | разбираем; отрицательная выручка или мусор → NULL | `issues` |
| Идентификатор не `U_<число>` / `F_<число>` | строку отбраковываем | `rejected: invalid_id` |
| Повтор `SYNTHETIC_U` с одинаковыми атрибутами | одна строка | `excluded: duplicate_id_identical` |
| Повтор `SYNTHETIC_U` с разными атрибутами (`U_428697`) | отбраковываем все версии | `rejected: duplicate_id_conflict` |
| ОКВЭД разной глубины, `1.11` вместо `01.11` | `okved_class` / `okved_subclass` / `okved_group`, ноль восстанавливаем | `issues: leading_zero_restored` |
| `FTS_COUNTRY_NAME` списком | массив `fts_countries` без повторов | — |
| `FTS_FLAG` противоречит списку стран | грузим как есть, отмечаем | `issues` |
| Платёж самой себе | не грузим | `excluded: self_payment` |
| Повтор пары плательщик → получатель | суммируем `pay_amt` и `pay_cnt` | `excluded: duplicate_pair_merged`, `payments.source_rows` |
| Сумма платежа пустая, кривая, отрицательная | строку отбраковываем | `rejected` |

Отчёт печатается после запуска и сохраняется в `data_load_runs.stats`; для каждого файла `rows_read = rows_loaded + rejected + excluded`.
