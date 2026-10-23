# NE-05 — controlled Gemma prompt experiment

Date: 2026-10-23 (Moscow). Base aa14223, branch codex/ml-news-events-v1. Initial tree clean. Latest user instruction authorized 30 new attempts and superseded the attachment's earlier offline-only rule. Prior NE-04 five attempts are excluded.

## Outcome

Recommend **extract/3 as the development candidate**, with no automatic production promotion. Current production default remains extract/2; experiment overrides prompt only inside its process. v3 improves semantic category/modality performance, but **is not ready for autonomous Back-2 enrichment**: only 5/10 final control annotations pass strict local validation; accepted-and-correct category and modality are each 4/10. No evidence validator, payload schema, taxonomy or production attempt limit was weakened or expanded. No extra model calls to repair output.

Executed exactly 6 + 6 + 8 + 10 = 30 additional physical dispatches. 29 HTTP 200 responses; one no-response interruption, counted and not replaced. No retry/fallback physical dispatch occurred. The local one-attempt case ledger prevented automatic transport retry. Its resulting budget_exhausted error on that interrupted case describes the per-case retry ceiling, NOT monetary exhaustion or the 30-attempt experiment ceiling. Exact transport subtype was not preserved; approximately 30-second latency is consistent with timeout but does not prove its subtype.

## Versions and controls

- Baseline six: preserved extract-v2.txt, exact current prompt at aa14223.
- Paired six and eight new development records: new extract-v3.txt, Russian instructions defining existing categories, topic independent of modality, observed expectation changes versus forecasts, literal numeric slots, explicit abstention gaps and quote/attribution consistency. Root causes and stage plan recorded in ne05-plan.md before calls.
- Final ten: same v3, frozen after twenty development dispatches and before any control call. SHA256 `3e67e13cee2c8e76ea7dceea91842208e0d1ea9d1adb69029433348bcabb82f5`; ne05-control-freeze.json contains the freeze. No prompt change or control-driven tuning followed.

All request input is NewsSnapshot only; frozen reference labels never enter model messages. All source news, 115 profiles and labels remain unchanged. Control selection was fixed at plan time, ten of fifteen originally unused control cases; remaining five are still untested. This control sample is now evaluated and must not be described as fresh in future experiments.

Limiter: fixed NE-05 storage, no configurable run ID, persistent pre-dispatch counter cap 30, exclusive lock and corruption checks; per-case cap 1 leaves production cap <=5 unchanged. Phase completion and development-analysis checkpoint required; stage prompt hashes checked. Tests verify 31st reservation blocked across restarts, bad state fails closed, request-hook reserves a slot and non-JSON quota response persists STOP across restart. Partial output retained. No ledger reset/replacement on the interrupted request.

Public gateway sites did not provide accessible billing docs through browsing; confirmed tariff, remaining team balance and monetary cost remain UNKNOWN. Controls used: sequential calls, 2000 output-token cap, usage capture, 30-attempt ceiling, persistent STOP on 402/429 or quota/budget/credit/balance messages. No monetary exhaustion signal appeared. This is not proof of staying under the team's shared 500 RUB/day budget.

## Quality comparison

| Phase | n | Parseable JSON | Validated | Raw category | Raw modality | Accepted + correct category | Accepted + correct modality |
|---|---:|---:|---:|---:|---:|---:|---:|
| before: v2 | 6 | 6/6 | 4/6 | 3/6 | 3/6 | 1/6 | 1/6 |
| after: v3, same inputs | 6 | 5/6 | 4/6 | 5/6 | 5/6 | 4/6 | 4/6 |
| other: v3, new development | 8 | 8/8 | 4/8 | 8/8 | 7/8 | 4/8 | 3/8 |
| control: frozen v3 | 10 | 9/10 | 5/10 | 8/10 | 7/10 | 4/10 | 4/10 |

Raw correctness is diagnostic only: a correct category in a rejected response does not yield a usable annotation. The no-response item counts unsuccessful in all end-to-end rates; it has unknown usage. The before/after comparison is paired but small, includes repeat inference and one transport failure; causal attribution and confidence intervals are not established. No repeated runs to select lucky outcomes.

Raw category macro-F1: before 0.400; after 0.714; other 1.000; control 0.646. Failure/missing category is counted as a missing prediction class. Exact-reference fact P/R among retained unique quote passages: before 4/5 and 4/5; after 3/3 and 3/5; other 4/4 and 4/8; control 3/5 and 3/9. Alternative supported passages may be valid even when they do not match the reference verbatim. These are strict passage metrics, not independent factual truth.

Literal quote support is 100% among accepted facts, as expected from the validator, and **does not establish semantic precision**. Manual self-review of unique retained quote passages INCLUDING their modality gives: before 2/5, after 3/3, other 3/4, control 4/5. This review is authored by the implementer, not independent expert evaluation; it checks source assertion/modality, not publisher truth. Inflation output duplicates the same fact three times after the correction; unique-passage review does not count duplicates as extra correct facts. A proposal label attached to an expert opinion and announced attached to an already enacted emergency remain semantic defects despite exact quotes.

Structured numeric input-token coverage (numbers/dates slots versus digits occurring in input title+lead): before 2/6, after 4/6, other 1/2, control 5/17. Digit-bearing numeric-slot precision among accepted mentions: before undefined (0 mentions), after 2/2, other 1/1, control 3/3. Coverage includes years/dates, uses set overlap and is only a completeness proxy: it does not prove correct numerical role, units or economic interpretation. Missing relevant lead content and invalid-response rejection reduce end-to-end recall. Separate date-role/entity-role precision not independently annotated or measured; per-item review flags observed attribution errors instead.

Abstention: before, after and control each abstained correctly on their sole pre-labelled unanswerable input; precision=1/1 and recall=1/1 in each. Other development had no abstentions or negative references (P/R undefined). No unjustified abstention on these attempted inputs. This is too few negatives for a reliable refusal-quality estimate. Control answerable exact-reference coverage is 3/9, well below the proposed 70% gate.

Title-only control: 4 items, 3/4 accepted, 3/4 accepted-and-correct category, 2/4 accepted-and-correct modality. Full title-only fact P/R, macro-F1 and statistical uncertainty are not established by this report; do not claim all original spec gates passed. All metrics and counts in ne05-metrics.json; complete sanitized response artifacts stay in ignored storage.

## All 30 attempts and semantic self-review

| # | Phase / prompt | Publication | Accepted | Raw category / modality | Tokens in/out | Semantic review |
|---:|---|---|---|---|---|---|
| 1 | before / v2 | vedomosti_economics_563b3068a40f — Инфляционные ожидания россиян в сентябре выросли до 14,2% | yes | other / uncertain | 488/174 | Measured expectation change mislabelled other/uncertain; numeric slot omitted. |
| 2 | before / v2 | vedomosti_economics_361e7d41b303 — ОЭСР прогнозирует рост ВВП России в 2027 году на уровне 0,6% | yes | other / forecast | 489/185 | Forecast retained, GDP entity role weak; overlapping duplicate quote, missing 0.6 slot. |
| 3 | before / v2 | cbr_events_215d3dba6fb0 — Банк России публикует Резюме обсуждения ключевой ставки по итогам заседания 11 сентября | yes | other / uncertain | 453/179 | Rate communication mislabelled other/uncertain. |
| 4 | before / v2 | vedomosti_economics_2654dc60cac9 — Минфин предложил включить в налоговую базу по НДФЛ «пассивные» доходы | yes | other / uncertain | 487/132 | Tax proposal mislabelled other/uncertain. |
| 5 | before / v2 | vedomosti_economics_de04b54888e7 — Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года | NO | labour_market / forecast | 1025/161 | Correct raw topic/modality; spelled-out period in numbers rejected; mixed lead modality. |
| 6 | before / v2 | cbr_events_a0fd0cd21dd1 — Как попасть в реестр Банка России для работы на рынке криптовалют | NO | unknown / uncertain | 445/42 | Correct refusal intent, rejected for missing explanation gaps. |
| 7 | after / v3 | vedomosti_economics_563b3068a40f — Инфляционные ожидания россиян в сентябре выросли до 14,2% | yes | inflation / occurred | 1189/223 | Correct measured inflation expectation; duplicate fact repeated three times. |
| 8 | after / v3 | vedomosti_economics_361e7d41b303 — ОЭСР прогнозирует рост ВВП России в 2027 году на уровне 0,6% | yes | other / forecast | 1190/132 | Correct GDP forecast, literal 0.6% and 2027; quote intact. |
| 9 | after / v3 | cbr_events_215d3dba6fb0 — Банк России публикует Резюме обсуждения ключевой ставки по итогам заседания 11 сентября | yes | key_rate / announced | 1657/104 | Correct rate topic and publication modality; literal 11 September. |
| 10 | after / v3 | vedomosti_economics_2654dc60cac9 — Минфин предложил включить в налоговую базу по НДФЛ «пассивные» доходы | NO | None / None | unknown/unknown | No HTTP response; per-case cap prevents retry; usage unknown, not zero. |
| 11 | after / v3 | vedomosti_economics_de04b54888e7 — Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года | NO | labour_market / forecast | 1223/180 | Quote has invented trailing punctuation; forecast/observed clauses mixed. |
| 12 | after / v3 | cbr_events_a0fd0cd21dd1 — Как попасть в реестр Банка России для работы на рынке криптовалют | yes | unknown / uncertain | 1649/53 | Justified refusal, explicit gap, no invented event. |
| 13 | other / v3 | cbr_events_cee4f41f506c — Корпоративное и потребительское кредитование в августе продолжило активно расти | NO | corporate / occurred | 1150/198 | Correct topic/modality but invented quote suffix and duplicate passage. |
| 14 | other / v3 | vedomosti_economics_fd877af2f1b7 — Что власти хотят изменить в налогообложении в связи с атаками | yes | regulation / proposed | 1206/124 | Opinion lead labelled proposed; semantic failure despite supported words. |
| 15 | other / v3 | vedomosti_economics_1cbe0fe83c04 — Госдолг РФ в первом полугодии вырос на 2,4 трлн рублей | NO | other / occurred | 1185/130 | Correct raw numeric claim but invented quote suffix. |
| 16 | other / v3 | cbr_events_a334f1beced5 — Новые правила инвестирования для ПИФ | yes | regulation / announced | 1644/77 | New investment rules correctly regulation/announced; partial details. |
| 17 | other / v3 | vedomosti_economics_3304809c5984 — ЦБ считает жесткость ДКП достаточной для снижения инфляции | NO | inflation / opinion | 1184/147 | Correct opinion/topic, invented quote suffix rejected. |
| 18 | other / v3 | vedomosti_economics_a7a4b8556f77 — ЦБ: рост внутреннего спроса станет более сдержанным | NO | consumer_demand / forecast | 1181/92 | Correct forecast/topic; attributed entity not in selected quote rejected. |
| 19 | other / v3 | vedomosti_economics_d3f72427c1b1 — Инфляция в России ускорилась до 0,06% за неделю | yes | inflation / occurred | 1689/93 | Observed inflation, exact 0.06% retained. |
| 20 | other / v3 | vedomosti_economics_8ab6db1887e8 — ФАС подготовила проект единого закона о тарифном регулировании | yes | regulation / proposed | 1679/80 | Tariff law draft correctly regulation/proposed. |
| 21 | control / v3 | vedomosti_economics_7fe2107f1c37 — Правительство уточнило правила оплаты электричества для СНТ и гаражей | NO | regulation / announced | 1687/86 | Partial with empty gaps rejected; announced versus occurred reference mismatch. |
| 22 | control / v3 | vedomosti_economics_7a560da11503 — ФНС передаст маркетплейсам функцию налогового контроля за селлерами | NO | regulation / proposed | 1208/245 | Ministry appears only in lead but attached to title fact: rejected. |
| 23 | control / v3 | vedomosti_economics_9a9dfb0a96df — Таможенные сборы за покупки зарубежных товаров могут достичь 25 млрд рублей | yes | regulation / forecast | 1197/145 | Customs revenue forecast 25 billion retained with forecast modality. |
| 24 | control / v3 | vedomosti_economics_ccbae04476a4 — Минфин более чем в пять раз увеличит покупки валюты и золота | NO | currency / announced | 1210/137 | Correct raw topic/modality but partial has no gaps: rejected. |
| 25 | control / v3 | vedomosti_economics_62438ade0c84 — Продолжит ли евро слабеть | NO | currency / forecast | 1196/111 | Correct raw currency forecast but partial has no gaps: rejected. |
| 26 | control / v3 | cbr_press_f9adef694d05 — Мирожский монастырь: монета Банка России (06.10.2026) | yes | corporate / announced | 1814/170 | Coin release quote supported; corporate category wrong (reference other). |
| 27 | control / v3 | cbr_press_71cab41036e2 — Банк России утвердил перечень системно значимых кредитных организаций (07.10.2026) | NO | None / None | 1267/2000 | Malformed JSON/repeated whitespace at 2000 completion tokens; not repaired. |
| 28 | control / v3 | lenta_economics_b47190043b25 — Один из ключевых энергоносителей подорожал на 25 процентов | yes | commodity_prices / occurred | 1686/98 | Unnamed energy commodity price increase; no invented commodity identity. |
| 29 | control / v3 | lenta_economics_beb5cdc71bcf — Кризисной российской отрасли решили затруднить работу | yes | unknown / uncertain | 1647/60 | Justified refusal on unnamed industry and vague action. |
| 30 | control / v3 | lenta_economics_e7d46260399e — В Ялте ввели режим ЧС | yes | other / announced | 1662/80 | Enacted emergency mislabelled announced; quote and location supported. |

The notes above are a per-item semantic review, distinct from automatic substring checks. Rejected fields may be linguistically sensible but are never silently repaired or treated as accepted evidence. Examples: v3 correctly extracts inflation 14.2% as an observed change and OECD 0.6% as forecast; malformed quote tails and an entity copied from lead into a title fact are rejected. The taxation opinion/proposal and emergency occurred/announced mismatches are scored against unchanged labels, not relabelled to improve results. A commemorative coin release is misclassified corporate instead of other. The control CBR list response is malformed JSON with 2000 completion tokens and repeated whitespace; finish_reason was not captured, so truncation is a plausible explanation, not a verified one.

## Usage, artifacts and verification

Provider-reported tokens on 29 available responses: **35,787 prompt + 5,638 completion = 41,425**. One interrupted attempt has unknown token/billing usage: 41,425 is known reported usage, not a guaranteed complete bill. All 30 slots are consumed. No 31st network call was made. Price and remaining shared balance unknown.

Ignored artifacts: ml/.scratch/ne05/manifest.json, attempts.json, frozen-prompt.json, before/after/other-analysis.md, all phase-index.json response/event records, per-case extractor caches/ledgers and phase-metrics.json. They contain exact inputs/quotes, model, primary gateway, prompt/version/hash, attempt count, latency, errors and reported usage. The task-local summary records valid and rejected bodies; success-only production telemetry alone would undercount usage. Failure reason and raw content are preserved without authorization headers or key values. Cache starts isolated per case; paired phases cannot reuse old successful output.

Offline reproduction: run pytest for ml/news_events_v1/tests; Ruff check/format; run python -m ml.news_events_v1.eval.phase_report PHASE to rescore local saved evidence without network. Experiment command python -m ml.news_events_v1.eval.experiment PHASE PROMPT is a paid runner, not a metric command; do not rerun with new storage or delete the ledger. Current cap is exhausted. Local environment lives under ml/.scratch, test caches/temp paths explicitly there.

TDD covered limiter creation (observed red import, then green), restart/corrupt state, non-JSON quota restart, invalid JSON/category types in metrics. Existing NE-04 regressions remain. 47 tests pass; Ruff check/format pass. Independent read-only Standards/Ponytail and Spec agents reviewed runner/scorer without opening control labels/results or editing prompts; issues fixed: persistent STOP before parsing 402/429 bodies, nonobject JSON scorer crashes, invalid category types in macro-F1, quote-support versus semantic metric naming. Metric refinements do not change frozen prompt or labels. No new architectural service, classifiers, dependencies, repair LLM or schema/taxonomy expansion.

## Handoff decision

IMPLEMENTED/VERIFIED: experiment limiter, phase runner, frozen prompt candidate, offline scorer, 30-call empirical report. NOT READY for unattended production Back-2 enrichment: end-to-end accuracy/coverage and valid-output yield fail proposed gates. Existing SQL payload interface unchanged, DB integration UNVERIFIED. Production default not switched merely because raw category improved.

Next NE-06: offline investigation of gateway schema enforcement, quote transport/copy reliability, partial/gaps consistency, duplicate facts and per-fact attribution/modality. Preserve failure guards and original labels; decide between a better schema-constrained generation path and a separately justified interface change before another paid experiment. Do not use this now-exposed control set to tune a candidate and call it an unseen evaluation. Further paid requests require explicit new authorization. No push, PR or merge.
