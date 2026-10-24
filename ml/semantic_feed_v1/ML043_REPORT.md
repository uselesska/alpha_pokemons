# ML-04.3 — Semantic Candidate Recovery & Personalized Feed

Результат: реализован и проверен offline-маршрут Discovery → opt-in Semantic
Matching/cache → предложенная лента в существующем Inspector. Расширение охвата
измерено. Реальные semantic-решения, разнообразная подтверждённая лента и paired
reasoning benchmark **не получены**: Gateway не раскрывает проверенные цены,
валюту budget и поддерживаемые reasoning settings. Требование безопасного
бюджетного допуска остановило платный pilot до первого inference. Этап нельзя
считать полностью принятым по исходным acceptance criteria.

**A. Git и сохранность.** Ветка `ml-04-3-semantic-feed` создана от
`9c32f3d13184a24202b7dd4df3cc71684040e688` (`ml-04-2-matching-quality`).
Исходный dirty state: только untracked `ml/runtime_v1/`; он не изменён и не
включён в коммит. Изменены новый `ml/semantic_feed_v1/`, HTTP wiring и отдельная
панель существующего `ml/workflow_inspector_v1/`. Team Backend/Frontend,
Analyst7/Gate4/Critic7, extraction defaults, Company Profiles и старые raw
responses не менялись. Нет push, PR, merge или reset.

Backup ML-04.1: SHA256 архива и CRC всех 3965 members верны; совпали все
3965 текущих файлов из manifest и 727 канонических raw-response fingerprints.
`snapshot-glm`: 727 записей, 424 Event, 253 extraction_failed, 50 insufficient_data.
115 Company Profiles сохранены. Подробности: `reports/integrity-audit.json` и
`reports/input-manifest.json`. Проверка не включала пробное восстановление.

**B. Candidate Discovery.** `discovery/1` переиспользует baseline features,
добавляет наблюдаемые workforce/product признаки по типу события, подтверждённую
географию ФТС для всех типов и небольшие лексические семейства предмета события
и деятельности компании. Проверяются исходные цитаты и profile provenance.
Сами совпадения имеют статус research, не доказанного влияния. Приоритет служит
порядку просмотра; отсутствующие market/contract/jurisdiction условия видимы.

Все 424 × 115 = 48760 пар рассмотрены без нового extraction. Найдены 4443 пары
по 113 событиям, девять типов: labour_market 2300, key_rate 1635,
commodity_prices 199, other 94, logistics 93, corporate 59, sanctions 24,
inflation 21, regulation 18. Все 294 economic/2-положительных пары восстановлены,
пропусков относительно этого машинного набора нет. Это не измеренный recall.
Top-K не применяется. Для GLM пользователь явно отмечает 1–30 пар; local pool
не обрезается. Перекос к ставке/труду остаётся, поэтому pilot должен включать
разные предметы, exposure и отрицательные контрпримеры.

**C. Semantic Matching.** Версия `semantic/1`, модель `z-ai/glm-5.3-flash`,
`semantic-prompt/1`, `semantic-decision/1`, temperature=0, max_tokens=3000.
Вход: проверенный Event и его modality, факты/цитаты, полный сохранённый title/lead
той же публикации, relevant raw features с CSV provenance, Discovery и пробелы.
Персональные связи/полные банковские таблицы не отправляются.
Снимки prompt/schema и их fingerprints сохранены; ключ cache включает полный
контекст, Event/Profile fingerprints, Discovery, prompt/schema, модель, reasoning
и generation settings. Старые cache/raw не перезаписываются. Offline miss —
`verification_unavailable`, никогда не автоматический платный запрос.

Schema включает пять заданных решений, evidence refs, economic bridge,
realization conditions, missing evidence, rationale и reviewer status; дополнительно
modality и unsupported premises. Проверяется source/profile identity, принадлежность
ссылок, неактивные product flags, modality и обязательные условия conditional.
Существование ID не доказывает правильность экономического вывода. Все решения
остаются `ai_assisted_pending_review`, `independent_human=false`; опубликованной
подтверждённой production-ленты из этих результатов не создаётся.

**D. Gateway и reasoning benchmark.** Реальные GET `/key/info`, `/v1/models`,
`/model/info` вернули 200. Ключ разрешает GLM. Наблюдённые spend=47.19308526897297,
max_budget=500, remaining=452.80691473102703; это снимок, не текущий баланс.
Reset: 25 октября 2026, 03:00 МСК. Metadata отдельно указывают max_input_tokens
и max_output_tokens=1048576. Это рекламируемые пределы Gateway, не подтверждение
того, что запрос с таким output будет принят или экономически безопасен.
Цена input/output, денежная единица budget, включение reasoning в output cap и
список поддерживаемых reasoning_effort отсутствуют. `high` не объявлен поддержанным.

Результат preflight: `verified_gateway_pricing_unavailable`. Реальных semantic
LLM attempts=0, новых оплаченных tokens=0, дополнительные inference-затраты=0;
фактическая стоимость одного будущего вызова и его latency неизвестны.
Frozen paired pilot содержит 24 development-пары с теми же исходными данными,
prompt/schema и параметрами; отдельный holdout — 12 пар/6 предметных семейств.
Сравнение current/deeper reasoning не выполнялось. Нельзя утверждать, что более
глубокий reasoning помог, повысил JSON validity или экономическую точность.

Scheduler последовательный: shared durable ledger и OS lock, свежий balance
до/после dispatch, проверенные monetary bounds, >70 после резервов, reset-stop,
immutable raw reservation/result, no hidden retries. Неопределённые расходы
сохраняются потраченными. Даже successful upper bounds удерживаются до reset —
консервативный известный лимит, который может остановить запуск раньше нужного.
Автоматического продолжения после reset нет. Concurrency=1; pool=2 не включался.

**E. Baseline / economic/2 / semantic.** На полном корпусе baseline даёт
1470 кандидатов/21 Event, economic/2 — 294 conditional/3 Event. Discovery даёт
4443 research pairs/113 Event. Semantic/1 на реальных данных не оценён; 0 новых
карточек означает отсутствие inference, а не 48760 экономических отказов.

Все 57 review-пар диагностированы без чтения `review-key.json`: 6
supported_conditional, 20 thematic_needs_evidence, 31 no_match. Это AI-assisted
оценки, не независимые human labels. Baseline принимает 25 из этих пар; diagnostic
acceptance-disagreement proxies: 25 ложных принятий и 6 пропусков. Economic/2
принимает 6, совпадает с AI acceptance partition. Семантические решения для всех
57 пока unassessed. Эти числа не подтверждают precision/recall ни одного Matcher.
Полная таблица с source facts и company provenance — `reports/review-diagnostics.*`.

**F. Реальные примеры.** Три дополнительных допустимых semantic-кандидата не
заявляются: платной проверки не было. Примеры диагностики:

- P04, `vedomosti_economics_c2b3109dc4bd` × U_102920: «МРОТ ... 28 935 ... в 2027»;
  workforce 101–250, Санкт-Петербург. Допустим условный employer channel при
  принятии нормы и наличии затронутых зарплат; размер ФОТ не известен.
- P08, `cbr_events_215d3dba6fb0` × U_3263: публикация резюме обсуждения ставки,
  `CL_PRODUCT_LEA_MARK=1.0`. Это информационная публикация, не изменение ставки
  или договора. Нужны содержание документа и договорный канал.
- P13, `lenta_economics_f4d0150d0da1` × U_27148: резерв дизеля для отопления США;
  ОКВЭД 46.71.9, ФТС=1, страны ОАЭ/США/ГАНА. Сильная исследовательская гипотеза,
  но heating diesel и участие в конкретном рынке не установлены.
- P16, `lenta_economics_f3f87595fbc2` × U_19717: снижение ставки Турции;
  LOA/LEA/DEP=1, ФТС Турция. Товарная внешняя торговля не подтверждает турецкое
  финансирование. Условие основной экспозиции остаётся недоказанным.
- P47, `lenta_economics_73c300cef5a0` × U_19717: прогноз заседания «ЦБ»;
  те же продукты. Проверены весь сохранённый title, URL, категории и corpus source:
  lead пуст. Российская юрисдикция не подтверждена доменом издания. Требуется
  source-enrichment точной статьи, прогноз должен оставаться прогнозом.
- P54, `vedomosti_economics_bb9c0b5af81f` × U_225628: lead подтверждает оплату
  запросов к СМЭВ с ноября 2025. ОКВЭД 46.90 и лизинг не доказывают использование
  СМЭВ этой компанией, плательщика и число обращений.
- Отрицательные: американская безработица × бизнес без международной экспозиции;
  прибыль ММК × посторонний строитель; налоги золотодобычи × иной профиль.
  Совпадение workforce, стройматериалов или общего слова «бизнес» не создаёт
  основной economic bridge. P01: нефтяной прогноз × U_111822, ОКВЭД 41.20,
  ФТС=0, не подтверждает нефтяных контрактов.

**G. Три компании и лента.** U_27148: baseline21, economic3, Discovery92;
U_19717: baseline15, economic3, Discovery76; U_111822: baseline6, economic0,
Discovery23. У первых двух старые economic-карточки — три отдельных сообщения
о МРОТ, одна экономическая тема. У третьей нет принятых economic-карточек.
Для всех троих новых semantic-supported карточек 0, качество и разнообразие
semantic feed не измерены. Все исходные публикации сохранены отдельно; карточка
условной применимости сохраняет modality/conditions и полный trace. Тематическая
близость отображается без утверждения тождества событий. Полные counters и
старые заголовки — `reports/discovery-summary.json`.

**H. Проверки и Inspector.** Финальный общий pytest: 239 passed за 64.27s,
включая 33 semantic tests; отдельно 7 profile tests. Ruff check/format,
JS syntax и git diff --check прошли. В предыдущем общем прогоне нестабильный
старый HTTP-test получил Windows socket reset; отдельно и в повторном общем
прогоне он прошёл. Этот transport flake не объявляется исправленным.
Новые проверки покрывают source/profile identity, invalidation,
positive/negative Discovery, unsupported premises, false product flags, modality,
schema parity, malformed replay, resume, budget lock/reservation/reset,
metadata price refusal и одновременную запись/polling на Windows. Последняя
гонка обнаружена browser smoke и исправлена общей storage lock.

Финальный Chrome smoke: snapshot-glm → U_27148 → 424 Event / 92 Discovery
пары → выбранная пара → offline replay complete1/1, cache0, API attempts0,
tokens0, ошибок нет. Проверены фильтр verification_unavailable и переход
News → Event → Candidate → Decision в inspector; скриншот
`reports/browser-smoke.png`. Cache miss не был заменён выдуманным решением.

Статусы Spec/Standards/Ponytail review и оставшиеся ограничения — `REVIEW.md`.
Контекст всех727 новостей сверен: 505 title-only,222 lead,0 потерь lead. Нет
mass re-extraction, remote source-enrichment или изменения старых Event.

**I. Решение.** Discovery расширяет локальный исследовательский охват и
сохраняет все известные economic/2 positives. Помощь GLM reasoning и прирост
экономически обоснованных semantic-кандидатов пока не измерены. Новые типы
дошли до исследовательского пула, но не стали подтверждённой аналитикой.
Для разнообразной ленты не хватает подтверждённой товарной/рыночной экспозиции,
валюты и условий финансирования, субъекта регулирования/СМЭВ и source-контекста
некоторых прогнозов. Targeted enrichment должен добавлять только эти проверяемые
поля, с отдельной версией и provenance. Default менять рано; semantic/1 оставить
opt-in. Следующий этап — верификация Gateway monetary/reasoning contract,
4-case sequential smoke, затем frozen24 paired pilot, ошибка-анализ и holdout12;
human gold нужен отдельно до утверждений о precision/recall.

**ВОПРОСЫ ДЛЯ CHATGPT**

1. Где получить авторитетные Gateway price/currency и reasoning/output accounting,
   чтобы вычислять верхнюю стоимость запроса и безопасно открыть pilot?
2. Достаточны ли explicit realization conditions для conditional financing channel,
   если наблюдается продукт, но не известны действующий долг/валюта/repricing?
3. Какой минимум targeted enrichment приоритетнее: commodity contracts,
   юрисдикция финансирования, SMEV usage или полный source lead для ставки?
4. Кто размечает независимый human gold и как отделить основной exposure gap
   от обычного условия реализации без подбора критерия под готовые ответы?
