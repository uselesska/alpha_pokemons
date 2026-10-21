# tests — тесты py-ai

```bash
uv run pytest          # из services/py-ai; в CI — то же самое (.github/workflows/ci.yml)
```

- `unit/` — профили, скор, критик, валидация схем, фильтры безопасности — без обращения к LLM.
- `integration/` — эндпоинты и цикл агента с подменённым LLM-клиентом (записанные ответы), чтобы тесты не тратили бюджет.
- `fixtures/` — небольшие наборы новостей, профилей и ответов LLM для тестов.
- `fakes/` — подделки внешних сервисов. `fakes/llm.py` — сценарный OpenAI-совместимый LLM (`FakeLLM`).

## Мок LLM для оркестратора

Фикстура `fake_llm` (см. `conftest.py`) — `FakeLLM` поверх `httpx.MockTransport`: LLM-клиент получает
`fake_llm.client()` вместо сетевого `httpx.Client`, и цикл агента идёт без сети, ключа и бюджета.

```python
def test_agent_retries_after_critic(fake_llm, insight_card):
    fake_llm.reply(json_body={"steps": ["get_company_profile", "search_alfa_research"]})  # план
    fake_llm.reply(tool_calls=[{"name": "search_alfa_research", "arguments": {"query": "ставка"}}])
    fake_llm.reply(json_body=broken_card)  # черновик
    fake_llm.reply(when="source_ids без записи", json_body=insight_card)  # доработка
    run_agent(http=fake_llm.client())
    fake_llm.assert_all_used()  # агент прошёл все ожидаемые шаги
    assert len(fake_llm.calls) == 4  # и не сделал лишних вызовов
```

- Ответы выдаются по порядку записи; `when="подстрока промпта"` или `when=lambda call: ...` и `model=` привязывают ответ к запросу.
- `fail(429)` / `fail(503)` / `timeout()` — ошибки модели для проверки ретраев и честного «недоступно».
- `calls` — все запросы (модель, сообщения, заголовки); `prompt_tokens` / `completion_tokens` — грубый счётчик для тестов бюджета.
- `/embeddings` отвечает детерминированными векторами: одинаковый текст — одинаковый вектор.
- Запрос без сценарного ответа роняет тест: лишний вызов LLM виден сразу.

Пример цикла «черновик → проверка по контракту → доработка» на моке — `unit/test_fake_llm.py`
(`test_self_check_loop_*`); настоящий оркестратор подключается к моку так же.
