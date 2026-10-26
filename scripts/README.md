# scripts — вспомогательные скрипты

Готовые скрипты:

| Скрипт | Что делает |
|---|---|
| `data/check_data.py` | Проверить файлы организаторов по `data/manifest.json`: наличие, sha256, заголовки CSV; `--rebuild` пересобирает манифест |
| `data/ocr_research.py` | OCR 9 PDF аналитики (сканы) в `data/alfa-research/text/*.md` с маркерами страниц; нужны `pdftoppm` и tesseract с `rus` |
| `reconcile-postgres-branch.py` | Проверить и при `--apply` согласовать старую БД ветки postgres с миграциями объединённой main, без удаления данных; [инструкция](../docs/data-model/fulltext-pipeline.md) |
| `test-postgres.py` | Go integration tests в изолированных схемах локального Compose PostgreSQL; читает настройки Compose без вывода пароля: `python3 scripts/test-postgres.py`; флаг `--python` запускает Python suite тем же интерпретатором |
| `snapshot-news.sh` | Выгрузить новости из БД docker compose в резервный снапшот `data/news-snapshot` (заголовок, анонс, ссылка): `bash scripts/snapshot-news.sh [-days 30]` |
| `snapshot-ml-news.sh` | Собрать полные тексты новостей в резервный снимок для ML `data/news-ml-snapshot/news.csv` (нужен доступ к источникам): `bash scripts/snapshot-ml-news.sh [-source cbr_press,cbr_events]` |

Планируемые скрипты:

| Скрипт | Что делает |
|---|---|
| `precompute-feed` | Предрасчитать ленту демо-клиентов через py-ai |
| `gen-types` | Сгенерировать типы для Go, Python и TS из `contracts/` |
| `smoke-e2e` | Проверка с чистой машины: поднять compose, пройти основной сценарий по API |

Скрипты должны работать из корня репозитория и на Windows (Git Bash), и на Linux.
