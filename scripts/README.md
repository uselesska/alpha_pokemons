# scripts — вспомогательные скрипты

Готовые скрипты:

| Скрипт | Что делает |
|---|---|
| `data/check_data.py` | Проверить файлы организаторов по `data/manifest.json`: наличие, sha256, заголовки CSV; `--rebuild` пересобирает манифест |
| `data/ocr_research.py` | OCR 9 PDF аналитики (сканы) в `data/alfa-research/text/*.md` с маркерами страниц; нужны `pdftoppm` и tesseract с `rus` |

Планируемые скрипты:

| Скрипт | Что делает |
|---|---|
| `precompute-feed` | Предрасчитать ленту демо-клиентов через py-ai |
| `snapshot-news` | Выгрузить собранные новости в `data/news-snapshot` |
| `gen-types` | Сгенерировать типы для Go, Python и TS из `contracts/` |
| `smoke-e2e` | Проверка с чистой машины: поднять compose, пройти основной сценарий по API |

Скрипты должны работать из корня репозитория и на Windows (Git Bash), и на Linux.
