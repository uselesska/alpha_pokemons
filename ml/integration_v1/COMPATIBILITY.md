# Реальные контракты, без заполнения неизвестного

Источники: [Insight Schema](../../contracts/schemas/insight.schema.json),
[модель](../../services/py-ai/src/radar_ai/schemas/insight.py),
[Go client](../../services/go-api/internal/aiclient/insight.go),
[internal API](../../contracts/internal-api/ai-api.yaml).

| Candidate | Insight 1.0 | Статус / действие |
|---|---|---|
| schema_version=insight-candidate/1 | schema_version=1.0 | Разные типы; замена версии не является адаптацией |
| company_id | company_id | Формат совпадает ^U_[0-9]+$; реальные значения сохранить |
| news_id, event_id | event + DB news_id/cluster_id | В JSON Insight нет этих верхнеуровневых полей; cluster bigint назначает Go, publication ID не cluster ID |
| title/event_type | event.title/event_type | Перенос; published_at брать из источника, date_guessed из processing |
| facts quote/field/assertion_status | event.facts kind/text/source_ids/feature_refs | Цитата → text, kind=fact означает факт публикации утверждения, а не подтверждение прогноза; сохранить модальность в тексте/trace |
| sources | sources | Добавить type=news, excerpt, publisher при наличии; без фиктивных URL; профили добавить отдельными sources |
| matched_features path/value/evidence | relevance.matched_features ref/label/weight | raw.CL_PRODUCT_LOA_MARK → CL_PRODUCT_LOA_MARK; derived.payments.outgoing.sector_exposures:41 → counterparty_okved_outgoing:41; уникальные refs, value/evidence оставить в sources/trace |
| score 0..100 | relevance.score 0..1 | Делить на 100; weight также /100, cap общего score сохранён; не impact.score |
| explanation/hypothesis | relevance.explanation/why_it_matters | ai_inference, все source_ids/feature_refs должны разрешаться |
| limitations | data_gaps | Сохранить; добавить отсутствие позиции банка и оценки эффекта |
| provenance, processing, verification_status | нет прямых полей | Extra fields запрещены; trace/sidecar либо отдельный candidate API, иначе Front теряет различие baseline/Gemma и статус |
| нет | id, role, created_at, trace_id | Backend назначает ins_*, реальную роль, UTC время, существующую tr_* трассу |
| нет | headline | Нужен проверенный вывод до 200 символов, нельзя незаметно обрезать прогноз до утверждения |
| нет | impact.direction/level/score, confidence | Блокер: нет unknown/null; neutral/low/0 не эквивалентны неизвестному. Нужна согласованная политика оценки либо отдельный candidate UI |
| нет | risks/opportunities/actions/bank_view | Пустые массивы допустимы; bank_view=[] + gap; никаких alfa_view или alfa: ссылок |

Результат: **0/12 полноценный Insight**, **12/12 воспроизводимые candidates**.
В package.compatibility перечисляются фактические missing_required и extra/literal
ошибки, не вручную составленный список. Полного Insight-адаптера нет: он потребовал
бы выдумать обязательную оценку эффекта. Восемь существующих Insight fixtures валидны,
но это не ML-результаты данного среза.

## ID: формат совместим, множества данных разные

ML: U_102920, U_10529, U_105459 в примерах, 115 профилей в исходнике.
Fixtures и seeded demo users: U_9000001, U_9000002, U_9000003.
Полные множества ML/fixture компаний не пересекаются (контрактный тест).
Нельзя переписать company_id кандидата и сохранить evidence прежней компании.
DemoTokens проверяет Factory.HasCompany; API_MOCKS=true сам по себе сохраняет
настоящую авторизацию. AUTH_DEMO_TOKENS=true — отдельный явный локальный режим,
не production решение. /feed выбирает компанию из viewer, не из query company_id.

## ML Profile ≠ Go CompanyProfile

ML raw/derived/provenance/gaps и Go industry/scale/location/bank_products/foreign_trade/
group/counterparties различаются. Немонетарные флаги и явно наблюдаемые страны можно
сопоставить с сохранением null. ФНС/СПАРК — диапазоны, не точная численность.
Go profile не содержит ML evidence source-row/hash и не заменяет ML-профиль.
ML external_confirmed исключает intragroup и group_unknown; Go платежные метрики
включают intragroup, поэтому знаменатели различны. REVENUE_COMPANY/PAY_AMT не имеют
доказанной денежной единицы/периода; запрещён автоматический перенос в RUB поля.
Существующий ml/company_profiles_v1/integration.py требует полных рёбер и явного
rub_units_evidence; NE-08 его не вызывает.

| Точный ML path | Go JSON path | Разрешённое преобразование / блокер |
|---|---|---|
| company_id | company_id | Без изменения значения |
| raw.MAINOKVED_CODE / raw.MAINOKVED_NAME | industry.okved_code / industry.okved_name | Строка, пустое → null |
| raw.REGION / raw.CITY | location.region / location.city | Строка, пустое → null; без геокодирования |
| raw.AMOUNT_WORKERS_FNS_GRADATION / raw.AMOUNT_WORKERS_SPARK_GRADATION | scale.employees_fns / scale.employees_spark | Сохранить диапазон строкой, пустое → null |
| derived.products.CL_PRODUCT_RKO_MARK | bank_products.rko | bool/null без изменения |
| derived.products.CL_PRODUCT_GAR_MARK | bank_products.guarantees | bool/null без изменения |
| derived.products.CL_PRODUCT_LOA_MARK | bank_products.loans | bool/null без изменения |
| derived.products.CL_PRODUCT_LEA_MARK | bank_products.leasing | bool/null без изменения |
| derived.products.CL_PRODUCT_DEP_MARK | bank_products.deposits | bool/null без изменения |
| derived.products.CL_PRODUCT_ZPP_MARK | bank_products.payroll | bool/null без изменения |
| derived.products.FACTORING_MARK | bank_products.factoring | bool/null без изменения |
| derived.fts.flag / derived.fts.reported_countries | foreign_trade.has_customs_data / foreign_trade.countries | bool/null и список наблюдаемых названий; не импорт/экспорт |
| derived.group.group_id / derived.group.observed_members | group.id / group.known_companies_count | Наблюдаемые ID/count, не полная группа и не консолидация |
| raw.REVENUE_COMPANY / derived.scale.annual_revenue_numeric | scale.annual_revenue_rub | Блокировано до подтверждения единиц; после подтверждения decimal string, не float |
| derived.payments.incoming/outgoing | counterparties.incoming/outgoing | Не прямое соответствие; полные nonself рёбра, включая intragroup, пересчитать через существующий адаптер только с RUB evidence |
| нет достоверной даты среза | data_updated_at | null; не дата экспорта |
| исходный профиль из dataset | data_source | dataset, не demo_fixture; preview не требует поддельного Go profile |
| data_gaps/provenance | data_gaps + отдельный trace/sidecar | Provenance не помещается в Go Profile; Complete() пересоздаёт data_gaps, поэтому хранить ML ограничения отдельно |

Это карта отдельных полей, а не полный Go Profile: обязательные денежные поля
counterparties остаются блокером. Не заполнять их нулями ради прохождения схемы.

## Внутренний HTTP контракт тоже не принимает Candidate

InsightRequest содержит company_id/role/Go CompanyProfile и news title/text/link;
это не NewsSnapshot: нет source news_id/source_id/published_at/date_guessed/lead.
Back-2 нужен сохранённый source context по request_id либо согласованное расширение
запроса; нельзя придумать ID/дату или произвольно превратить body в lead. title может
быть 500 символов в HTTP против 2000 в snapshot, text 60000 против lead 500.
AnalysisResult relevant требует полного Insight; candidate нельзя положить в insight.
Пока данных для оценки недостаточно, допустим insufficient_data + insight=null с
честным explanation; это не доставляет карточку в /feed. /agent/insight и /agent/chat
в Python пока не реализованы; api/__init__.py содержит только /health.
