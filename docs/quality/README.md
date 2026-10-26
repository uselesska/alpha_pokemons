# Метрики и мониторинг качества (критерий 8)

Качество измеряем на трёх слоях — контент, персонализация, AI-компонент — из данных, которые система уже пишет: карточки (`insights`), трассы (`agent_traces`, `agent_trace_steps`), журнал (`audit_events`), оценки пользователей (`insight_feedback`), состояние конвейера (`ml_common_news`, `ml_common_pairs`, `recommendation_jobs`).

## Метрики

| Слой | Метрика | Как считается | Цель MVP |
|---|---|---|---|
| Контент | Доля утверждений с источником | утверждения карточки с непустым `source_ids` / все | 100% (иначе Gate не пропускает) |
| Контент | Доля фактов-цитат, найденных в источнике | Extraction проверяет каждую цитату на вхождение в текст статьи | 100% |
| Контент | Доля карточек с позицией банка | карточки с непустым `bank_view` / все | растёт с покрытием `excerpts.json` |
| Контент | Отказы «недостаточно данных» | `recommendation_jobs.outcome <> 'candidate'` / завершённые | наблюдаем: рост — сигнал проблем профиля или источников |
| Персонализация | Полезность | доля `rating = 'useful'` в `insight_feedback` по компании, роли и типу события | ≥ 70% |
| Персонализация | Причины «не полезно» | распределение `reasons` (`not_relevant`, `inaccurate`, `obvious`, `no_action`, `other`) | `obvious` и `not_relevant` — в приоритет промптов и Semantic, `inaccurate` — разбор фактов |
| Персонализация | precision@5 / nDCG@5 | на eval-наборе `ml/eval/dataset` (64 новости × 4 профиля, разметка релевантности) | регресс не хуже предыдущей версии |
| Персонализация | Различие ролей | доля событий, где карточки ролей одной компании различаются по действиям | > 0, иначе роль не влияет |
| AI-компонент | Прохождение Gate и Critic с первого раза | `findings` пуст у первой версии черновика | наблюдаем по версиям промптов |
| AI-компонент | Токены и запросы на карточку | `agent_traces.prompt_tokens + completion_tokens`, журнал попыток воркера | укладываемся в 500 ₽/день |
| AI-компонент | Латентность | `agent_trace_steps.duration_ms`, время `recommendation_jobs` | чат < 60 с, карточка < 5 мин |
| AI-компонент | Ошибки | `audit_events.status = 'error'` по `kind` (`llm_call`, `tool_call`, `ai_call`) | < 5% |
| Чат | Доля ответов «answered» и фолбэков без LLM | `agent_traces.outcome` при `purpose = 'chat'`, шаги `retrieve_verified_card_claims` | фолбэк — только при недоступности LLM |

## Процесс мониторинга

1. **Ежедневно (автоматически).** Дашборд по SQL ниже: оценки пользователей, отказы, ошибки и расход LLM. Алерт, если доля «не полезно» за сутки > 40%, ошибок `llm_call` > 10% или расход приближается к `ML_MAX_LIVE_REQUESTS`.
2. **Еженедельно (эксперты банка).** Аналитики ЦМИ просматривают выборку из 20 карточек: верна ли позиция банка, нет ли пересказа вместо вывода, нет ли фактических ошибок. Разметка уходит в `ml/eval/dataset` как новые метки.
3. **При смене промпта, модели или признаков.** Прогон eval-набора (precision@5, nDCG, доля утверждений с источником, прохождение Gate/Critic) и сравнение с прошлой версией; выкатываем только без регресса. Новая версия получает свой `pipeline_version`, старые карточки не переписываются молча.
4. **Обратная связь в продукт.** Причины «не полезно» с комментариями — вход для правок Semantic (лишние связи), Analyst (очевидные выводы) и каталога выдержек банка (нет позиции банка).

## Запросы

```sql
-- Полезность за 7 дней по ролям
SELECT role, count(*) FILTER (WHERE rating = 'useful')::float / count(*) AS useful_share, count(*) AS n
FROM insight_feedback WHERE data_source = 'agent' AND updated_at > now() - interval '7 days' GROUP BY role;

-- Причины «не полезно»
SELECT reason, count(*) FROM insight_feedback, unnest(reasons) AS reason
WHERE rating = 'not_useful' GROUP BY reason ORDER BY 2 DESC;

-- Отказы конвейера и их причины
SELECT status, outcome, last_error, count(*) FROM recommendation_jobs GROUP BY 1, 2, 3 ORDER BY 4 DESC;

-- Ошибки и расход AI-компонентов за сутки
SELECT kind, action, status, count(*), sum(coalesce(prompt_tokens, 0) + coalesce(completion_tokens, 0)) AS tokens
FROM audit_events WHERE source = 'py-ai' AND at > now() - interval '1 day' GROUP BY 1, 2, 3;

-- Доля карточек с позицией банка
SELECT avg((jsonb_array_length(card -> 'bank_view') > 0)::int) FROM insights WHERE status = 'published';
```

## Eval-набор

[`ml/eval`](../../ml/eval/README.md): 64 полнотекстовые новости × 4 наблюдаемых профиля (256 пар) с разметкой релевантности и отдельный синтетический стресс-набор. Разметка пока предварительная (не прошла независимую доменную проверку); после экспертной проверки её нужно заморозить и выделить слепой holdout.
