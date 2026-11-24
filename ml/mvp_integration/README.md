# ML-рантайм «Радара влияния»

Python-часть, которую запускает корневой `docker-compose.yml`: AI-сервис (`py-ai`), ML-воркер (`recommendation-worker`) и подготовка данных (`ml-seed`). Поверх пакетов `ml/fulltext_recommendations`, `ml/business_analysis_v1`, `ml/semantic_feed_v1`, `ml/alfa_research` и `radar_ai` из `services/py-ai`.

| Модуль | Что делает |
|---|---|
| [`http_api.py`](http_api.py) | Внутренний API для go-api: `/agent/chat` — агент `radar_ai` с трассой, без LLM — ответ из утверждений карточки; `/agent/insight` — новость администратора в ML-очередь и результат |
| [`review_api.py`](review_api.py) | `/review/status`, `/review/feed/refresh` для кабинета; ручная проверка кандидатов администратором |
| [`runtime.py`](runtime.py) | Точка входа воркера: очередь ролевых карточек, фоновая подготовка, публикация после проверок |
| [`background.py`](background.py) | Общие этапы: Discovery по 115 профилям (без LLM), Extraction на новость, Semantic на пару «новость × компания», постановка ролевых задач для активных контекстов |
| [`feed_flow.py`](feed_flow.py) | Подбор публикаций для компании и роли по запросу кабинета |
| [`bounded_inference.py`](bounded_inference.py), [`gateway.py`](gateway.py), [`live_policy.py`](live_policy.py) | Вызовы LLM: точный кэш, шлюз из `LLM_BASE_URL` / `LLM_API_KEY`, журнал попыток, лимит и резерв для пользователей |
| [`autonomous.py`](autonomous.py), [`publisher.py`](publisher.py), [`presentation.py`](presentation.py), [`trace_bridge.py`](trace_bridge.py), [`scoring.py`](scoring.py) | Кандидат → карточка по схеме, трасса шагов, индекс релевантности ([SCORING.md](SCORING.md)) |
| [`seed.py`](seed.py) | Компании и профили 115 компаний, учётки `mvp_<id>_<роль>` и `mvp_admin`, выдержки банка для поиска в чате |

## Поток

1. `news-collector` сохраняет полные тексты в `news_input_versions` ([NEWS_COLLECTION.md](NEWS_COLLECTION.md)).
2. Фон регистрирует новость, строит шорт-лист компаний, извлекает событие и проверяет применимость к компаниям; результаты общие для ролей и переживают перезапуск ([BACKGROUND.md](BACKGROUND.md)).
3. Вход пользователя (`/review/feed/refresh`) или фон ставит ролевые задачи; воркер строит анализ с позицией банка ([`ml/alfa_research`](../alfa_research)), Gate и Critic ([USER_FLOW.md](USER_FLOW.md)).
4. Прошедший проверки кандидат публикуется при `ML_AUTOPUBLISH=1` (так в compose); без него — через ручную проверку `/review/candidates`.

При ручной проверке перепечатки `/agent/insight` переиспользует оригинал только при совпадении текста, заголовка, автора, времени публикации и признака предположительной даты. Ответ явно сообщает об использовании оригинала. При расхождении или отсутствии проверяемой версии оригинала возвращаются `outcome=insufficient_data`, объяснение и `insight=null`; переданный материал не заменяется другим текстом и новая задача по чужой версии не создаётся. Регрессионные проверки этого поведения — `test_intake.py`.

## Настройки

| Переменная | По умолчанию | Что задаёт |
|---|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY` | — | шлюз LLM; без них новые новости не анализируются, готовые карточки и чат по ним работают |
| `ML_LLM_MODEL` | — | id GLM-5.3-Flash на шлюзе, если отличается от `z-ai/glm-5.3-flash` |
| `ML_RUN_ID`, `ML_MAX_LIVE_REQUESTS` | `radar-live`, `300` | накопительный лимит платных запросов; ошибки шлюза и кэш его не тратят |
| `ML_BACKGROUND_RESERVE`, `ML_BACKGROUND` | `20`, `1` | резерв для пользователей; `0` — без фоновой подготовки |
| `ML_STATE_DIR` | `ml/.scratch`, в Docker — volume `mlstate` | кэш запросов, журнал попыток, трассы воркера |
| `ML_AUTOPUBLISH` | `1` в compose | публикация после автоматических проверок |
| `ML_EVENT_SOURCE`, `ML_CORPUS_WAIT_MINUTES` | `extract`, `0` | MVP v2: `corpus_first` берёт готовые события ночного корпуса вместо платного извлечения, иначе v1 ([MVP_V2.md](MVP_V2.md)) |

## Позиция банка

Если в `ml/.scratch/ml063-research` нет приватных визуально проверенных транскрипций, используются выдержки из [`data/alfa-research/excerpts.json`](../../data/alfa-research/excerpts.json) (`ml/alfa_research/curated.py`): тот же подбор по теме события, свежести и пересечению терминов, не больше двух выдержек на событие.

## Проверки

```bash
uv run --project services/py-ai python -m pytest ml/mvp_integration ml/fulltext_recommendations ml/alfa_research ml/business_analysis_v1
```

С `TEST_DATABASE_URL` дополнительно идут тесты публикации, review API, общей очереди и эндпоинта чата на временной схеме Postgres.

## Ограничения

- Индекс релевантности — правила, а не обученная вероятность; размер денежного эффекта не рассчитывается ([SCORING.md](SCORING.md)).
- Полная матрица «115 компаний × 5 ролей» не считается заранее: фон готовит карточки для активных контекстов, остальное — по запросу.
- Покрытие источников ограничено лентами `sources.yaml`; отдельные ленты отдают одну страницу или 25 статей.
