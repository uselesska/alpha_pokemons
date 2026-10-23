# P01 — ML Core: карта, аудит и handoff

Дата: 2026-10-23. База: origin/main 4f2ece91c7d0b255c4c22fbd77a7d7f32d32bf28, fetch выполнен. Ветка codex/ml-product-hardening-p01. Изменения только ml/. Сервисы и общие контракты прочитаны, не изменены. Живых LLM-запросов нет.

## Фактический поток и готовность

| Этап / владелец | Вход → выход; реализация / контракт | Ошибки, тесты и готовность |
|---|---|---|
| Ingest / Back-1 | publication → News/Go cluster/job; internal/ingest/pipeline.go, storage/news.go, migrations 0005 | URL idempotency, simhash; транзакция news+cluster+job. Extraction только первой публикации кластера. Go tests существуют, в P01 не запускались. READY_WITH_LIMITATIONS |
| Source context / Back-1 | body → snapshot title/lead; storage.News.Snapshot, ingest/snapshot | Snapshot не полный текст; 727 записей, 505 без lead по NE discovery. READY_WITH_LIMITATIONS |
| Extraction / ML | NewsSnapshot → Extraction → NewsEvent; news_events_v1/extractor.py, contracts.py, pipeline.assemble | Строгая схема, extractive facts/summary, abstention, safe ProcessingError. Offline tests. NE06: 17/30 принято, 6 принятых с первичными семантическими дефектами; BLOCKED для unattended enrichment, READY_WITH_LIMITATIONS как контролируемая библиотека |
| Annotation / ML + Back-2 writer | NewsEvent → to_annotation dict; migration 0006 payload/model/prompt | severity/embedding null, факты сохранены; offline adapter tests; DB writer NOT_IMPLEMENTED |
| Profiles / ML | CSV batch → 115 ML profiles; company_profiles_v1/pipeline.py, contracts.py, results | raw/derived/inferred разделены; units/period неизвестны, nullable/missing fields. load_profiles валидирует и отвергает duplicate ID. READY_WITH_LIMITATIONS |
| Matching / ML | validated profile + events + news map + optional Go clusters → list candidates; matching.rank | Source/quote/tag validation, abstention → [], conflicts fail closed; deterministic score/ties, tests/test_matching. READY_WITH_LIMITATIONS |
| Export / ML | candidates + events + snapshot/profiles → package + compatibility diagnostics; integration_v1/package.py | exact replay, hashes, duplicate rejection; 12 fixture cards, 3 saved/9 baseline. publishable_insights=0. READY_WITH_LIMITATIONS |
| Impact / ML | candidate+role+context → draft Insight | Не реализовано. NOT_IMPLEMENTED |
| Bank analytics / ML + Back-2 | реальные материалы банка → атрибутированные выводы | Corpus/retrieval не реализованы. NOT_IMPLEMENTED |
| Go integration / Back-2 + Back-1 | /agent/insight request → Insight | Go aiclient реализован; py-ai только health, wheel/Docker не включают ml. NOT_IMPLEMENTED |
| Review/publish / Back-1+Back-2+Front | draft → verified/rejected → published | Go читает published; Python gate отсутствует. NOT_IMPLEMENTED |
| Quality monitoring / ML+Back-2 | labels/results → metrics/alerts | Offline eval существует; runtime drift/quality gates отсутствуют. READY_WITH_LIMITATIONS offline, NOT_IMPLEMENTED runtime |

Импорты: matching → company_profiles.contracts + news_events.contracts/pipeline; integration.package → matching + news_events.pipeline + radar_ai.schemas/export. NewsEvent не зависит от radar_ai. Последняя зависимость требует services/py-ai/src в import path (integration conftest делает это только для тестов). Profile integration ранее импортировал верхнеуровневый contracts и падал при package import: исправлено с сохранением script mode. Batch/verify остаются offline script entrypoints, не runtime API. Существующий feature-map/README — черновик; YAML loader в py-ai пока отсутствует.

## Риски по приоритету

1. **Высокий:** валидные цитаты не доказывают правильные category/modality; NE06 выявил 6 ошибок в accepted set. Review обязателен. Не публиковать автоматически.
2. **Высокий, исправлен:** пустая/пробельная tag quote проходила substring check и могла обосновать relevance. checked теперь отвергает её до scoring.
3. **Высокий, исправлен:** read_events игнорировал противоречия внешних annotation fields и payload (news_id/model/facts). Теперь присутствующие дублированные поля сверяются с to_annotation; неполные envelope по-прежнему допустимы.
4. **Блокер runtime, исправлен:** package import profile integration ломался из-за `from contracts`. Относительный import в package mode, прежний в script mode.
5. **Блокер продукта:** нет worker/API/writer и deployment ml; профили ML не равны Go CompanyProfile, monetary units не подтверждены. Не подставлять их молча.
6. **Высокий:** кандидат 0–100 relevance не равен Insight 0–1 relevance, impact/confidence/role/trace отсутствуют. integration_v1 намеренно отклоняет прямую совместимость.
7. **Средний:** file ledger ограничивает один sequential run, не общий дневной бюджет/конкуренцию. Retry возможен до двух dispatches; timeout может означать неизвестный расход. Backend обязан координировать quota/leases/restarts.
8. **Средний:** matching O(companies × events), validation повторяется; export повторяет ranking. Для 115×727 нет основания добавлять индекс/новый ranker без замеров. LLM на каждую пару не нужен.

## Grill with Docs: решения и отклонённые альтернативы

Проверены крайние сценарии: нет lead → title-only facts с gaps; invalid JSON → ProcessingError; валидная ошибочная семантика → review; forecast/proposed сохраняются как modality; нет match → []; incomplete profile → schema error либо documented nulls; forged quote/source → fail closed; duplicate news → Go cluster routing, rank stable selection. Cluster winner сохраняет provenance выбранной публикации, не агрегирует доказательства всех дублей.

- Новый facade/class? Нет: load_profiles/read_events/rank/to_annotation уже покрывают handoff. Обоснование изменения — только три воспроизведённых дефекта выше.
- Изменять NewsEvent? Нет: текущие поля сохраняют facts/modality/provenance; проблема семантического качества не решается новой схемой.
- Менять extractor/второй LLM? Нет: нет нового blind evaluation и бюджета, extract/2 остаётся production default, extract/3 не продвигается.
- Дополнительное ранжирование/framework? Нет: нет измеренного провала recall/latency, текущий score честно ограничен relevance.
- Очередь/API/БД внутри ml? Нет: backend уже владеет транзакциями, leases и contracts.

Это документальная проверка решений в рамках утверждённого P01, не заявление об интервью или независимой экспертной верификации фактов. Новых архитектурных решений, требующих согласования P02/P03, не внедрено.

## Минимальный runtime contract для Back-2

Запуск из repository root, установлен pydantic/httpx; services/py-ai/src доступен только для integration exporter.

1. `read_snapshot(path)` → `(list[NewsSnapshot], duplicate_count)`, invalid row/conflicting IDs → ValueError с номером строки. Backend может сам создать NewsSnapshot из своих данных.
2. `Extractor.process(news)` → NewsEvent либо `ProcessingError(code, reason=...)`; injected MockTransport для offline; live по умолчанию запрещён. Созданный extractor закрыть через close. `assemble(news, extraction, processing)` проверяет support для уже полученного Extraction.
3. `load_profiles(path)` → validated list; `{p['company_id']: p for p in profiles}[company_id]` → profile, unknown ID → KeyError. Не генерировать fallback profile.
4. `read_events(path, news_by_id)` → validated NewsEvent list из bare event/annotation JSONL; `ValueError` для schema/evidence/envelope conflicts, `KeyError` для неизвестной публикации. Не считать результат только model_validate доказанным событием.
5. `rank(profile, events, news_by_id, clusters=None)` → candidates; profile обязан происходить из load_profiles. `[]` означает отсутствие поддержанных совпадений, не отсутствие риска. Все cards review_required, факты и profile source refs обязательны.
6. `to_annotation(event)` → existing annotation shape; persistence/idempotency/cluster identity/ретраи принадлежат backend. Не вызывать этот adapter с непроверенным event.
7. `export_package` — offline fixture/replay verifier, привязан к committed snapshot/profile/schema; не runtime service. Не отдавать candidates в AnalysisResult.insight.

Backend логирует job/company/news ID, версию prompt/model, duration/tokens/cache/code/reason; provider text/headers/secrets не логирует. Catch ValueError/KeyError/OSError на границе worker, сохранить безопасный failure code, без создания Insight. ProcessingError уже allowlisted; не превращать исключения в пустой success.

Источник, event и company identity: news_id = Go publication ID, source_ref=news:<id>, company_id=U_<digits>; event_id по умолчанию publication ID или явно переданный Go cluster ID. Не изобретать второй event registry. File cache включает request/prompt/schema/gateway; live model не обещает детерминизм даже temperature=0. Exact replay committed fixtures воспроизводим, общий job retry должен быть идемпотентен в backend.

Подробнее: ../news_events_v1/docs/ne06-results.md, ../company_event_matching_v1/BACKEND.md, ../integration_v1/HANDOFF.md. Следующие тикеты: ROADMAP.md; проверки: VERIFICATION.md.
