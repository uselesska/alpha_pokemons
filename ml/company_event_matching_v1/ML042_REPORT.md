# ML-04.2 — Economic Matching Quality & Coverage

## A. Git, данные и границы

Ветка `ml-04-2-matching-quality` создана от завершённого ML-04.1 `9b80912`. Изменены только ML Matcher, его offline evaluation, локальный Inspector и проверка версии candidate в Business Analysis. Backend и командный Frontend не менялись. Analyst7, Gate4, Critic7 и extraction contract сохранены; Claim Verifier не включён. Push, PR, merge не выполнялись. Существующий пользовательский `ml/runtime_v1/` не изменялся.

До изменений создана резервная копия `ml/.scratch/backups/ml041-9b80912-20261024T175708Z/`: `corpus-and-raw.zip`, пофайловый `manifest.json`, согласованная SQLite backup `ledger.sqlite3`. Архив: 3 965 файлов, 10 879 097 bytes, SHA256 `debde9dea61c6800897d95505a457e2492b4bccb029be6a53c7ccaf0346fc3ad`; проверены CRC и все SHA256. Включены corpus records/config/manifests, raw attempts, usage/budget artifacts, исходные news/profiles/prompts; `.env` и credentials исключены. Архив локальный, ignored, не опубликован. Для восстановления сначала проверить SHA256 архива, распаковать в **новый** каталог под `ml/.scratch/`, сверить каждый member с `manifest.json`, затем выбрать нужные исходные файлы; не перезаписывать рабочий корпус вслепую. Для переносного backup сохранять всю эту папку, а не только Git commit.

Источник неизменен: 727 terminal records (`snapshot-glm`), 424 Events, 253 failures, 50 insufficient_data; 115 профилей. GLM 150×2000 + 577×4000 — исторические extraction runs; смешение лимитов не является новым экспериментом. Gemma/DeepSeek остановлены. В ML-04.2 inference не запускался. Проверка исходных SHA256, сохранённого ledger и полного replay: [replay-verification.json](ml042/replay-verification.json).

## B. Полная карта 424 × 115

Все 48 760 пар рассчитаны на одном frozen corpus. Ниже coverage — число Events с хотя бы одним quote-backed tag, а не доказательство применимости компании. Полная карта типов, все 424 IDs и доступные поля профилей: [baseline-audit.json](ml042/baseline-audit.json). Числа baseline/new, распределения всех 115 компаний и reasons: [quality-results.json](ml042/quality-results.json). Полные решения с evidence локально: `ml/.scratch/ml042/decisions.jsonl.gz` (воспроизводятся evaluation CLI).

| event_type | Events | tagged | baseline Events / pairs | new Events / pairs | baseline rules |
|---|---:|---:|---:|---:|---|
| inflation | 23 | 19 | 0 / 0 | 0 / 0 | - |
| corporate | 56 | 13 | 0 / 0 | 0 / 0 | - |
| regulation | 58 | 9 | 0 / 0 | 0 / 0 | - |
| other | 142 | 58 | 0 / 0 | 0 / 0 | - |
| key_rate | 19 | 13 | 9 / 774 | 0 / 0 | key_rate_product |
| consumer_demand | 12 | 7 | 0 / 0 | 0 / 0 | - |
| labour_market | 20 | 14 | 6 / 690 | 3 / 294 | labour_workforce, labour_market_product |
| currency | 19 | 6 | 0 / 0 | 0 / 0 | - |
| commodity_prices | 28 | 22 | 0 / 0 | 0 / 0 | - |
| logistics | 36 | 22 | 3 / 3 | 0 / 0 | trade_country |
| sanctions | 11 | 6 | 3 / 3 | 0 / 0 | trade_country |

189 Events имеют tags, потому что tags добавляет небольшой детерминированный gazetteer поверх цитат. Он покрывает ограниченные страны/регионы/товары/темы; 235 без tags не означают 235 бесполезных новостей. Только 21 из 189 активируют прежние правила: наличие тега само по себе не задаёт нужную продуктовую, товарную, отраслевую или географическую экспозицию. Ни один Event не содержит `okved_classes`. МРОТ не входит в прежний labour regex — новая проверка буквальной цитаты даёт иной, узкий канал.

## C. Все 21 прежнее событие

| news_id | Title | Modality | Pairs | Rules |
|---|---|---|---:|---|
| cbr_events_215d3dba6fb0 | Банк России публикует Резюме обсуждения ключевой ставки по итогам заседания 11 сентября | announced | 86 | key_rate_product |
| vedomosti_economics_977c79c1df95 | Аксаков заявил о низком интересе россиян к ключевой ставке | opinion | 86 | key_rate_product |
| vedomosti_economics_de04b54888e7 | Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года | forecast | 115 | labour_workforce, labour_market_product |
| vedomosti_economics_e6c476a30ba2 | Заботкин: российская экономика перешла к высоким зарплатам | opinion | 115 | labour_workforce, labour_market_product |
| vedomosti_economics_1153ac1af947 | Заботкин: для стабилизации инфляции ключевая ставка должна быть 10,5–12,5% | opinion | 86 | key_rate_product |
| vedomosti_economics_4804ef9ce083 | Заботкин: сокращение дефицита бюджета поможет снизить ключевую ставку | opinion | 86 | key_rate_product |
| lenta_economics_0e70e42511ad | В России рассказали об отсутствии документов на поставки дизтоплива в США | occurred | 1 | trade_country |
| lenta_economics_618825ae0fda | Глава Минэнерго США счел поставки дизеля из России выгодными для американских потребителей | opinion | 1 | trade_country |
| lenta_economics_73c300cef5a0 | Дан прогноз по ключевой ставке на ближайшее заседание ЦБ | forecast | 86 | key_rate_product |
| lenta_economics_6db7cf7a1fbb | США разрешат подсанкционным танкерам сменить «флот злодеев» на «флот добра» | announced | 1 | trade_country |
| lenta_economics_bb821df2f167 | Предсказано вероятное решение Центробанка по ключевой ставке | forecast | 86 | key_rate_product |
| lenta_economics_6831e5bbcff4 | Путин раскрыл сроки отправки первого танкера в рамках дизельной сделки с США | announced | 1 | trade_country |
| lenta_economics_a0faa2e36a60 | Российский бизнес перестал ждать снижения ключевой ставки | opinion | 86 | key_rate_product |
| lenta_economics_f4d0150d0da1 | Власти США задействуют экстренный резерв дизеля для отопления домов перед выборами | occurred | 1 | trade_country |
| lenta_economics_4046be81db69 | Власти США продлили лицензию на продажу зарубежного бизнеса «Лукойла» | announced | 1 | trade_country |
| prime_7f1bd45cf29a | Названы регионы с самой высокой и низкой зарплатой | occurred | 115 | labour_workforce, labour_market_product |
| prime_a561f7468df2 | Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч | occurred | 115 | labour_workforce, labour_market_product |
| prime_f5600f01aad4 | В Совфеде оценили перспективы сохранения ключевой ставки | opinion | 86 | key_rate_product |
| lenta_economics_26fbf47f7bc1 | Разница средних зарплат по регионам России превысила 200 тысяч рублей | occurred | 115 | labour_workforce, labour_market_product |
| prime_8efcdfd938ab | Средняя зарплата в ОЭЗ России за пять лет выросла на 96% | occurred | 115 | labour_workforce, labour_market_product |
| lenta_economics_f3f87595fbc2 | ЦБ Турции снизил ключевую ставку | occurred | 86 | key_rate_product |

`key_rate_product` создаёт 774 пары (9×86), `labour_workforce` — 690 (6×115), `trade_country` — 6. `labour_market_product` срабатывает ещё в 372 из тех же labour-пар; это не дополнительные пары. Все шесть trade-пар относятся к U_27148. Страна ФТС и факт наличия работников объясняют прежние широкие совпадения, но не доказывают экономическую экспозицию.

## D. Причины слабых и отсутствующих связей

Слабые связи: ставка иностранного ЦБ без иностранного финансирования; мнение вместо решения/содержательного прогноза; статистика рынка труда США + численность российского профиля; дизель + одна страна ФТС; широкие отраслевые или социальные темы без операционного канала. Эти случаи теперь thematic/no_match и блокируются перед платным Analyst даже при открытии старой baseline-записи.

Пробелы правил и данных различаются. Для МРОТ есть буквальная цитата, положительный диапазон штата и российская регистрация — добавлен условный канал. Для инфляции нет корзины затрат/выручки; для нефти — продукта/контракта и механизма цены; для санкций/логистики — товара/маршрута/контрагента; для валют — валюты расчётов/остатков. Для regulation отсутствуют точные адресаты нормы и подтверждённый статус компании. Общий ОКВЭД не устраняет этот дефицит. Для corporate реальные названия нельзя связать с анонимным SYNTHETIC_U. Поэтому положительный отраслевой regulatory fixture не выдуман.

**Extraction failures:** [extraction-audit.json](ml042/extraction-audit.json) содержит воспроизводимую seed=42 выборку 25 из 234 failures с mentions вне собственной цитаты: исходные title/lead, полный parsed raw response, путь к raw, проблемные mentions и их буквальные позиции. В 11 случаях наблюдается только нормализация формы (`Россия` вместо `России`, `Госдума` вместо `Госдуму`, именительный падеж вместо исходного); в 14 — перенос из другого фрагмента источника либо смешанный случай (нормализация, расширение имени, склеенное число). Например, `21 октября` присутствует в lead, но не в выбранной цитате RBC; `до четверти, 25%` не является буквальным span. Все 25 отклонений оправданы текущим exact-quote contract. Это implementer AI-assisted audit, не независимая разметка.

Prompt/schema причинно разделить по сохранённым ответам нельзя: наблюдается конфликт генерации с требованием буквального копирования, но нет контролируемого опыта, показывающего вклад каждого. Отсутствующий lead сам по себе не доказывает нехватку текста как причину ошибки. Минимальное дальнейшее улучшение — в отдельной версии просить копировать exact spans и проверять offsets; небольшой парный эксперимент допустим отдельно. Сейчас prompt/schema/validator не менялись, поля не удалялись, raw и failed records сохранены. Рост validated yield не равен semantic accuracy.

## E. Новые правила и ограничения

`rank(..., version="baseline")` сохраняет прежний результат и публичные callers. `version="economic/2"` добавляет небольшой детерминированный `decide`, без LLM и зависимостей. Уровни: **direct** — подтверждённая прямая связь; **conditional** — наблюдаемый признак и допустимый условный канал; **thematic** — нужна экспозиция/проверка; **no_match** — обоснованного канала нет. Это не вероятности, score не калиброван. В данной анонимной когорте direct=0.

Ставка: только реально подтверждённые raw LOA/LEA/DEP/factoring flags, цитата о внутреннем ЦБ, отсутствие foreign tags и opinion/uncertain/document-only. Допустим прогноз как прогноз. Долг, остаток, валюта, фиксированная/плавающая ставка и направление эффекта неизвестны. Требуется явное «Банк России», «Центральный банк России» или «ЦБ РФ» в цитате. Голое «ЦБ/Центробанк» и простое упоминание России не устанавливают юрисдикцию; неизвестный иностранный банк не принимается даже при пропуске страны gazetteer. После Spec review два прежних прогноза (172 пары) понижены до thematic: их короткие цитаты не называют страну. Ранее пользователь допускал эти пары как кандидатов на review; они доступны для review, но не для платного анализа до проверки scope. Положительное правило key_rate сохранено и проверено на явно обозначенном **constructed scope fixture** «Банк России снизил ключевую ставку». Реального положительного key_rate с доказуемым scope и содержательным не-opinion событием в текущем frozen корпусе не найдено. Поэтому требование сохранить real positive key_rate acceptance остаётся ограничением данных, а не закрыто выдуманным примером.

МРОТ: конкретная цитата о минимальной оплате труда, quote-backed Россия без foreign tags, наблюдаемый положительный диапазон работников (16–100/101–250/>251), проверенная российская регистрационная область, не opinion/uncertain. Только conditional: регистрация не доказывает место работы; контракты сотрудников, зарплаты около порога, принятие и дата действия остаются неизвестными. «Менее 15» включает ноль; непроверенная регистрационная область не принимается автоматически. Три Events × 98 профилей = 294 условных пары. Это кандидаты на review применимости, не утверждение роста фонда оплаты труда.

Trade-country недостаточно; commodity exposure отсутствует; regulatory subject не установлен. Thematic остаётся только в Inspector и никогда не отправляется в персональный Analyst. Source/quote/tag validation и соответствие raw SYNTHETIC_U/company_id проверяются до решения; конфликт — техническая ошибка, не No Match. Каждое решение содержит reasons, цитаты, modality, bridge, missing conditions и company evidence с CSV row/column/SHA256. Conditional missing conditions передаются в Context.data_gaps, а условный bridge — в hypotheses Analyst7; отдельно проверено, что они не теряются при upgrade контекста.

## F. Контролируемое A/B

| Metric | Baseline | Economic/2 |
|---|---:|---:|
| Calculated pairs | 48760 | 48760 |
| Accepted candidates | 1470 | 294 conditional |
| Direct | not classified | 0 |
| Thematic | not classified | 12639 |
| No Match | 47290 | 35827 |
| Unique accepted Events | 21 | 3 |
| Zero-match companies | 0 | 17 |

Новые положительные Events — три меры МРОТ. Канал key_rate реализован, но текущие реальные прогнозы без подтверждённой юрисдикции оставлены на review. Дубликаты публикаций без cluster map не считаются независимыми экономическими фактами; с supplied cluster map применяется прежнее группирование. Изменение количества — ожидаемый эффект более узкой политики, **не измеренная precision/recall**. Заведомые слабые принятия baseline приведены ниже. Возможные ложные отказы: работодатель с диапазоном <15, реально использующий сотрудников; компания с релевантным товаром/регулируемым статусом, не отражённым в профиле. Их истинность по текущим данным не установлена, поэтому это review-вопросы, а не размеченные false negatives.

## G. Пять положительных и пять отрицательных реальных пар

All five positive pairs are conditional; human applicability labels remain unreviewed. The following table unblinds machine output.

| Event x Company | Source quote | Company evidence / source refs | Decision / Reason |
|---|---|---|---|
| vedomosti_economics_3df4d6cbe7d2 x U_102920 | Силуанов: МРОТ в России достигнет 35 000 рублей к 2030 году | raw.AMOUNT_WORKERS_FNS_GRADATION=101-250 (profile:U_102920:raw.AMOUNT_WORKERS_FNS_GRADATION); raw.REGION=Санкт-Петербург (profile:U_102920:raw.REGION) | conditional: Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить. |
| vedomosti_economics_c2b3109dc4bd x U_102920 | Котяков: МРОТ в России составит 28 935 рублей в 2027 году | raw.AMOUNT_WORKERS_FNS_GRADATION=101-250 (profile:U_102920:raw.AMOUNT_WORKERS_FNS_GRADATION); raw.REGION=Санкт-Петербург (profile:U_102920:raw.REGION) | conditional: Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить. |
| lenta_economics_c488525b324c x U_102920 | В России назвали сроки повышения МРОТ до 35 тысяч рублей | raw.AMOUNT_WORKERS_FNS_GRADATION=101-250 (profile:U_102920:raw.AMOUNT_WORKERS_FNS_GRADATION); raw.REGION=Санкт-Петербург (profile:U_102920:raw.REGION) | conditional: Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить. |
| vedomosti_economics_3df4d6cbe7d2 x U_10529 | Силуанов: МРОТ в России достигнет 35 000 рублей к 2030 году | raw.AMOUNT_WORKERS_FNS_GRADATION=101-250 (profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION); raw.REGION=Москва (profile:U_10529:raw.REGION) | conditional: Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить. |
| vedomosti_economics_3df4d6cbe7d2 x U_105459 | Силуанов: МРОТ в России достигнет 35 000 рублей к 2030 году | raw.AMOUNT_WORKERS_FNS_GRADATION=16-100 (profile:U_105459:raw.AMOUNT_WORKERS_FNS_GRADATION); raw.REGION=Москва (profile:U_105459:raw.REGION) | conditional: Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить. |
| prime_a561f7468df2 x U_111822 | Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч | raw.AMOUNT_WORKERS_FNS_GRADATION=Менее 15 (profile:U_111822:raw.AMOUNT_WORKERS_FNS_GRADATION) | thematic: Общая статистика или социальная новость не устанавливает применимость конкретной меры к работодателю. |
| lenta_economics_0e70e42511ad x U_27148 | В России рассказали об отсутствии документов на поставки дизтоплива в США | raw.FTS_FLAG=1.0 (profile:U_27148:raw.FTS_FLAG); raw.FTS_COUNTRY_NAME=['США'] (profile:U_27148:raw.FTS_COUNTRY_NAME) | thematic: Страна ФТС не доказывает нужный товар, маршрут, контрагента или валютную экспозицию. |
| vedomosti_economics_3e4996ab3495 x U_111822 | Володин поддержал идею повысить налоги для золотодобывающих компаний | raw.MAINOKVED_CODE=41.20 (profile:U_111822:raw.MAINOKVED_CODE); raw.MAINOKVED_NAME=Строительство жилых и нежилых зданий (profile:U_111822:raw.MAINOKVED_NAME) | thematic: Не подтверждены статус адресата регулирования и точная применимость правила; общего ОКВЭД недостаточно. |
| lenta_economics_f3f87595fbc2 x U_19717 | ЦБ Турции снизил ключевую ставку | raw.CL_PRODUCT_LOA_MARK=1.0 (profile:U_19717:raw.CL_PRODUCT_LOA_MARK); raw.CL_PRODUCT_LEA_MARK=1.0 (profile:U_19717:raw.CL_PRODUCT_LEA_MARK); raw.CL_PRODUCT_DEP_MARK=1.0 (profile:U_19717:raw.CL_PRODUCT_DEP_MARK) | thematic: Не подтверждено финансирование или размещение средств в юрисдикции иностранного центрального банка. |
| vedomosti_economics_d6fac97d8f54 x U_111822 | МЭА ухудшило прогноз падения мирового спроса на нефть в 2026 году | raw.MAINOKVED_CODE=41.20 (profile:U_111822:raw.MAINOKVED_CODE); raw.MAINOKVED_NAME=Строительство жилых и нежилых зданий (profile:U_111822:raw.MAINOKVED_NAME) | no_match: Товарная и договорная экспозиция компании не подтверждена. |

## H. Human review

[review-packet.md](ml042/review-packet.md) и [review-packet.json](ml042/review-packet.json): **57 реальных пар**, seed=42 стратификация плюс обязательные regression cases. Включены сильные/слабые, прежние принятия, отрицания и типы без Matches. Основная часть не содержит automatic verdict, acceptance flag или score. У всех одинаковый набор company columns/provenance и нейтральные вопросы о канале/неизвестных условиях. Автоматические bridge/missing/reasons и baseline/new решение находятся отдельно в `ml042/review-key.json` (UNBLINDING).

Пользователь и второй ML-разработчик независимо копируют JSON, заполняют `reviewer`, `human_decision` (direct/conditional/thematic/no_match), `notes` с ссылками на цитату и признак. До фиксации ответов не открывать key, разделы F/G этого отчёта и результаты evaluation. После фиксации сравнить разногласия, явно сохранить adjudication и происхождение меток. Сейчас все human labels пусты; independent human review не выполнен. Стратифицированный пакет не оценивает population precision без весов; recall требует дополнительно размеченных отклонений.

Вопросы: достаточно ли регистрации+положительного штата для conditional МРОТ при неизвестной юрисдикции контрактов; какой подтверждённый контекст юрисдикции нужен для короткого «ЦБ»; насколько консервативен запрет document-only; какие реальные экспозиции нужно добавить профилям. Решения разработчика не названы independent human gold.

## I. Персональные ленты и Inspector

| Company | Baseline cards | New cards |
|---|---:|---:|
| U_111822 | 6 | 0 |
| U_19717 | 15 | 3 |
| U_102920 | 15 | 3 |
| U_27148 | 21 | 3 |

New distribution (cards: company count): {'3': 98, '0': 17}. Zero IDs: U_111822, U_149841, U_175851, U_183405, U_199017, U_200890, U_230387, U_235727, U_236447, U_276153, U_31505, U_339170, U_3642, U_399189, U_401523, U_408263, U_99802.

В существующий Inspector добавлены Matcher baseline/economic/2, фильтр четырёх уровней, все 115 компаний одного Event, все 424 Events компании (пагинация по 150), причины отказов, цитаты и provenance положительных решений, delta карточек. Загруженная версия явно указана отдельно от выбора следующего запуска. Legacy recordings остаются доступны как baseline-сравнение; старые слабые пары блокируются сервером до Analyst. Business Analysis получает версию candidate и строго перепроверяет его. Простая тематическая связь не выдаётся за готовую рекомендацию. Role-neutral ranking сохранён, новое role ranking не выдумано.

## J. Следующее улучшение данных

Company Profiles: действующая юрисдикция сотрудников/договоров и дата штата; категории фактического товара и доля экспозиции; маршруты/контрагенты/валюты; регулируемый статус; финансовые остатки и условия. Требуются provenance, актуальность и допустимый scope, а не предположение из ОКВЭД. NewsEvent: exact mentions/spans, точный предмет/адресат меры, юрисдикция центрального банка, раздельные proposal/forecast/occurred. Расширять gazetteer только с fixtures и подтверждёнными цитатами. Большой новый классификатор сейчас не нужен.

## K. Запуск и проверки

Из корня репозитория, существующее окружение:

```powershell
& ml/.scratch/venv/Scripts/python.exe -m ml.workflow_inspector_v1 --port 8872
# Открыть http://127.0.0.1:8872; выбрать snapshot-glm, Matcher, компанию;
# нажать «Matching из корпуса». Не выбирать Live для offline replay.
& ml/.scratch/venv/Scripts/python.exe -m ml.company_event_matching_v1.evaluate_quality
& ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/event_corpus_v1 ml/workflow_inspector_v1 ml/news_events_v1 ml/company_event_matching_v1 ml/business_analysis_v1 -q
& ml/.scratch/venv/Scripts/python.exe -m ruff check ml/company_event_matching_v1 ml/business_analysis_v1/engine.py ml/event_corpus_v1/report.py ml/workflow_inspector_v1
node --check ml/workflow_inspector_v1/app.js
git diff --check
```

Только evaluation/replay полного корпуса требуют сохранённого ignored snapshot-glm. Regression fixtures переносимы в Git и содержат реальные Events, а не синтетический gold. `pytest ml` без настройки импортов падает на существующем автономном тесте company_profiles (`from pipeline import ...`); основной командой выше проверяются все затронутые pipeline modules. Отдельный company_profiles suite запускается с его каталогом в PYTHONPATH.

Финальные проверки: 206 pytest PASS по затронутым pipeline modules, отдельно 7 company_profiles PASS; Ruff check/format, Node syntax, diff check PASS. Полный replay обеих версий: 424 Events, 48 760 пар, 0 outbound HTTP; все 3 965 исходных SHA256 и таблицы ledger сохранены. Browser smoke: baseline 6 → economic 0 у U_111822, 294 accepted всего, пагинация 424, 115 решений Event, reasons и conditional evidence. Подробности: [REVIEW.md](REVIEW.md) и [replay-verification.json](ml042/replay-verification.json).

Spec/Standards/Ponytail независимые агенты успешно завершили повторный статический review после первого usage limit. Standards/Ponytail: подтверждённых замечаний нет. Spec: обнаружены неизвестная юрисдикция ЦБ и потеря conditional gaps перед Analyst; оба исправлены и добавлены regression tests. Выполнены также собственные проверки: сохранение corpus/contracts, явные уровни/недостающие данные, обратная совместимость baseline, gate до платного Analyst, отсутствие новых зависимостей/LLM, только ML scope. Удаление сложных универсальных classifier/новых enrichment pipelines сознательно не потребовалось. Независимый human economic review пока отсутствует; code review его не заменяет.

## L. Рекомендация следующего этапа

Сначала независимо разметить 57 пар и разрешить разногласия по conditional scope, затем собрать небольшой подтверждённый набор экспозиций компаний и только после этого расширять sector/regulation/commodity matching. Extraction улучшать отдельным малым парным экспериментом exact-span prompt, сохраняя frozen ML-04.1 как контроль. Массовые новые запросы и увеличение candidates как целевой метрики не нужны.
