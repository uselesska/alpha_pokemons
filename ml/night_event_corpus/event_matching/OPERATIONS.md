# Запуск сопоставления событий

Ветка ml-event-corpus-architecture продолжает ml-night-event-corpus с ревизии 3d03c86. Команды ниже предназначены для согласованного развёртывания. Модуль запускается тем же Python-окружением, что и Night Event Corpus, через python -m ml.night_event_corpus.event_matching. Автоматический запуск вне команд оператора отсутствует.

## Отчёт и повторный проход

Привязать EVENT_MATCH_DATABASE_URL через приватное окружение роли чтения, с доступом SELECT к events, event_versions, source_refs, public.news_input_versions и public.news в radar_ml_dev. Миграция сопоставления для отчёта не требуется. Запустить команду:

    python -m ml.night_event_corpus.event_matching --dsn-env EVENT_MATCH_DATABASE_URL report --output report.json

Офлайн-срез можно передать как JSON-массив через report --input snapshot.json. Каждый объект содержит event_id, version, поля события и массив sources с news_version_id, source_news_id, published_at, необязательным cluster_id и evidence. Офлайн-срез должен содержать уже проверенные точные цитаты. Подключение к БД проверяет цитаты повторно по неизменяемому тексту. Для новых событий сохранять прошлый отчёт и указывать report --previous report.json --output next.json. Повторный проход читает целый актуальный срез, а для неизменившихся пар переиспользует решения правил. Если процесс остановился до публикации файла, прежний отчёт доступен и проход можно повторить.

## Платная проверка

Запускать после утверждения бюджета и при остановленном извлечении на том же ключе. Передать NIGHT_LLM_BASE_URL и NIGHT_LLM_API_KEY_FILE через приватное окружение. Дополнить команду отчёта флагами --live --ledger matching-attempts.sqlite --prices prices.json --max-attempts N --budget AMOUNT. Один файл журнала используется на весь утверждённый пилот. В prices.json указать currency и models, где для каждого ID модели заданы положительные input_per_million и output_per_million. Основание цены, валюту и поддержку пределов генерации подтверждает оператор до платной проверки. Локальный резерв консервативный. Сумма, сообщённая шлюзом без валюты, ведётся отдельным показателем. При таймауте резерв остаётся в журнале. Повтор с тем же журналом переиспользует завершённые ответы и не отправляет попытки с неизвестным результатом повторно. Отчёты и журнал хранят цитаты, поэтому размещать их только в защищённой папке пилота.

## Миграция, применение и откат

Сначала проверить условия приёмки. Отдельно выбрать группы, которые проверил и подтвердил оператор. Для этих команд использовать подключение владельца схемы в radar_ml_dev. Отчёт с пересчитанным или изменённым полем report_id не является подтверждением. Использовать сохранённый результат отчёта целиком.

    python -m ml.night_event_corpus.event_matching --dsn-env EVENT_MATCH_DATABASE_URL migrate
    python -m ml.night_event_corpus.event_matching --dsn-env EVENT_MATCH_DATABASE_URL apply --report report.json --group GROUP_ID
    python -m ml.night_event_corpus.event_matching --dsn-env EVENT_MATCH_DATABASE_URL rollback APPLICATION_ID

В DBeaver выдать роли чтения SELECT на night_event_corpus.event_match_groups и night_event_corpus.event_match_sources. Первое представление показывает число публикаций и издателей. Второе показывает ссылки, источники и цитаты. Записи в исходных events, event_versions и source_refs сохраняются. Откат выполнять в обратном порядке зависимых применений.
