# Radar Gold Benchmark 0.2

Локальный контур независимой разметки и воспроизводимый smoke без сети. Пакет находится в `ml/eval` и не подключён к продуктовому запуску. Команды выполняются из корня worktree в окружении Python проекта.

## Разметка реальных версий

Оператор готовит файл разрешений JSONL с полями `news_key`, `input_hash`, `basis`. Список ограничен точными версиями из `owner_only/proposed_selection_40.jsonl`. Сверяются хеши версии, заголовка и текста из ранее зафиксированной инвентаризации, а также fingerprints восьми профилей.

```text
python -m ml.eval.gold_benchmark_v02.annotation prepare SNAPSHOT SELECTION INVENTORY APPROVALS PROFILE_PROJECTIONS PRIVATE_REVIEW
python -m ml.eval.gold_benchmark_v02.annotation seal reviewer_a PRIVATE_REVIEW/reviewer_a/articles.jsonl A_COMPLETED A_SEALED
python -m ml.eval.gold_benchmark_v02.annotation seal reviewer_b PRIVATE_REVIEW/reviewer_b/articles.jsonl B_COMPLETED B_SEALED
python -m ml.eval.gold_benchmark_v02.annotation matrix PRIVATE_REVIEW/reviewer_a/articles.jsonl PRIVATE_REVIEW/owner_profiles.jsonl A_SEALED B_SEALED ADJUDICATED MATRIX_OUT
```

`SNAPSHOT` — замороженная выгрузка Discovery v3, `INVENTORY` — `evidence/news_inventory.jsonl` из ответа разработчика, `PROFILE_PROJECTIONS` — `inputs/observed/companies.jsonl` Candidate 0.1. Рабочие выходы создавайте в новых путях в закрытом каталоге.

Оператор выдаёт каждому разметчику доступ к его каталогу, копии точных версий и пустому реестру. Хранит исходные отправки отдельно и сверяет fingerprints после получения. Для Windows права доступа назначаются оператором. Fingerprint проверяет целостность файла. Личности разметчиков и независимость определяются выданными доступами и порядком работы.

Каждую статью завершает запись `complete` со списком событий или `zero_confirmed` с пустым списком и объяснением. Координаты — индексы Unicode-символов, начало включительно, конец исключительно. При adjudication используется тот же формат с `reviewer_id=adjudicator`. Только после обеих отправок открываются спорные случаи. Затем оператор выдаёт утверждённые события, восемь зафиксированных проекций и две копии полного реестра пар.

Заполняйте две независимые оси. Discovery `yes/no/unknown` оценивает обоснованность дальнейшей проверки. Semantic `0/1/2/3/unknown` оценивает доказанность связи. Отсутствие результата сохраняется как `null`, осознанное решение разметчика — как `unknown`. Маршруты, прежние вердикты, предварительные метки и история adjudication хранятся вне входов разметчиков и модельного воркера. Пока изоляция разбиения по story-кластерам не проверена, набор остаётся кандидатом.

## Офлайн-проверки

```text
python -m ml.eval.gold_benchmark_v02.smoke CANDIDATE_BENCHMARK DISCOVERY_OUTPUT
python -m ml.eval.gold_benchmark_v02.fixtures CANDIDATE_BENCHMARK FIXTURE_OUTPUT
python -m pytest -q -p no:cacheprovider ml/eval/gold_benchmark_v02 ml/eval/discovery_v3 ml/mvp_integration/test_discovery_pilot.py
```

Для тестов типизированных карточек установите `GOLD_SYNTHETIC_BENCHMARK` в путь до распакованного `benchmark` Candidate 0.1. Обе команды smoke требуют новые выходные каталоги. Smoke проверяет маршрутизацию Discovery, точные цитаты, идентификаторы и fingerprints. Карточки используют `evidence-context/2` и `analysis-draft/2`. `fixtures.jsonl` содержит входы с непрозрачными ID, а `inventory.json` содержит метки и результаты Gate. Следующий воркер получает каталог входов отдельно.

Плановые статусы Semantic и Critic сохраняются в телеметрии. В режиме smoke отсутствуют физические обращения к модели, поэтому показатели HTTP, схемы ответа и успешности ролевых заданий имеют пустые знаменатели. Время локального Gate измеряется отдельно от времени HTTP. Сводка Discovery показывает распределение маршрутов. Сводка Gate разделяет отклонение структурных мутаций и будущие проверки Critic.

Восемь синтетических профилей имеют отдельные fingerprints и рабочую проекцию для Discovery. Полный `CompanyProfile 1.0` остаётся недоступен для них до появления зафиксированных агрегатов и происхождения данных, требуемых строгим контрактом. Неизвестные значения сохраняются в явном виде.
