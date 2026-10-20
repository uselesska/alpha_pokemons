# scripts — вспомогательные скрипты

Планируемые скрипты:

| Скрипт | Что делает |
|---|---|
| `fetch-data` | Скачать данные организаторов в `data/raw` и `data/alfa-research` |
| `precompute-feed` | Предрасчитать ленту демо-клиентов через py-ai |
| `snapshot-news` | Выгрузить собранные новости в `data/news-snapshot` |
| `gen-types` | Сгенерировать типы для Go, Python и TS из `contracts/` |
| `smoke-e2e` | Проверка с чистой машины: поднять compose, пройти основной сценарий по API |

Скрипты должны работать из корня репозитория и на Windows (Git Bash), и на Linux.
