# Проверки ML-03.1, 2026-10-23

- Новая ветка `codex/ml-03-1-business-analysis` от P01 `92210bf`. Inspector не использован. Неотслеживаемый `ml/runtime_v1/` оставлен без изменений и не включён в коммит.
- News/events + matching + integration + business analysis: **83 passed** (`pytest --import-mode=importlib`); profiles отдельно из `ml/company_profiles_v1`: **7 passed**. После исправления Ruff binding warning новый набор повторён: **5 passed**.
- Ruff check/format нового модуля PASS. `git diff --check` PASS.
- Два CLI replay завершились `accept_for_review`, создали traces внутри ignored `ml/.scratch/`. Коммитимые fixtures содержат те же ручные stubs с явным происхождением.
- Первые общие запуски не собрали profile tests из-за legacy bare import `pipeline` и одинаковых имён тестов; существующие тесты не менялись, отдельный запуск прошёл.
- Самопроверки Spec/Standards/YAGNI описаны в README; независимый review не заявляется. Контрольные свойства зафиксированы в ходе разработки, не до неё.
- Ноль сетевых/LLM-вызовов. Реальные банковские тексты, секреты и production данные не экспортировались. Модельное качество, независимая экспертная оценка и production integration не проверены.
