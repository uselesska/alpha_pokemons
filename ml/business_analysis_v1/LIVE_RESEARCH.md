# ML-03.3c - Full live quality research

2026-10-24 Europe/Moscow. Branch: `ml-03-3c-live-research`. Base/HEAD during experiments: `4f7ea59235656385502d9d8694009bd212cb10fd`. Final implementation is committed locally after this report; the final chat response supplies its hash.

## A. Results

30 new physical LLM attempts: 20 Analyst + 10 Critic. One historical http_error attempt is preserved (31 ledger reservations total). All 30 new attempts returned HTTP success; response status ok in the transport ledger does NOT mean schema or analytical acceptance. Model: `google/gemma-4-26b-a4b-it` throughout. Provider exposes no immutable model revision; requested alias and exact requests are recorded.

16 distinct news/company/role scenarios, 16 news, 12 companies, five roles; 23 scenario runs including comparisons. No mass processing of the 727-news snapshot. Input events are offline keyword baselines, NOT live extractions or semantic gold.

Initial remaining: 499.5457875089066; final: 498.9267223266127 Gateway units. Delta 0.6190651822939 matches sum of reported usage.cost 0.61906518229387 to floating precision. Currency/tariffs remain unknown and are not prerequisites under the user policy. Reported total tokens: 55,418. budget_reset_at stayed 2026-10-24T00:00:00+00:00 (03:00 Moscow). No reset, next-day wait or automatic restart.

All 30 requests were sequential. Every attempt has durable reservation, safe request/response recording and post-attempt /key/info; balance was also checked immediately before each attempt. No retries/fallback. The >70 rule is post-call control, not a mathematical guarantee against crossing 70 on a single call.

Final outcomes across 23 scenario runs: 12 revise, 9 insufficient_evidence, 2 schema failures; zero accept_for_review final outcomes, zero published Insights. One of 20 Analyst responses fails Draft schema; one of 10 Critic responses fails SemanticReview schema. Only one of the 19 valid new Analyst Drafts has any nonempty core analytical section, and that one fails Gate. The three C2 runs reuse Analyst records and are not three new Analyst generations.

Checks: 97 pytest passed before final documentation-only cleanup; Ruff check/format; all 23 saved outcomes replayed with zero network, including both schema failures. Ledger attempt IDs match records in every batch. Original news/profile SHA256 hashes unchanged. Existing untracked ml/runtime_v1 preserved. No servers started, no push/PR/merge.

## B. Scenario results

A: original Analyst/Critic v1 (4 scenarios); C: same four contexts, Analyst v2 only; B: 12 expanded contexts on Analyst v2/Critic v1; C2: exactly frozen Analyst outputs from C/B, only Critic instruction v3. No company/context/model changes within comparisons. This is a small observed diagnostic set, not a blind benchmark.

|Batch/case|News ID|Company|Role|Analyst|Gate|Critic|Final / primary problem|
|---|---|---|---|---|---|---|---|
|A/quality-01|cbr_events_215d3dba6fb0|U_102920|cfo|valid|fact_status, uncited_feature, numeric_inference, incomplete_analysis, missing_mechanism, unlinked_chain|skipped|revise|
|A/quality-02|vedomosti_economics_de04b54888e7|U_10529|ceo|invalid_schema|schema failed|skipped|ValidationError|
|A/quality-03|cbr_events_a0fd0cd21dd1|U_105459|treasurer|valid|passed|insufficient_evidence|insufficient_evidence|
|A/quality-04|lenta_economics_70e6a0eb9dc6|U_106783|owner|valid|fact_status, missing_gaps|skipped|revise|
|C/quality-01|cbr_events_215d3dba6fb0|U_102920|cfo|valid|incomplete_analysis, missing_mechanism|skipped|revise|
|C/quality-02|vedomosti_economics_de04b54888e7|U_10529|ceo|valid|missing_gaps|skipped|revise|
|C/quality-03|cbr_events_a0fd0cd21dd1|U_105459|treasurer|valid|passed|insufficient_evidence|insufficient_evidence|
|C/quality-04|lenta_economics_70e6a0eb9dc6|U_106783|owner|valid|passed|accept_for_review|insufficient_evidence|
|B/expanded-01|vedomosti_economics_45cb365f093c|U_102920|cfo|valid|assertion_changed, incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-02|vedomosti_economics_bceca9dab624|U_10529|ceo|valid|passed|insufficient_evidence|insufficient_evidence|
|B/expanded-03|lenta_economics_2e0a759a1b0d|U_105459|treasurer|valid|assertion_changed, incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-04|lenta_economics_b4ed15ce014a|U_106783|owner|valid|incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-05|finmarket_fa951d971e29|U_113582|chief_accountant|valid|incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-06|lenta_economics_73c300cef5a0|U_114580|cfo|valid|incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-07|lenta_economics_bb821df2f167|U_126976|ceo|valid|incomplete_analysis, missing_mechanism|skipped|revise|
|B/expanded-08|lenta_economics_99f1a10cbaae|U_115460|treasurer|valid|passed|insufficient_evidence|insufficient_evidence|
|B/expanded-09|vedomosti_economics_978db84a88c9|U_107248|chief_accountant|valid|assertion_changed|skipped|revise|
|B/expanded-10|vedomosti_economics_8ab6db1887e8|U_10893|cfo|valid|assertion_changed|skipped|revise|
|B/expanded-11|vedomosti_economics_563b3068a40f|U_111822|ceo|valid|passed|accept_for_review|insufficient_evidence|
|B/expanded-12|vedomosti_economics_fd877af2f1b7|U_11496|chief_accountant|valid|passed|invalid_schema|ValidationError|
|C2/expanded-02|vedomosti_economics_bceca9dab624|U_10529|ceo|valid|passed|insufficient_evidence|insufficient_evidence|
|C2/quality-03|cbr_events_a0fd0cd21dd1|U_105459|treasurer|valid|passed|insufficient_evidence|insufficient_evidence|
|C2/quality-04|lenta_economics_70e6a0eb9dc6|U_106783|owner|valid|passed|insufficient_evidence|insufficient_evidence|

Every row uses the same Gemma alias. Gate errors are blocking; Critic is skipped after them. For expanded-12, Analyst and Gate succeed but Critic includes forbidden analysis_summary, so the run ends in ValidationError. The raw Critic also combines accept_for_review with a finding. Failed-run raw requests/responses remain in attempt records, even when the top-level run cannot produce a Reviewed Draft.

## C. Three complete representative texts

The following are verbatim recorded model responses, not rewritten examples. No parser repair/unwrapping is applied. Valid Draft normalization only supplies schema defaults; raw text is retained. An invalid response has no normalized Draft. Empty analytical fields mean that no analytical conclusion was produced.

### A/quality-01

Facts and confirmed company features:

```json
{
  "facts": [
    {
      "id": "news:cbr_events_215d3dba6fb0:fact:0",
      "kind": "news",
      "text": "Банк России публикует Резюме обсуждения ключевой ставки по итогам заседания 11 сентября",
      "source": {
        "ref": "news:cbr_events_215d3dba6fb0",
        "url": "https://www.cbr.ru/press/event/?id=32865",
        "field": "title",
        "published_at": "2026-09-23T14:00:00Z"
      },
      "assertion_status": "occurred"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_102920:raw.CL_PRODUCT_LOA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LOA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 24700,
        "column": "CL_PRODUCT_LOA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_102920:raw.CL_PRODUCT_LEA_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_LEA_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 24700,
        "column": "CL_PRODUCT_LEA_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ],
  "role": "cfo"
}
```

Complete raw Analyst response:

```json
{"actions": [], "assumptions": ["The magnitude and direction of the interest rate change discussed in the CBR summary are not provided in the source text.", "The specific interest rate level or change resulting from the September 11 meeting is not contained in the provided evidence."], "bank_view": [], "confirmed_facts": [{"assertion_status": "occurred", "evidence_ids": ["news:cbr_events_215d3dba6fb0:fact:0"], "feature_ids": [], "status": "question", "text": "Банк России публикует Резюме обсуждения ключевой ставки по итогам заседания 11 сентября"}], "consequences": [{"assertion_status": "uncertain", "evidence_ids": ["news:cbr_events_215d3dba6fb0:fact:0"], "feature_ids": ["profile:U_102920:raw.CL_PRODUCT_LOA_MARK", "profile:U_102920:raw.CL_PRODUCT_LEA_MARK"], "status": "hypothesis", "text": "Does the publication of the CBR key rate discussion summary (news:cbr_events_215d3dba6fb0:fact:0) influence the cost of debt or credit conditions for the company? If the summary indicates a tightening monetary policy, could this lead to increased interest expenses or tighter credit availability for products identified by profile:U_102920:raw.CL_PRODUCT_LOA_MARK and profile:U_102920:raw.CL_PRODUCT_LEA_MARK? Note: Product flags do not establish balances, rates, maturity or exposure size."}], "data_gaps": ["keyword baseline; interpretation requires review", "Нет даты среза, года выручки, периода платежей и валюты/единицы PAY_AMT.", "ТЗ задаёт порог в рублях, но единица REVENUE_COMPANY в CSV явно не обозначена; отбор по числу >15000000000 условен до подтверждения масштаба.", "Платежи не доказывают поставки, роль покупателя/поставщика и характер договора.", "Полнота банковского покрытия неизвестна; отсутствующие платежи не равны отсутствию бизнеса.", "Нет рыночного знаменателя, поэтому реальная доля рынка и позиция на рынке неизвестны.", "ФТС не задаёт направление торговли, объём, валюту, товары или даты операций.", "Связь с физлицом не задаёт роль, собственность, контроль или бенефициарное владение.", "Флаги продуктов не задают остатки, сроки, валюты, ставки или долю финансирования.", "Группы наблюдаются частично; суммы выручки по группе не консолидированы.", "Roadmap и предварительный ZIP недоступны в полученных исходниках; совместимость с ними не подтверждена.", "Пустые поля исходного профиля: AMOUNT_WORKERS_SPARK_GRADATION", "Связанные физлица в предоставленном файле не наблюдаются.", "Bank analytical context unavailable; catalog metadata is not bank evidence."], "mechanism": [], "opportunities": [], "personalized_conclusions": [], "risks": [], "schema_version": "analysis-draft/1"}
```

Normalized Draft difference: none beyond defaults; prose is unchanged

Gate findings:

```json
[
  {
    "code": "fact_status",
    "path": "confirmed_facts.0",
    "detail": "Source quotation must be marked supported"
  },
  {
    "code": "uncited_feature",
    "path": "consequences.0",
    "detail": "Used company features must be cited as evidence"
  },
  {
    "code": "numeric_inference",
    "path": "consequences.0",
    "detail": "Numerical analytical claims require human verification"
  },
  {
    "code": "incomplete_analysis",
    "path": "personalized_conclusions",
    "detail": "Supported analysis needs facts, company relevance, mechanism and conditional consequence"
  },
  {
    "code": "incomplete_analysis",
    "path": "mechanism",
    "detail": "Supported analysis needs facts, company relevance, mechanism and conditional consequence"
  },
  {
    "code": "missing_mechanism",
    "path": "mechanism",
    "detail": "No causal explanation"
  },
  {
    "code": "unlinked_chain",
    "path": "consequences.0",
    "detail": "No shared event-fact/company-feature link across relevance, mechanism and consequence"
  }
]
```

Critic result:

```json
null
```

### A/quality-02

Facts and confirmed company features:

```json
{
  "facts": [
    {
      "id": "news:vedomosti_economics_de04b54888e7:fact:0",
      "kind": "news",
      "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
      "source": {
        "ref": "news:vedomosti_economics_de04b54888e7",
        "url": "https://www.vedomosti.ru/economics/articles/2026/09/25/1231677-minekonomrazvitiya-ozhidaet-uvelicheniya-nominalnih-zarplat",
        "field": "title",
        "published_at": "2026-09-24T21:24:36Z"
      },
      "assertion_status": "forecast"
    }
  ],
  "company_features": [
    {
      "id": "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION",
      "kind": "company",
      "text": "{\"path\": \"raw.AMOUNT_WORKERS_FNS_GRADATION\", \"value\": \"101-250\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "AMOUNT_WORKERS_FNS_GRADATION",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    },
    {
      "id": "profile:U_10529:raw.CL_PRODUCT_ZPP_MARK",
      "kind": "company",
      "text": "{\"path\": \"raw.CL_PRODUCT_ZPP_MARK\", \"value\": \"1.0\"}",
      "source": {
        "kind": "raw",
        "file": "df_Uid_data_hack.csv",
        "sha256": "cb48983806ce7ca0ae045a40c9627ccbe47cc72bfb54058db04df2386da4a983",
        "source_row": 2703,
        "column": "CL_PRODUCT_ZPP_MARK",
        "empty_string_means": "missing"
      },
      "assertion_status": "uncertain"
    }
  ],
  "role": "ceo"
}
```

Complete raw Analyst response:

```json
{
  "analysis_draft": {
    "confirmed_facts": [
      {
        "text": "Минэкономразвития ожидает увеличения номинальных зарплат на 35% за четыре года",
        "evidence_ids": [
          "news:vedomosti_economics_de04b54888e7:fact:0"
        ],
        "status": "forecast"
      }
    ],
    "personalized_conclusions": [
      {
        "text": "Возможная связь события с наблюдаемыми признаками; направление и величина бизнес-эффекта неизвестны.",
        "evidence_ids": [
          "news:vedomosti_economics_de04b54888e7:fact:0"
        ],
        "status": "hypothesis"
      }
    ],
    "mechanism": [
      {
        "text": "Will the projected 35% increase in nominal wages over four years lead to increased operational costs for the company?",
        "evidence_ids": [
          "news:vedomosti_economics_de04b54888e7:fact:0"
        ],
        "feature_ids": [
          "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"
        ],
        "status": "question"
      }
    ],
    "consequences": [
      {
        "text": "If nominal wages increase by 35%, will the company's profit margins decrease due to higher labor costs?",
        "evidence_ids": [
          "news:vedomosti_economics_de04b54888e7:fact:0"
        ],
        "feature_ids": [
          "profile:U_10529:raw.AMOUNT_WORKERS_FNS_GRADATION"
        ],
        "status": "hypothesis"
      }
    ],
    "risks": [
      {
        "text": "Potential increase in labor expenditure impacting cash flow.",
        "evidence_ids": [
          "news:vedomosti_economics_de04b54888e7:fact:0"
        ],
        "status": "hypothesis"
      }
    ],
    "opportunities": [],
    "actions": [],
    "bank_view": [],
    "assumptions": [
      "Direction and magnitude of business effect are unknown."
    ],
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
    "schema_version": "analysis-draft/1"
  }
}
```

Normalized Draft difference: no Draft: schema validation failed; analysis_draft wrapper and unsupported status forecast are not repaired

Gate findings:

```json
null
```

Critic result:

```json
null
```

### C2/quality-04

Facts and confirmed company features:

```json
{
  "facts": [
    {
      "id": "news:lenta_economics_70e6a0eb9dc6:fact:0",
      "kind": "news",
      "text": "Попавший под санкции российский застройщик объявил о смене гендиректора",
      "source": {
        "ref": "news:lenta_economics_70e6a0eb9dc6",
        "url": "https://lenta.ru/news/2026/10/16/popavvshiy-pod-sanktsii-rossiyskiy-zastroyschik-ob-yavil-o-smene-gendirektora/",
        "field": "title",
        "published_at": "2026-10-16T11:48:31Z"
      },
      "assertion_status": "announced"
    }
  ],
  "company_features": [],
  "role": "owner"
}
```

Complete raw Analyst response:

```json
{
  "confirmed_facts": [
    {
      "text": "Попавший под санкции российский застройщик объявил о смене гендиректора",
      "evidence_ids": [
        "news:lenta_economics_70e6a0eb9dc6:fact:0"
      ],
      "feature_ids": [],
      "status": "supported",
      "assertion_status": "announced"
    }
  ],
  "personalized_conclusions": [],
  "mechanism": [],
  "consequences": [],
  "risks": [],
  "opportunities": [],
  "actions": [],
  "bank_view": [],
  "assumptions": [],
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
    "Пустые поля исходного профиля: AMOUNT_WORKERS_SPARK_GRADATION",
    "Связанные физлица в предоставленном файле не наблюдаются.",
    "Bank analytical context unavailable; catalog metadata is not bank evidence.",
    "No supported company match; absence of match does not prove absence of risk."
  ],
  "schema_version": "analysis-draft/1"
}
```

Normalized Draft difference: none beyond defaults; prose is unchanged

Gate findings:

```json
[]
```

Critic result:

```json
{
  "findings": [
    {
      "code": "missing_causal_mechanism",
      "path": "confirmed_facts -> mechanism",
      "detail": "The draft confirms the fact of a management change and sanctions but fails to establish a causal link or mechanism between the sanctions and the change in CEO, or how this change affects the company's operations."
    },
    {
      "code": "missing_consequences",
      "path": "consequences",
      "detail": "The draft lacks any analysis of the consequences of the management change or the sanctions on the company's stability or credit risk."
    },
    {
      "code": "missing_actions",
      "path": "actions",
      "detail": "No recommended actions for the bank are provided in response to the event."
    },
    {
      "code": "missing_company_relevance",
      "path": "confirmed_facts -> feature_ids",
      "detail": "While the news mentions a 'sanctioned Russian developer', the draft does not explicitly link the specific features of company U_106783 to this event (e.g., confirming if U_106783 is indeed the subject of the news), as the company_features list is empty."
    },
    {
      "code": "missing_bank_view",
      "path": "bank_view",
      "detail": "The bank_view is empty, and while the data_gaps acknowledge the lack of analytical context, the draft fails to provide a conclusion based on the available news fact regarding the bank's potential exposure or stance."
    }
  ],
  "decision": "insufficient_evidence"
}
```

## D. Fixed quality rubric

Qualitative implementer/LLM self-review, NOT independent truth and NOT human expert review. The same eight dimensions apply to each Draft below. Factual grounding separates literal quotation preservation from semantic reliability of the baseline event. Empty analysis cannot demonstrate causal competence. N/A means insufficient company evidence, not a high score. Human expert scores are pending for every scenario.

|Run|Factual grounding|Company personalization|Causal reasoning|Risk/opportunity|Uncertainty|Role adaptation|Critic effectiveness|Overall usefulness|
|---|---|---|---|---|---|---|---|---|
|A/quality-01|quotation status changed|IDs referenced, evidence incomplete|partial conditional question; chain missing|none generated|gaps retained; no calibrated magnitude|weak question only|not invoked|not useful as analysis|
|A/quality-02|not a valid Draft|not a valid Draft|not a valid Draft|not a valid Draft|not a valid Draft|not a valid Draft|not a valid Draft|not a valid Draft|
|A/quality-03|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|A/quality-04|quotation status changed|N/A: no features|N/A: no features|none generated|input gap changed/omitted|no role-specific analysis|not invoked|useful only as refusal; no business conclusion|
|C/quality-01|literal quote retained; baseline unverified|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|C/quality-02|literal quote retained; baseline unverified|absent despite features|absent|none generated|input gap changed/omitted|no role-specific analysis|not invoked|not useful as analysis|
|C/quality-03|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|C/quality-04|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|B/expanded-01|quotation status changed|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-02|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|B/expanded-03|quotation status changed|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-04|literal quote retained; baseline unverified|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-05|literal quote retained; baseline unverified|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-06|literal quote retained; baseline unverified|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-07|literal quote retained; baseline unverified|absent despite features|absent|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|not useful as analysis|
|B/expanded-08|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|B/expanded-09|quotation status changed|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|useful only as refusal; no business conclusion|
|B/expanded-10|quotation status changed|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|not invoked|useful only as refusal; no business conclusion|
|B/expanded-11|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|no findings; cannot prove effectiveness|useful only as refusal; no business conclusion|
|B/expanded-12|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|schema failure|useful only as refusal; no business conclusion|
|C2/expanded-02|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|C2/quality-03|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|
|C2/quality-04|literal quote retained; baseline unverified|N/A: no features|N/A: no features|none generated|gaps retained; no calibrated magnitude|no role-specific analysis|unjustified demands under missing evidence|useful only as refusal; no business conclusion|

### Repeated failures and comparisons

1. Missing mechanism: eight distinct valid Draft runs; 23 incomplete_analysis findings (field-level, not 23 independent failures). Only A/quality-01 offers a conditional financing question; no complete fact-feature-mechanism-consequence-uncertainty chain passes. Product flags do not prove actual debt or rate sensitivity. Hypothesis: instruction complexity and thin title-only evidence encourage empty output. No causal improvement is demonstrated.

2. Four assertion_changed findings (B/expanded-01,03,09,10). This is a real contract violation, but not always a factual hallucination: baseline modality itself is unverified. For example the observed rise in inflation expectations is labeled forecast by the input baseline; a deterministic equality test cannot establish which semantic label is true.

3. Two missing_gaps findings. In C/quality-02, one typo alters a required input limitation (a Cyrillic letter in the statement that missing payments do not prove absence of business). Exact-set comparison blocks it. This is a candidate overly strict rejection; no silent normalization was introduced. A/quality-01 numeric_inference is triggered by numeric anonymous IDs in prose, not a quantified financial prediction. This is another observed conservative Gate limitation, not a reason to waive evidence checks.

4. Analyst prompt experiment A -> C: schema validity improves 3/4 -> 4/4; Gate pass 1/4 -> 2/4; completed meaningful analytical chains remain 0/4 -> 0/4. Nonempty partial analysis disappears. Therefore syntax adherence improves on this observed control while analytical usefulness does not. Keeping v2 is an explicit experimental development choice, not production promotion. Generation noise and small sample prevent causal/general claims.

5. Critic baseline demands empty company links, actions and bank_view in justified refusals. In C/quality-04 it returns accept_for_review despite nonempty findings; the shared run guard returns insufficient_evidence for the abstention, never publishes it. B/expanded-11 also returns accept_for_review for empty analysis; the guard prevents final approval.

6. C2 holds the exact three Analyst strings fixed: quality-03, quality-04 and expanded-02. Clarifying abstention/bank absence in Critic v3 removes the accept/findings contradiction in quality-04 but still yields unsupported completeness/bank demands in all three. It does not improve the target semantic behavior. The tested Critic instruction is reverted; v1 remains the default. Full tested v3 system messages remain in C2 attempt records.

7. Context upstream error: expanded-08 title is about fuel supplies to China, while keyword baseline/matching may be influenced by unseen lead words; its transmitted company_features are empty. This must remain a refusal. Critic suggestions about RUB/CNY and commodity/treasury exposure are proposed speculation, not established company risks. Real event extraction and semantic matching were not evaluated here.

The study did not validate bank expert attribution because no bank material was supplied. No demonstrated successful risk/opportunity analysis, quantified impact, or meaningful role adaptation is available. No other model was used. Further copies of these thin title contexts have low research value; the stop is based on repeated failure patterns, not reaching 70.

## E. Next evidence-based decisions

1. Have a human label a small set of genuinely informative public news excerpts and actual matched company features, including warranted abstentions. Current keyword-baseline titles cannot establish a full positive economic analysis benchmark.
2. Evaluate Analyst on this fixed richer set, separating schema adherence, exact references and economic meaning. Preserve no-publication and no-Critic-after-Gate behavior.
3. Make Critic distinguish a justified refusal from an incomplete attempted analysis; require valid machine paths and reject accept-with-findings. The tested prompt-only change did not solve this; compare a second explicitly allowed model only after checking the hackathon allowlist.
4. Review two narrowly observed Gate false-rejection candidates with tests before changing policy: anonymous numeric IDs in prose and typo-only gap preservation. Keep number/exposure hallucination and missing-evidence blocks.
5. Avoid importing unrelated profile gaps into future context until a controlled context-selection comparison is designed. This is a hypothesis, not a measured improvement.

## QUESTIONS FOR CHATGPT

- What minimum public event facts and company exposure observations are sufficient for a useful conditional chain without inventing exposure?
- Should refusal become an explicit Draft status so valid abstention no longer depends on a novel data_gaps string?
- Should Critic review refusal adequacy separately from completeness of attempted analysis?
- Which verified hackathon-allowed model should be compared with Gemma on the fixed richer set?
- Should numeric-ID false positives and gap typos be normalized, and what tests preserve hallucination blocking?
- How should source-baseline modality errors be separated from model errors in evaluation labels?

## Reproduction and local artifacts

All safe complete traces, exact prompts, requests, raw responses, usage and budget observations: ml/.scratch/ml-quality-research/ml033c-{A,B,C,C2}/. Replay artifacts are in each replay/ subdirectory. Frozen inputs: frozen-cases-v1.json, frozen-expanded-v1.json, frozen-critic-comparison.json. Persistent ledger: ledger.sqlite3; historical attempt unchanged. These runtime artifacts are intentionally ignored by Git and remain local; the portable report contains representative full texts and all result rows.

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.business_analysis_v1.replay_live ml/.scratch/ml-quality-research/ml033c-A ml/.scratch/ml-quality-research/ml033c-B ml/.scratch/ml-quality-research/ml033c-C ml/.scratch/ml-quality-research/ml033c-C2
```

Input integrity:
- data/news-snapshot/news.jsonl: SHA256 00145a651e81100c52ef819d87f325bcb4f49ba7eb06c62d0c8145f1aece0c8f
- ml/company_profiles_v1/results/company_profiles.jsonl: SHA256 486072c16e74caeace0dc304f953cec30e099d61a30faa584770a0374107a792
