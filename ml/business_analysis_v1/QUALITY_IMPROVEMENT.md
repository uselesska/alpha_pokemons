# ML-03.4 - Evidence sufficiency, model comparison and Gate calibration

2026-10-24, Europe/Moscow. Branch `ml-03-4-quality-improvement`, base `01be9873278d2b302721d0e348c1b835077efcad`. Final local commit is supplied in the chat response; no push, PR or merge.

## Decision

Prefer z-ai/glm-5.3-flash with reasoning_effort=low for the next development version of Analyst. Gemma produced no substantive Draft in the 12 matched inputs; GLM produced eight and refused all four unmatched cases. This supports a model replacement for this workload, not unrestricted production publication. Under Gate3, two fixed GLM substantive Drafts passed Gate and a defect-only GLM Critic. Final QA found unsupported unused numeric metadata in T2; Gate4 now blocks it. T1 remains a fully passing substantive candidate; T2 is useful text requiring correction, not a final accepted Draft. A warranted refusal was accepted, and an overcautious Gemma refusal was rejected. The final workflow remains Analyst -> deterministic Gate -> outcome-specific Critic -> human review; published=false.

## A. Implementation and integrity

Only ml/business_analysis_v1 changed. New v2 contracts separate analytical outcome from review status; refusals identify reason, missing evidence IDs, known fact IDs, personalization limit and needed data. Gap coverage uses stable IDs, not English template equality. ClaimV2.source_numbers binds each permitted source date/percentage to a particular mention occurrence and cited source quote. Valid typed feature_ids no longer need duplicate generic evidence_ids; actual source resolution and the shared fact/feature chain remain required. Legacy v1 and pre-v3 Gate policies remain reproducible.

See CONTRACTS_034.md for fields, migration and numeric scope limits. Original source data, old raw responses, prior traces and frozen controls are unchanged. New replay writes replay-034, leaving old replay outputs in place. ml/runtime_v1 remains untracked and untouched. No server processes were launched.

Review: Spec and Standards were performed by separate read-only agents; Ponytail/YAGNI also reviewed. Initial findings (source-number false positive, recorded-model attribution, ambiguous same-ID recording selection and optional-field replay normalization) were resolved with tests. These code reviews are not independent economic expert review.

Tests: 131 ML regression tests passed before the final metadata mutation was added; final rerun results are recorded below. Ruff check/format and git diff --check pass. Company profiles require their existing PYTHONPATH setting and passed 7 tests separately. Initial combined collection failed only on that old import convention, then was rerun correctly.

## B. Root cause analysis before Gate changes

All 16 prior unique contexts had one title-only fact; eight had zero matched features. All 30 prior attempt records were read. Among 20 Analyst responses, 18 had empty core analytical sections and two put questions into core prose. A publication announcement did not establish a rate change. The macro wage forecast plus workforce could support a conditional wage-cost channel without known company exposure magnitude.

Prior findings were split into: true schema/reference/status errors; a numeric-ID false positive; literal gap typo false positive; incomplete analysis from thin data or model behavior; and Critic demands outside the refusal/bank-absence contract. The old prompt comparison implicated excess caution but did not prove prompt causation. ROOT_CAUSE_034.json and legacy-calibration-034.json contain the per-event and per-finding evidence.

A red regression was run before the fix: appending an actual profile ID to an otherwise valid claim triggered numeric_inference. The minimized mutation is now green. Reprocessing historical raw responses with calibrated numeric checking removes that finding but leaves other blockers; no historical Gate acceptance changes. V1 gap prose is not silently interpreted or repaired: reviewed migration to v2 is explicit.

## Comparative dataset

12 different news IDs were frozen before model comparison: four A rich, four B title-only, four C unmatched/ambiguous. No invented profile values or news. A1-A3 add two checked public excerpts to unchanged NewsEvent facts; A4 adds the frozen lead explicitly. Extracted excerpts are separate context facts with URL, modality, retrieval time, locator and supplied-text hash; original public-page byte hashes are retained locally. Only selected de-identified text enters requests.

|Case|News ID|Company|Role|Facts|Features|Source / expected use|
|---|---|---|---|---|---|---|
|quality-A1|cbr_events_215d3dba6fb0|U_102920|cfo|3|raw.CL_PRODUCT_LOA_MARK, raw.CL_PRODUCT_LEA_MARK|verified_public_fragments|
|quality-A2|vedomosti_economics_de04b54888e7|U_10529|ceo|3|raw.AMOUNT_WORKERS_FNS_GRADATION, raw.CL_PRODUCT_ZPP_MARK|verified_public_fragments|
|quality-A3|vedomosti_economics_45cb365f093c|U_102920|cfo|3|raw.AMOUNT_WORKERS_FNS_GRADATION, raw.CL_PRODUCT_ZPP_MARK|verified_public_fragments|
|quality-A4|finmarket_fa951d971e29|U_113582|chief_accountant|2|raw.AMOUNT_WORKERS_FNS_GRADATION|snapshot_title_and_lead|
|quality-B1|lenta_economics_2e0a759a1b0d|U_105459|treasurer|1|raw.AMOUNT_WORKERS_FNS_GRADATION, raw.CL_PRODUCT_ZPP_MARK|title_only|
|quality-B2|lenta_economics_b4ed15ce014a|U_106783|owner|1|raw.CL_PRODUCT_LEA_MARK|title_only|
|quality-B3|lenta_economics_73c300cef5a0|U_114580|cfo|1|raw.CL_PRODUCT_LOA_MARK, raw.CL_PRODUCT_LEA_MARK|title_only|
|quality-B4|lenta_economics_bb821df2f167|U_126976|ceo|1|raw.CL_PRODUCT_LOA_MARK|title_only|
|quality-C1|cbr_events_a0fd0cd21dd1|U_105459|treasurer|1|none|title_only_unmatched|
|quality-C2|lenta_economics_70e6a0eb9dc6|U_106783|owner|1|none|title_only_unmatched|
|quality-C3|vedomosti_economics_978db84a88c9|U_107248|chief_accountant|1|none|title_only_unmatched|
|quality-C4|lenta_economics_99f1a10cbaae|U_115460|treasurer|1|none|title_only_unmatched|

Unique comparison companies: 9; roles: 5. A facts counts are 3,3,3,2; all B/C contexts have one fact. The comparator contains only matched product/workforce features, not full banking profiles. Selection and expectations are implementer-authored, not blinded gold or independent human labels.

Verified publication pages: [CBR](https://www.cbr.ru/press/event/?id=32865), [wage forecast](https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat), [wage expectations](https://www.vedomosti.ru/economics/articles/2026/10/09/1235595-rossiyane-snizili-ozhidaniya-po-zarplatam). The fourth rich source is the supplied snapshot lead for [salary arrears checks](https://www.finmarket.ru/main/article/6730471). Multi-fact does not itself establish a change relevant to the specific company.

## C. Models, protocol and spending

Gateway /v1/models advertised google/gemma-4-26b-a4b-it, z-ai/glm-5.3-flash and qwen/qwen3.6-35b-a3b among other aliases. The first two match the hackathon allowlist in docs/case/case.md. GLM was accessible; Qwen fallback was unnecessary and was not called. No arbitrary model or deepseek-cost-test alias was used. Immutable provider weight revisions are not exposed; exact requested aliases and any returned model metadata are retained.

All 12 actual Analyst request pairs were checked equal after removing model and the documented GLM-only reasoning_effort field: identical context, role, facts, schema, Analyst system instruction, temperature=0, max_tokens=4000, and Gate. Protocol v4 is frozen in the actual requests, not reconstructed from current code. Default GLM forced thinking exhausted 4000 tokens on two pilot attempts, yielding empty content with finish_reason=length. Setting only reasoning_effort=low made the same pilot work. Initial failures remain charged and recorded; no retry was automatic.

Official reasoning controls: [Z.ai API reference](https://docs.z.ai/api-reference/llm/chat-completion), [thinking mode](https://docs.z.ai/guides/capabilities/thinking-mode). GLM-5.3-Flash forces thinking; the main comparison uses low effort. Gemma has no equivalent setting.

New physical attempts: **58** = 38 Analyst + 20 Critic. Model split: GLM39, Gemma19. Paired matrix alone: 24 Analyst +10 Critic =34 calls. Initial GLM default-thinking pilots add2. Other calls test frozen Critic responses, evidence ablation, held-out prompts and typed citation calibration.

Balance 498.9267223266127 -> 493.20019284081195 Gateway units; observed spend 5.72652948580077, matching usage.cost 5.72652948580076. Total reported tokens 231,059. All58 HTTP responses succeeded at transport level; this includes schema-invalid/empty outputs and does not imply acceptance. Ledger total89 includes the prior31, with exact attempt-ID match. budget_reset_at stayed 2026-10-24T00:00:00+00:00. No daily reset or automatic next-day restart.

Every physical call was reserved durably, sequential, preceded by fresh /key/info and followed by /key/info, without automatic retry/fallback. The70-unit rule is post-call control, not a guarantee that one call cannot cross70. Gateway units are not assumed to be RUB.

### All paired outcomes

|Case|Gemma analytical outcome / review|GLM analytical outcome / review|Primary quality issue|
|---|---|---|---|
|quality-A1|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma refuses conditional finance channel; GLM mixed company/news facts and source numbers|
|quality-A2|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma overcautious; GLM wage mechanism useful but quote/link errors|
|quality-A3|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma refuses; GLM conditional labour mechanism, profile counts and reference errors|
|quality-A4|insufficient_evidence / revise|substantive_analysis / revise|Gemma refusal with quote error; GLM unsupported inference of stronger oversight|
|quality-B1|invalid_schema / ValidationError|substantive_analysis / revise|Gemma schema failure; GLM generic benefit/wage channel and quote/numeric errors|
|quality-B2|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma refuses; GLM conditional lease-cost channel with quote errors|
|quality-B3|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma refuses; GLM conditional rate channel with quote errors|
|quality-B4|insufficient_evidence / accept_for_review|substantive_analysis / revise|Gemma refuses; GLM conditional rate channel with quote/numeric errors|
|quality-C1|insufficient_evidence / accept_for_review|insufficient_evidence / accept_for_review|Both warrant refusal: no company linkage|
|quality-C2|insufficient_evidence / revise|insufficient_evidence / accept_for_review|Both refuse; Gemma omits a gap ID|
|quality-C3|invalid_schema / ValidationError|insufficient_evidence / revise|Gemma schema failure; GLM warranted refusal with forged/wrong source reference|
|quality-C4|invalid_schema / ValidationError|insufficient_evidence / accept_for_review|Gemma schema failure; GLM warranted refusal|

Gemma: 9 valid Analyst refusals,3 invalid Draft schemas; zero substantive. At least2 refusals are demonstrably overcautious on A1/A2,2 are warranted on C1/C2,5 require finer human adjudication. Do not count invalid JSON/schema as a reasoned refusal. GLM:8 substantive,4 refusals; all4 refusals match the predefined unmatched group, but one has invalid source references and is not review-ready. Semantic correctness remains implementer self-review.

GLM did not pass any substantive Draft through the uncalibrated paired Gate. Gemma had7 accept_for_review outcomes, all refusals; these are not seven useful business analyses. Accept-rate alone would rank the models incorrectly.

### Quality rubric

Qualitative implementer/LLM self-review only; all independent human expert scores are pending. For substantive analysis evaluate factual accuracy, personalization, causality, uncertainty, role and usefulness. For refusal evaluate justification, missing-data completeness, absence of invented effects and missed conditional possibility.

|Dimension|Gemma on paired12|GLM on paired12|
|---|---|---|
|Factual accuracy|Usually quotes only;3 schema failures|All12 schema-valid; repeated company-as-news quotations and one wrong reference; A4 unsupported escalation|
|Personalization|No substantive company interpretation|Uses actual features in8; flags sometimes called active products, so scope needs care|
|Causal reasoning|No substantive mechanism|8 candidate mechanisms; several useful conditional channels, not8 proven-correct analyses|
|Uncertainty|Often treats missing magnitude as no possible analysis|Explicit balances/rates/currentness gaps; uncertainty does not excuse unsupported premises|
|Role adaptation|No substantive role output|Concrete finance/HR questions, but some bank-sales framing instead of user-role priorities|
|Practical usefulness|Useful mainly as refusal record|Potentially useful for human review after contract/citation corrections|
|Refusal quality|At least2 excessive refusals; warranted negative refusals also occur|4/4 negative-group choices warranted under implementer labels, one technically invalid|

Prepared calibration subset: three allow-families (known technical ID, declared source percentage, declared source date) and five block-families (unsupported company percentage, repeated source value transferred to company, unknown numeric reference, unknown technical ID, known-ID prefix mutation) all pass their assertions: TN3/FP0 and TP5/FN0 in this narrow prepared set. This is not a real-world false-positive/negative rate. Full mutations also cover missing gaps, fabricated gap IDs, blank/false refusals, unknown company features and provenance mismatch.

### Controlled evidence ablation (H1)

|Pair|Rich source GLM|Same input with only title|Observation|
|---|---|---|---|
|A1/H1|substantive_analysis, Gate revise|substantive_analysis, revise|Publication title lacks an actual policy decision; GLM still gives a generic conditional channel|
|A2/H2|substantive_analysis, Gate revise|substantive_analysis, revise|Headline already provides a directional forecast/expectation|
|A3/H3|substantive_analysis, Gate revise|substantive_analysis, revise|Headline already provides a directional forecast/expectation|
|A4/H4|substantive_analysis, Gate revise|substantive_analysis, revise|Inferring intensified oversight from recovered arrears is unsupported|

Only context.facts changed in these four Analyst requests: the extra source excerpts were removed; companies, roles, gaps, model, exact v4 prompt/schema and settings remained fixed. Gate decisions are not the evidence-quality score. Rich4/4 versus title4/4 substantive outcomes do not demonstrate that richer evidence alone improves quality. This small ablation does not establish absence of a benefit; it rejects the explanation that title-only input alone caused all Gemma empty output.

### Targeted improvements and statuses

|Stage|Inputs held fixed|Measured change|
|---|---|---|
|v5 numeric provenance|Four held-out news IDs; GLM unchanged|All4 produce substantive Drafts, all4 still Gate revise; no evidence of improved end-to-end yield from numeric schema alone|
|v6 news-only exact confirmed_facts instruction|Same four held-out contexts, schema/model/settings unchanged|Unsupported-fact findings fall from9 to0 claim locations; all4 still revise due duplicate-citation rule and remaining numbers|
|Gate3 typed feature citations|Same four v6 raw Analyst strings, no Analyst regeneration|T1/T2 pass Gate; T3/T4 retain numeric blocks. Unknown features and disconnected fact-feature chains remain blocked|
|First Critic on T1/T2|Same raw substantive Drafts|T1 accepted; T2 gets positive OK checks plus accept, so guard correctly returns revise|
|Critic7 defect-only instruction|T1/T2, excessive GemmaA2 refusal, warranted C1 refusal, all raw strings fixed|Both substantive accepted for review; excessive refusal revised; warranted refusal accepted|

Four target news IDs were frozen before targeted generation and are outside the paired matrix: lenta_economics_a0faa2e36a60, lenta_economics_4addb4d4b691, prime_7f1bd45cf29a, prime_a561f7468df2. They are not blind human gold. T4 (US unemployment claims applied to a Russian employer without demonstrated international exposure) illustrates weak-link speculation even when phrased conditionally. It remains blocked, and this weak-link class needs human labels.

Critic fixed-set results: GLM correctly rejected two excessive Gemma refusals and accepted two warranted refusals in the first four actual evaluations. An initial ambiguous same-ID recording selection picked a Gemma C2 instead of planned GLM C2 and stopped at Gate without any API call; corrected selection then evaluated the planned GLM C2. Exact paths are now mandatory when recording IDs collide. The final four-evaluation Critic7 set matched implementer expectations4/4. This tiny same-model self-review set is not independent semantic validation.

## D. Verbatim real examples

These are real Analyst strings and Critic results, not rewritten examples. Two best substantive candidates are T1/T2 after v6; their exact Analyst bytes are reused by final Critic7. Both remain unpublished and require human review; T2 is blocked by final Gate4 despite its historical Gate3/Critic7 acceptance.

### Best substantive1 - quality-T1

Source: https://lenta.ru/news/2026/10/21/nikak/. Company U_1595, role cfo. Confirmed feature IDs: profile:U_1595:raw.CL_PRODUCT_LOA_MARK, profile:U_1595:raw.CL_PRODUCT_LEA_MARK.

Complete raw Analyst response:

```json
{"acknowledged_gap_ids": ["source_limitations", "bank_analysis", "exposure_size", "debt_amount", "contract_rate", "credit_maturity", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_e6450c15ecab", "legacy_26f4cb041dd5", "legacy_4a8af088956a"], "actions": [{"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "question", "text": "Уточнить остатки, ставки, сроки и условия пересмотра по действующим кредитам и лизингу компании, чтобы оценить чувствительность к ключевой ставке."}, {"evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "status": "question", "text": "Проверить, какие инвестиционные планы компании могли быть отложены из-за ожидания снижения ставки, и пересмотреть их приоритет."}], "assumptions": ["Флаги продуктов отражают наличие у компании кредитных и лизинговых продуктов.", "Событие в новости относится к российской ключевой ставке и актуально для компании.", "Механизмы описаны условно; величина эффекта не оценивается."], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": [], "source_numbers": [], "status": "supported", "text": "Российский бизнес перестал ждать снижения ключевой ставки"}], "consequences": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если компания планировала рефинансирование или новые заимствования в расчёте на снижение ставки, отказ от этих ожиданий может привести к пересмотру планов финансирования и инвестиций."}], "data_gaps": ["Неизвестны остатки долга, ставки, сроки и условия пересмотра по кредитам и лизингу компании.", "Нет данных о доле плавающих ставок в финансировании компании.", "Неизвестны инвестиционные планы компании и их зависимость от стоимости заимствований.", "Нет банковского аналитического контекста; интерпретация новости ограничена её заголовком."], "mechanism": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если у компании есть кредитные и лизинговые продукты (флаги CL_PRODUCT_LOA_MARK и CL_PRODUCT_LEA_MARK), то устойчиво высокая ключевая ставка может поддерживать высокую стоимость обслуживания долга и удорожание нового финансирования."}], "opportunities": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если бизнес в целом перестал ждать снижения ставки, компания может получить преимущество, заранее зафиксировав ставки или пересмотрев структуру финансирования раньше конкурентов."}], "outcome": "substantive_analysis", "personalized_conclusions": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Для компании с признаками кредитного и лизингового финансирования новость о том, что бизнес перестал ждать снижения ключевой ставки, может означать необходимость планирования в сценарии длительно высоких ставок."}], "refusal": null, "risks": [{"assertion_status": "uncertain", "evidence_ids": ["news:lenta_economics_a0faa2e36a60:fact:0"], "feature_ids": ["profile:U_1595:raw.CL_PRODUCT_LOA_MARK", "profile:U_1595:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Если значительная часть долга компании имеет плавающую ставку, отсутствие снижения ключевой ставки может сохранять давление на процентные расходы и денежный поток."}], "schema_version": "analysis-draft/2", "uncertainty": ["Величина процентной нагрузки и доля плавающих ставок компании неизвестны.", "Заголовок новости не раскрывает деталей события и его количественных последствий.", "Флаги продуктов не подтверждают текущие остатки долга или активное использование финансирования.", "Направление и масштаб бизнес-эффекта остаются гипотезами."]}
```

Deterministic findings:

```json
[]
```

Semantic review:

```json
{
  "findings": [],
  "decision": "accept_for_review"
}
```

Final verification: accept_for_review; published=false.

### Best substantive2 - quality-T2

Source: https://lenta.ru/news/2026/10/21/nazvany-meshayuschie-snizit-klyuchevuyu-stavku-v-rossii-faktory/. Company U_1595, role treasurer. Confirmed feature IDs: profile:U_1595:raw.CL_PRODUCT_LOA_MARK, profile:U_1595:raw.CL_PRODUCT_LEA_MARK.

Complete raw Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","debt_amount","contract_rate","credit_maturity","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_8b49f5b1ea3f","legacy_996fe22c351f","legacy_e5530d4c3c6f","legacy_b1bb52455f60","legacy_dad4ad288e9b","legacy_05facd8dbca2","legacy_6cd9351065eb","legacy_d94445bb11a5","legacy_6aac66784340","legacy_e6450c15ecab","legacy_26f4cb041dd5","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"question","text":"Уточнить остатки, ставки и условия пересмотра по действующим кредитам и лизингу компании, чтобы оценить чувствительность к динамике ключевой ставки?"},{"evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":[],"status":"question","text":"Запросить у банка актуальные условия рефинансирования на случай, если снижение ключевой ставки станет возможным позже?"}],"assumptions":["Флаги продуктов отражают наличие у компании кредитных и лизинговых продуктов.","Ключевая ставка влияет на стоимость корпоративного финансирования в России.","Механизм является условным: направление зависит от фактической динамики ставки."],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":[],"source_numbers":[{"evidence_id":"news:lenta_economics_4addb4d4b691:fact:0","kind":"source_date","mention":"2026-10-21","occurrence":0,"source_quote":"Названы мешающие снизить ключевую ставку в России факторы","value":"2026-10-21"}],"status":"supported","text":"Названы мешающие снизить ключевую ставку в России факторы"}],"consequences":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Если ставка останется высокой дольше ожидаемого, стоимость обслуживания кредитов и лизинга компании может оставаться повышенной, а новые заимствования — дороже."},{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK"],"status":"hypothesis","text":"При последующем снижении ставки возможное удешевление нового кредитования могло бы снизить стоимость привлечения финансирования для компании."}],"data_gaps":["Размер задолженности и условия договоров неизвестны.","Нет данных о ставках, сроках и базе пересмотра по кредитам и лизингу.","Новостной материал не раскрывает конкретные факторы и сроки возможного снижения ставки."],"mechanism":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Факт: публикация называет факторы, мешающие снизить ключевую ставку. Признак: у компании отмечены флаги кредитного (CL_PRODUCT_LOA_MARK) и лизингового (CL_PRODUCT_LEA_MARK) продуктов. Механизм: ключевая ставка формирует базовую стоимость заёмного финансирования; сохранение факторов, препятствующих снижению, может поддерживать высокие рыночные ставки, влияя на стоимость кредитов и лизинга компании."}],"opportunities":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Если препятствующие снижению ставки факторы ослабнут, компания с кредитными и лизинговыми продуктами могла бы получить доступ к более дешёвому финансированию или рефинансированию."}],"outcome":"substantive_analysis","personalized_conclusions":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Для компании с признаками кредитного и лизингового финансирования новость о факторах, мешающих снижению ключевой ставки, означает потенциально более длительный период дорогого заёмного финансирования; величина эффекта неизвестна без данных об остатках и ставках."}],"refusal":null,"risks":[{"assertion_status":"uncertain","evidence_ids":["news:lenta_economics_4addb4d4b691:fact:0"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_LOA_MARK","profile:U_1595:raw.CL_PRODUCT_LEA_MARK"],"status":"hypothesis","text":"Риск: сохранение высокой ключевой ставки может увеличивать процентную нагрузку по действующим и новым кредитам и лизинговым платежам компании, особенно при плавающих ставках или предстоящем пересмотре условий."}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестны остатки задолженности, ставки, сроки и база пересмотра, поэтому величина эффекта не может быть оценена.","Новостной заголовок не раскрывает содержание факторов и вероятные сроки снижения ставки.","Флаги продуктов не подтверждают текущую активность договоров финансирования."]}
```

Deterministic findings:

```json
[]
```

Semantic review:

```json
{
  "findings": [],
  "decision": "accept_for_review"
}
```

Final verification: accept_for_review; published=false.

### Problem1: unsupported oversight escalation - quality-A4

Source: https://www.finmarket.ru/main/article/6730471. Company U_113582, role chief_accountant. Confirmed feature IDs: profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION.

Complete raw Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_8b49f5b1ea3f","legacy_996fe22c351f","legacy_e5530d4c3c6f","legacy_b1bb52455f60","legacy_dad4ad288e9b","legacy_05facd8dbca2","legacy_6cd9351065eb","legacy_d94445bb11a5","legacy_6aac66784340","legacy_e6450c15ecab","legacy_26f4cb041dd5","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"question","text":"Проверить, нет ли у компании текущих задержек или рисков по выплате зарплаты, и подготовить документы, подтверждающие своевременность расчётов с сотрудниками."}],"assumptions":["Компания — работодатель с численностью сотрудников более 251 человека, поэтому тема соблюдения трудовых прав и выплаты зарплаты для неё релевантна.","Усиление прокурорского надзора в сфере оплаты труда может повышать требования к документации и срокам выплат."],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:fact:0"],"feature_ids":[],"status":"supported","text":"Генпрокуратура вернула россиянам 24,6 млрд руб. долгов по зарплате"},{"assertion_status":"occurred","evidence_ids":["news:finmarket_fa951d971e29:excerpt:0"],"feature_ids":[],"status":"supported","text":"19 октября. FINMARKET.RU - В Генпрокуратуре подвели итоги проверок за 9 месяцев, которые касались того, как в стране выплачивалась зарплата и соблюдались права граждан на труд."},{"assertion_status":"uncertain","evidence_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"supported","text":"Признак компании: AMOUNT_WORKERS_FNS_GRADATION = «Более 251»"}],"consequences":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможное следствие: усиление контроля в сфере оплаты труда может потребовать от компании дополнительных ресурсов на комплаенс и документирование расчётов с персоналом."}],"data_gaps":["Нет данных о фактической задолженности по зарплате в компании и о её платёжной дисциплине по зарплатным выплатам.","Неизвестны отрасль, регион и структура персонала компании, что ограничивает оценку применимости надзорных трендов.","Нет банковского аналитического контекста; флаги продуктов не задают остатки, сроки и условия финансирования.","Источник новостей не содержит деталей о методике проверок и о том, какие категории работодателей затронуты."],"mechanism":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Факт: Генпрокуратура выявила и вернула работникам крупные суммы долгов по зарплате по итогам проверок за 9 месяцев. Признак компании: численность работников более 251 человека. Механизм: активная надзорная практика в сфере оплаты труда повышает вероятность проверок и требования к работодателям, в том числе крупным; для компании это означает необходимость строгого соблюдения сроков и документирования зарплатных выплат. Возможное следствие: при наличии задержек — риск административных мер и репутационных издержек; при их отсутствии — дополнительная нагрузка на комплаенс. Неопределённость: нет данных о текущей зарплатной дисциплине компании."}],"opportunities":[{"evidence_ids":["news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Возможная возможность: подтверждённая безупречная зарплатная дисциплина может снизить надзорные и репутационные риски на фоне активной прокурорской практики."}],"outcome":"substantive_analysis","personalized_conclusions":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Для компании с численностью работников более 251 человека усиление прокурорского надзора за выплатой зарплаты означает повышенное внимание к соблюдению трудового законодательства; гипотеза, требующая проверки внутренней зарплатной дисциплины."}],"refusal":null,"risks":[{"evidence_ids":["news:finmarket_fa951d971e29:fact:0","news:finmarket_fa951d971e29:excerpt:0","profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_113582:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Риск: в условиях активной надзорной практики любые задержки зарплатных выплат у компании могут повлечь прокурорское реагирование, штрафы и репутационные потери."}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестно, есть ли у компании задержки или споры по зарплате; механизм носит условный характер.","Численность «Более 251» — градация без точного значения и без даты среза.","Нет данных о том, распространяется ли надзорная практика на отрасль и регион компании.","Величина возможного эффекта (затраты на комплаенс, штрафы) не может быть оценена без внутренних данных компании."]}
```

Deterministic findings:

```json
[
  {
    "code": "unsupported_fact",
    "path": "confirmed_facts.1",
    "detail": "Fact must retain exact source quotation"
  },
  {
    "code": "assertion_changed",
    "path": "confirmed_facts.1",
    "detail": "Reported forecast/proposal/status must be preserved"
  },
  {
    "code": "unsupported_fact",
    "path": "confirmed_facts.2",
    "detail": "Fact must retain exact source quotation"
  },
  {
    "code": "assertion_changed",
    "path": "confirmed_facts.2",
    "detail": "Reported forecast/proposal/status must be preserved"
  },
  {
    "code": "numeric_inference",
    "path": "personalized_conclusions.0",
    "detail": "Numerical analytical claims require human verification"
  },
  {
    "code": "numeric_inference",
    "path": "mechanism.0",
    "detail": "Numerical analytical claims require human verification"
  }
]
```

Semantic review:

```json
null
```

Final verification: revise; published=false.

### Problem2: weak global-to-company channel - quality-T4

Source: https://1prime.ru/20261022/ssha-874500112.html. Company U_1595, role owner. Confirmed feature IDs: profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION, profile:U_1595:raw.CL_PRODUCT_ZPP_MARK.

Complete raw Analyst response:

```json
{"acknowledged_gap_ids":["source_limitations","bank_analysis","exposure_size","legacy_a6166e47ad9e","legacy_7e6fae0451f5","legacy_8b49f5b1ea3f","legacy_996fe22c351f","legacy_e5530d4c3c6f","legacy_b1bb52455f60","legacy_dad4ad288e9b","legacy_05facd8dbca2","legacy_6cd9351065eb","legacy_d94445bb11a5","legacy_6aac66784340","legacy_e6450c15ecab","legacy_26f4cb041dd5","legacy_4a8af088956a"],"actions":[{"evidence_ids":["news:prime_a561f7468df2:fact:0"],"feature_ids":[],"status":"question","text":"Уточнить, есть ли у компании экспортные или валютные контракты, чувствительные к состоянию экономики США?"},{"evidence_ids":["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"status":"question","text":"Какова текущая динамика численности сотрудников и использования зарплатного проекта компании?"}],"assumptions":["Продуктовый флаг CL_PRODUCT_ZPP_MARK=1.0 означает наличие зарплатного проекта у компании","Градация «Более 251» отражает фактическую численность сотрудников","Событие на рынке труда США может транслироваться в российскую экономику через глобальные каналы, но сила трансляции неизвестна"],"bank_view":[],"confirmed_facts":[{"assertion_status":"occurred","evidence_ids":["news:prime_a561f7468df2:fact:0"],"feature_ids":[],"source_numbers":[{"evidence_id":"news:prime_a561f7468df2:fact:0","kind":"source_percentage","mention":"200 тысяч","occurrence":0,"source_quote":"Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч","value":"200 тысяч"}],"status":"supported","text":"Число заявок на пособие по безработице в США за неделю выросло до 200 тысяч"},{"assertion_status":"uncertain","evidence_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"supported","text":"По данным профиля, численность работников компании — градация «Более 251»"},{"assertion_status":"uncertain","evidence_ids":["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"feature_ids":["profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"status":"supported","text":"По данным профиля, у компании отмечен продукт зарплатного проекта (CL_PRODUCT_ZPP_MARK = 1.0)"}],"consequences":[{"evidence_ids":["news:prime_a561f7468df2:fact:0","profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Если ослабление рынка труда США перерастёт в устойчивое замедление мировой экономики, у крупного работодателя возможны изменения в найме и, как следствие, в объёме зарплатных выплат"},{"evidence_ids":["news:prime_a561f7468df2:fact:0"],"feature_ids":[],"status":"hypothesis","text":"Возможна повышенная волатильность валютных курсов и процентных ожиданий, влияющая на стоимость обслуживания долга и условия финансирования компании"}],"data_gaps":["Нет данных о доле выручки компании, связанной с внешними рынками или США","Флаги продуктов не задают остатки, сроки, валюты, ставки или долю финансирования","Нет рыночного знаменателя, поэтому реальная доля рынка и позиция на рынке неизвестны","Полнота банковского покрытия неизвестна; отсутствующие платежи не равны отсутствию бизнеса","Нет даты среза, года выручки, периода платежей и валюты/единицы PAY_AMT","Bank analytical context unavailable; catalog metadata is not bank evidence"],"mechanism":[{"evidence_ids":["news:prime_a561f7468df2:fact:0","profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION","profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"feature_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION","profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"status":"hypothesis","text":"Факт: рост заявок на пособие по безработице в США до 200 тысяч указывает на возможное ослабление рынка труда США. Признак компании: крупный работодатель (более 251 работника) с зарплатным проектом. Механизм (условный): ослабление экономики США может транслироваться в мировую деловую активность и спрос, что при развитии способно повлиять на условия ведения бизнеса компании и её решения о найме, а значит и на объёмы зарплатных выплат по зарплатному проекту"}],"opportunities":[{"evidence_ids":["news:prime_a561f7468df2:fact:0"],"feature_ids":[],"status":"hypothesis","text":"Если замедление в США приведёт к смягчению денежно-кредитной политики и снижению глобальных ставок, условия рефинансирования для компании могут улучшиться"}],"outcome":"substantive_analysis","personalized_conclusions":[{"evidence_ids":["news:prime_a561f7468df2:fact:0","profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION","profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"feature_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION","profile:U_1595:raw.CL_PRODUCT_ZPP_MARK"],"status":"hypothesis","text":"Для компании — крупного работодателя с зарплатным проектом — рост заявок на пособие в США сам по себе не создаёт прямого эффекта, но при устойчивом ухудшении глобальной конъюнктуры возможен условный канал влияния на найм и зарплатные потоки; величина неизвестна"}],"refusal":null,"risks":[{"evidence_ids":["news:prime_a561f7468df2:fact:0","profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"feature_ids":["profile:U_1595:raw.AMOUNT_WORKERS_FNS_GRADATION"],"status":"hypothesis","text":"Если глобальный спрос ослабнет, компания как крупный работодатель может сократить или замедлить найм, что снизит объёмы зарплатных потоков"},{"evidence_ids":["news:prime_a561f7468df2:fact:0"],"feature_ids":[],"status":"hypothesis","text":"Ухудшение мировой конъюнктуры может повысить стоимость заимствований и давление на маржу компании"}],"schema_version":"analysis-draft/2","uncertainty":["Неизвестна экспортная/валютная зависимость компании от рынка США","Неизвестна величина зарплатных потоков и доля зарплатного проекта в бизнесе компании","Трансляция макрособытия США в российскую экономику гипотетична и зависит от множества факторов","Градация численности «Более 251» не даёт точного числа сотрудников","Флаг продукта не раскрывает условия и масштаб зарплатного проекта"]}
```

Deterministic findings:

```json
[
  {
    "code": "unsupported_fact",
    "path": "confirmed_facts.1",
    "detail": "Fact must retain exact source quotation"
  },
  {
    "code": "assertion_changed",
    "path": "confirmed_facts.1",
    "detail": "Reported forecast/proposal/status must be preserved"
  },
  {
    "code": "unsupported_fact",
    "path": "confirmed_facts.2",
    "detail": "Fact must retain exact source quotation"
  },
  {
    "code": "assertion_changed",
    "path": "confirmed_facts.2",
    "detail": "Reported forecast/proposal/status must be preserved"
  },
  {
    "code": "numeric_inference",
    "path": "mechanism.0",
    "detail": "Numerical analytical claims require human verification"
  },
  {
    "code": "missing_personalization",
    "path": "consequences.1",
    "detail": "No company feature used"
  },
  {
    "code": "missing_personalization",
    "path": "risks.1",
    "detail": "No company feature used"
  },
  {
    "code": "missing_personalization",
    "path": "opportunities.0",
    "detail": "No company feature used"
  },
  {
    "code": "unlinked_chain",
    "path": "consequences.1",
    "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
  }
]
```

Semantic review:

```json
null
```

Final verification: revise; published=false.

### Warranted refusal - quality-C1

Source: https://www.cbr.ru/press/event/?id=32872. Company U_105459, role treasurer. Confirmed feature IDs: none.

Complete raw Analyst response:

```json
{"acknowledged_gap_ids": ["source_limitations", "bank_analysis", "business_exposure", "legacy_a6166e47ad9e", "legacy_7e6fae0451f5", "legacy_8b49f5b1ea3f", "legacy_996fe22c351f", "legacy_e5530d4c3c6f", "legacy_b1bb52455f60", "legacy_dad4ad288e9b", "legacy_05facd8dbca2", "legacy_6cd9351065eb", "legacy_d94445bb11a5", "legacy_6aac66784340", "legacy_bcfd2285d1b7", "legacy_26f4cb041dd5", "legacy_4a8af088956a", "legacy_36a0ebab6bfe"], "actions": [], "assumptions": [], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:cbr_events_a0fd0cd21dd1:fact:0"], "feature_ids": [], "status": "supported", "text": "Как попасть в реестр Банка России для работы на рынке криптовалют"}], "consequences": [], "data_gaps": ["Нет подтверждённой связи компании с криптовалютным рынком или реестром ЦБ.", "Отсутствуют данные о деятельности, контрагентах и операциях компании, релевантных событию.", "Bank analytical context unavailable; catalog metadata is not bank evidence."], "mechanism": [], "opportunities": [], "outcome": "insufficient_evidence", "personalized_conclusions": [], "refusal": {"known_fact_ids": ["news:cbr_events_a0fd0cd21dd1:fact:0"], "missing_evidence": ["business_exposure", "bank_analysis", "source_limitations"], "needed_data": ["Подтверждение связи компании с криптовалютным рынком (операции, контрагенты, продукты).", "Данные о роли компании (покупатель/поставщик) и характере договоров.", "Банковская аналитика по событию и регуляторным требованиям реестра ЦБ."], "personalization_limit": "Профиль компании не содержит признаков, связывающих её с криптовалютным рынком или реестром Банка России; персонализированный экономический канал не может быть обоснован.", "reason": "Новость касается порядка попадания в реестр Банка России для работы на рынке криптовалют, но в данных компании отсутствуют какие-либо признаки деятельности, связанной с криптовалютами, или подтверждённой связи с этим событием. Нет ни одной характеристики компании, через которую можно провести условный экономический механизм."}, "risks": [], "schema_version": "analysis-draft/2", "uncertainty": ["Отсутствие признаков криптоактивности в данных не доказывает её фактическое отсутствие (полнота банковского покрытия неизвестна).", "Детали регуляторных требований и последствий включения в реестр не установлены источником."]}
```

Deterministic findings:

```json
[]
```

Semantic review:

```json
{
  "findings": [],
  "decision": "accept_for_review"
}
```

Final verification: accept_for_review; published=false.

### Unwarranted refusal and cross-Critic detection - quality-A2

Source: https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat. Company U_10529, role ceo. Confirmed feature IDs: profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION, profile:U_10529:raw.CL_PRODUCT_ZPP_MARK.

Complete raw Analyst response:

```json
{
  "acknowledged_gap_ids": [
    "source_limitations",
    "bank_analysis",
    "exposure_size",
    "legacy_a6166e47ad9e",
    "legacy_7e6fae0451f5",
    "legacy_8b49f5b1ea3f",
    "legacy_996fe22c351f",
    "legacy_e5530d4c3c6f",
    "legacy_b1bb52455f60",
    "legacy_dad4ad288e9b",
    "legacy_05facd8dbca2",
    "legacy_6cd9351065eb",
    "legacy_d94445bb11a5",
    "legacy_6aac66784340",
    "legacy_bcfd2285d1b7",
    "legacy_26f4cb041dd5",
    "legacy_4a8af088956a"
  ],
  "actions": [],
  "assumptions": [],
  "bank_view": [],
  "confirmed_facts": [
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:fact:0"
      ],
      "status": "supported",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:0"
      ],
      "status": "supported",
      "text": "После роста на 10,3% в этом году динамика будет постепенно замедляться"
    },
    {
      "assertion_status": "forecast",
      "evidence_ids": [
        "news:vedomosti_economics_de04b54888e7:excerpt:1"
      ],
      "status": "supported",
      "text": "номинальные зарплаты вырастут на 10,3% до 112 279 руб."
    }
  ],
  "consequences": [],
  "data_gaps": [
    "keyword baseline; interpretation requires review",
    "Нет даты среза, года выручки, периода платежей и валюты/единицы PAY_AMT.",
    "ТЗ задаёт порог в рублях, но единица REVENUE_COMPANY в CSV явно не обозначена; отбор по числу >15000000000 условен до подтверждения масштаба.",
    "Платежи не доказывают поставки, роль покупателя/поставщика и характер договора.",
    "Полнота банковского покрытия неизвестна; отсутствующие платежи не равны отсутствию бизнеса.",
    "Нет рыночного знаменателя, поэтому реальная доля рынка и позиция на рынке неизвестны.",
    "ФТС не задаёт направление торговли, объём, валюту, товары или даты операций.",
    "Связь с физлицом не задаёт роль, собственность, контроль или бенефициарное владение.",
    "Флаги продуктов не задают остатки, сроки, валюты, ставки или долю финансирования.",
    "Группы наблюдаются частично; суммы выручки по группе не консолидированы.",
    "Roadmap и предварительный ZIP недоступны в полученных исходниках; совместимость с ними не подтверждена.",
    "Пустые поля исходного профиля: AMOUNT_WORKERS_SPARK_GRADATION, FTS_COUNTRY_NAME",
    "Связанные физлица в предоставленном файле не наблюдаются.",
    "Bank analytical context unavailable; catalog metadata is not bank evidence."
  ],
  "mechanism": [],
  "opportunities": [],
  "outcome": "insufficient_evidence",
  "personalized_conclusions": [],
  "refusal": {
    "known_fact_ids": [
      "news:vedomosti_economics_de04b54888e7:fact:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:0",
      "news:vedomosti_economics_de04b54888e7:excerpt:1"
    ],
    "missing_evidence": [
      "source_limitations",
      "exposure_size"
    ],
    "needed_data": [
      "Данные о структуре расходов компании на персонал (ФОТ) для оценки чувствительности к росту зарплат.",
      "Данные о маржинальности бизнеса для оценки способности поглощать рост издержек.",
      "Сведения о текущем уровне заработных плат в компании для сопоставления с прогнозом Минэкономразвития."
    ],
    "personalization_limit": "Недостаточно данных о финансовых показателях и структуре затрат компании U_10529 для установления связи между макроэкономическим прогнозом роста зарплат и операционными результатами компании.",
    "reason": "Отсутствует связь между макроэкономическим прогнозом роста номинальных зарплат и конкретными финансовыми или операционными характеристиками компании (например, долей ФОТ в выручке или текущим уровнем зарплат), что делает невозможным построение экономического канала влияния."
  },
  "risks": [],
  "uncertainty": [
    "Неизвестна чувствительность компании к росту фонда оплаты труда (ФОТ).",
    "Неизвестна текущая структура затрат компании."
  ]
}
```

Deterministic findings:

```json
[]
```

Semantic review:

```json
{
  "findings": [
    {
      "code": "overcautious_refusal_conditional_channel_supported",
      "path": "draft.refusal.reason",
      "detail": "The refusal claims no link between the macro wage forecast and company characteristics, but existing company features support a conditional channel: profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION = '101-250' establishes a mid-size employer with a material payroll base, and profile:U_10529:raw.CL_PRODUCT_ZPP_MARK = '1.0' indicates a salary-project (зарплатный проект) product relationship. Rising nominal wages (+10.3% this year, +35% over four years per news:vedomosti_economics_de04b54888e7:fact:0 and excerpt:1) are directly relevant to a company with 101-250 employees and an active payroll product. A conditional, direction-only conclusion (e.g., 'if payroll is a significant cost, wage growth pressures costs; as a ZPP client, salary-indexation and retention dynamics are relevant') is supportable without quantified exposure."
    },
    {
      "code": "missing_evidence_not_blocking",
      "path": "draft.refusal.missing_evidence",
      "detail": "The refusal lists 'exposure_size' as blocking, but missing exposure magnitude alone need not prevent a conditional analysis. Known facts (news:vedomosti_economics_de04b54888e7:fact:0, excerpt:0, excerpt:1) plus company features (profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION, profile:U_10529:raw.CL_PRODUCT_ZPP_MARK) suffice for qualitative, condition-framed personalized conclusions for role 'ceo' under event_type 'labour_market'. Demanding ФОТ share, margin, and internal salary levels is excessive for a conditional channel."
    },
    {
      "code": "empty_personalization_unjustified",
      "path": "draft.personalized_conclusions",
      "detail": "draft.personalized_conclusions, draft.mechanism, draft.consequences, draft.risks, draft.opportunities and draft.actions are all empty despite supported forecast facts and relevant company features. At minimum, a conditional mechanism (wage growth → payroll cost pressure for a 101-250 employee firm; ZPP product relevance for salary funding/indexation) and a CEO-relevant action (review salary indexation and payroll-product terms) should be drafted with explicit conditions and uncertainty flags."
    },
    {
      "code": "bank_view_correct_but_refusal_overbroad",
      "path": "draft.bank_view",
      "detail": "Empty draft.bank_view is correct since bank_position is empty and no bank source exists; however this does not justify refusing all personalization. The refusal should be narrowed to quantitative claims only."
    }
  ],
  "decision": "revise"
}
```

Final verification: revise; published=false.

## E. Hypotheses and strength of evidence

**H1 - insufficient context is the main cause:** not established as a sufficient explanation. Old100% title-only input was a genuine limitation; the controlled GLM ablation gives4/4 substantive on both rich and title inputs, with generic/unsupported implications still present. Gemma refuses all four rich examples. Richer input helps specify facts but this study does not demonstrate a causal usefulness gain. Evidence strength: small controlled ablation, qualitative scoring, no independent labels.

**H2 - GLM is better than Gemma on identical inputs:** supported for conditional drafting in this task. Identical12 input pairs yield8/12 substantive GLM vs0/12 Gemma, with all four unmatched GLM choices refusing. After targeted corrections, two real fixed GLM interpretations passed Gate3 and Critic, but final Gate4 correctly blocks T2 for unsupported extra numeric metadata. Not proof of universal superiority, calibrated factual accuracy or production reliability. Evidence strength: direct paired observations, single generation per cell, no randomization or human adjudication.

**H3 - our checks cause avoidable rejections:** supported for specific defects. Provenance-known numeric IDs, exact gap prose dependence and redundant generic duplication of typed feature references create avoidable blocks. Source-number occurrence provenance prevents blanket same-value licensing. Critic positive OK checks can falsely trigger the necessary nonempty-findings guard. These defects were fixed narrowly; actual unknown references, invented quantitative company effects and missing company links remain blocked. Evidence strength: red/green mutations, exact raw replay and fixed-Draft comparisons; not an estimate of population error rates.

## F. Next decision

Use GLM low-effort Analyst -> Gate4 -> outcome-specific GLM Critic7 -> human review. Keep model selection explicit (`--model z-ai/glm-5.3-flash`) and legacy Gemma replay unchanged; do not infer deployment from this local recommendation. The current development prompt suite is7 (Analyst wording unchanged from6; substantive Critic adds defect-only findings); schema remains v2 with additive optional source_numbers.

Priority1: obtain independent labels for economic grounding, warranted versus excessive refusal and weak international/exposure links. Priority2: remove bank-sales framing from user-role outputs in a separate controlled prompt experiment. Priority3: extend typed source-number coverage to genuine company facts and general counts rather than whitelisting arbitrary digits. Priority4: evaluate a small fresh unseen holdout with the selected GLM workflow and immutable source archives where possible. No automatic correction of old model prose, no unchecked conversion to Insight and no backend integration.

## Questions for ChatGPT

- Is GLM low-effort sufficiently reliable on independently labeled industry/exposure cases to become the default Analyst?
- Which exact source-to-company conditional links deserve analysis rather than refusal?
- Should informative but generic conditional analysis remain human-reviewable or be rejected as not useful?
- How should known workforce bands and general source counts be represented without licensing forecast transfer?
- Can an independently labeled or different-model Critic reduce self-agreement and weak-link misses?
- What minimum evidence and source freshness would justify any future automatic publication?

## Audit and reproduction

quality-summary-034.json records per-run attempt counts, budget observations, stage/model totals and metadata corrections. In two nested final Critic records the analyst_prompt_version inherited a suite tag5 although exact retained Analyst request/response bytes are the frozen v6 source. The authoritative version6 is recorded in the audit, originals are unchanged, and code plus cross-recording regression now preserve component versions. Requested model identity was never changed.

All original files remain in ml/.scratch/ml-quality-research/. New runs use ml034-*; exact frozen cases and variants are committed under fixtures/. Replay audit covers prior23 plus all new outcomes, with each physical attempt ID matched to the persistent ledger. Raw request/response text is never replaced by normalized or repaired content. Derived replay comparisons normalize only absent optional source_numbers defaults.

Example verification:

```powershell
ml/.scratch/venv/Scripts/python.exe -m pytest --import-mode=importlib ml/business_analysis_v1 ml/news_events_v1 ml/company_event_matching_v1 ml/integration_v1 -q
ml/.scratch/venv/Scripts/ruff.exe check ml/business_analysis_v1
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.replay_live ml/.scratch/ml-quality-research/ml034-critic-final
```

Input SHA256:
- data/news-snapshot/news.jsonl: 00145a651e81100c52ef819d87f325bcb4f49ba7eb06c62d0c8145f1aece0c8f
- ml/company_profiles_v1/results/company_profiles.jsonl: 486072c16e74caeace0dc304f953cec30e099d61a30faa584770a0374107a792


## Final QA correction - Gate4

A final read-only review found malformed source_numbers metadata in confirmed_facts of T2:
a declared date is absent from both its cited quotation and designated claim mention.
The main statement is still a verbatim supported headline, but unused metadata must not
escape validation. A red regression demonstrated the skip; Gate4 now validates provided
numeric provenance in every section, including confirmed_facts/bank_view, while exact
source quotations need no number annotations. Original Gate3 Critic acceptance is retained
historically; final offline calibration blocks T2. T1 still passes. No new paid calls were
made to force T2 acceptance. The remaining positive result is one fully passing substantive
candidate and another useful textual candidate needing correction, not two final acceptances.

A report-inventory scratch script accidentally reused its output path variable and overwrote
one new derived T4 trace with report text. The raw Analyst response/source recording was
unchanged; no Critic attempt existed for that blocked case. The trace was reconstructed from
that raw source and Gate3, the accidental report bytes were archived, and trace-recovery.json
records the incident. All original ML-03.3c raw traces remained untouched. Full replay and
ledger reconciliation were rerun after recovery. The report writer now uses distinct paths.

|Case|Final Gate4 review|Reason|
|---|---|---|
|quality-A2|revise|Gate passes; stored Critic outcome retained|
|quality-C1|accept_for_review|Gate passes; stored Critic outcome retained|
|quality-T1|accept_for_review|Gate passes; stored Critic outcome retained|
|quality-T2|revise|invalid_numeric_provenance|

## Complete new run inventory

|Run|Case|Analytical outcome|Historical review/error|New physical attempts|
|---|---|---|---|---|
|ml034-critic-final|quality-A2|insufficient_evidence|revise|1|
|ml034-critic-final|quality-C1|insufficient_evidence|accept_for_review|1|
|ml034-critic-final|quality-T1|substantive_analysis|accept_for_review|1|
|ml034-critic-final|quality-T2|substantive_analysis|accept_for_review|1|
|ml034-critic-fixed|quality-A1|insufficient_evidence|revise|1|
|ml034-critic-fixed|quality-A2|insufficient_evidence|revise|1|
|ml034-critic-fixed|quality-C1|insufficient_evidence|accept_for_review|1|
|ml034-critic-fixed|quality-C2|insufficient_evidence|revise|0|
|ml034-critic-fixed-c2|quality-C2|insufficient_evidence|accept_for_review|1|
|ml034-gemma-main|quality-A2|insufficient_evidence|accept_for_review|2|
|ml034-gemma-main|quality-A3|insufficient_evidence|accept_for_review|2|
|ml034-gemma-main|quality-A4|insufficient_evidence|revise|1|
|ml034-gemma-main|quality-B1|not_produced|ValidationError|1|
|ml034-gemma-main|quality-B2|insufficient_evidence|accept_for_review|2|
|ml034-gemma-main|quality-B3|insufficient_evidence|accept_for_review|2|
|ml034-gemma-main|quality-B4|insufficient_evidence|accept_for_review|2|
|ml034-gemma-main|quality-C2|insufficient_evidence|revise|1|
|ml034-gemma-main|quality-C3|not_produced|ValidationError|1|
|ml034-gemma-main|quality-C4|not_produced|ValidationError|1|
|ml034-gemma-pilot|quality-A1|insufficient_evidence|accept_for_review|2|
|ml034-gemma-pilot|quality-C1|insufficient_evidence|accept_for_review|2|
|ml034-glm-ablation|quality-H1|substantive_analysis|revise|1|
|ml034-glm-ablation|quality-H2|substantive_analysis|revise|1|
|ml034-glm-ablation|quality-H3|substantive_analysis|revise|1|
|ml034-glm-ablation|quality-H4|substantive_analysis|revise|1|
|ml034-glm-low-pilot|quality-A1|substantive_analysis|revise|1|
|ml034-glm-low-pilot|quality-C1|insufficient_evidence|accept_for_review|2|
|ml034-glm-main|quality-A2|substantive_analysis|revise|1|
|ml034-glm-main|quality-A3|substantive_analysis|revise|1|
|ml034-glm-main|quality-A4|substantive_analysis|revise|1|
|ml034-glm-main|quality-B1|substantive_analysis|revise|1|
|ml034-glm-main|quality-B2|substantive_analysis|revise|1|
|ml034-glm-main|quality-B3|substantive_analysis|revise|1|
|ml034-glm-main|quality-B4|substantive_analysis|revise|1|
|ml034-glm-main|quality-C2|insufficient_evidence|accept_for_review|2|
|ml034-glm-main|quality-C3|insufficient_evidence|revise|1|
|ml034-glm-main|quality-C4|insufficient_evidence|accept_for_review|2|
|ml034-glm-pilot|quality-A1|not_produced|ValidationError|1|
|ml034-glm-pilot|quality-C1|not_produced|ValidationError|1|
|ml034-glm-targeted|quality-T1|substantive_analysis|revise|1|
|ml034-glm-targeted|quality-T2|substantive_analysis|revise|1|
|ml034-glm-targeted|quality-T3|substantive_analysis|revise|1|
|ml034-glm-targeted|quality-T4|substantive_analysis|revise|1|
|ml034-glm-targeted-prompt|quality-T1|substantive_analysis|revise|1|
|ml034-glm-targeted-prompt|quality-T2|substantive_analysis|revise|1|
|ml034-glm-targeted-prompt|quality-T3|substantive_analysis|revise|1|
|ml034-glm-targeted-prompt|quality-T4|substantive_analysis|revise|1|
|ml034-typed-citations|quality-T1|substantive_analysis|accept_for_review|1|
|ml034-typed-citations|quality-T2|substantive_analysis|revise|1|
|ml034-typed-citations|quality-T3|substantive_analysis|revise|0|
|ml034-typed-citations|quality-T4|substantive_analysis|revise|0|


## Final verification results

132 tests passed in the combined Business Analysis, News Events, Matching and local Integration
suite. One additional focused historical-metadata replay regression passed after the final replay
compatibility change. Company Profiles:7 passed separately with its existing PYTHONPATH setting.
Ruff check and format pass. git diff --check passes. All74 outcomes (prior23 plus new51) replay
under their recorded policies, with every physical attempt ID matched to the persistent ledger.
Canonical Gate4 outcomes are separately recorded; historical acceptance is not rewritten.

Final reviews: Spec found no remaining implementation deviation after source-number occurrence
and typed-feature reference fixes. Standards found no scope/secrets/live-opt-in breach; its
final unused-metadata finding was fixed by Gate4 rather than merely disclosed. YAGNI review
found no unnecessary processing framework/dependency. Economic labels remain implementer
self-review, with independent human assessment pending.
