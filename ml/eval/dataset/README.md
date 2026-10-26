# Eval dataset: extracted news events × client profiles

This folder has two separate evaluation slices over the same 64 references to saved full-text event-corpus records:

- **Primary preliminary set:** `observed_demo_clients.json` and `observed_labels.jsonl`, pairing 64 items with four selected anonymized profile records from the 115 observed profiles (256 provisional labels). These profile candidates are also described in [`docs/product/demo-clients.md`](../../../docs/product/demo-clients.md).
- **Supplemental synthetic stress set:** `demo_clients.json` and `labels.jsonl`, pairing the same items with four fictional profiles (256 provisional labels). These help exercise contrasting exposure cases, including a fictional exporter with no bank-loan feature. They are not the product demo clients and are not derived from the observed four.

`news.jsonl` stores extracted event type, assertion modality, subject, source reference and evidence offsets. It does not include article bodies or evidence quotes. The source is the saved local event-corpus run `corpus-ml063a-final` (487 items) in ignored `ml/.scratch/ml063a-event-corpus/corpus.sqlite3`. Every row stores run ID, item version, source version, and processing key. The validator opens SQLite read-only and checks the saved facts and offsets. A clean checkout without this ignored corpus cannot independently replay those checks.

The observed profile export includes only pseudonymous profile IDs, main OKVED fields, loan-product marker, FTS marker/country names and source-row provenance. It excludes personal names and payment/counterparty data. A loan-product marker is not a loan balance or terms. An FTS flag/country list does not determine trade direction, volume, activity period, currency or commercial effect. Zero/blank markers do not prove absence of borrowing or international exposure.

Observed labels mark `monitor` when an available feature makes a saved event a reasonable candidate for review but the direction/exposure remains unknown; labels use `none` where these limited fields show no supported overlap. The primary set does not assign `risk` or `opportunity` because the observed profiles do not establish the loan terms, transaction direction or specific contract needed to support those outcomes from these items. `U_10529` has no relevant pair in this selected 64-item set under the limited fields; this is not evidence that the profile has no exposure. A `relevant=false` label likewise means “no overlap shown in available evidence,” not proof of irrelevance.

Synthetic labels use explicit fictional exposure rules and may include conditional risk or opportunity hypotheses. They must remain separate from the primary observed-profile results.

Both files of labels are provisional agent judgments, not product-approved or human/domain-reviewed gold. For observed clients, the rules are feature-limited; for synthetic clients, the exposures are fictional. The event extraction is itself a model judgment, and this work did not verify publishers' claims against independent sources. The 64-item sample has eight records per extracted event family (key rate, inflation, commodity prices, logistics, sanctions, regulation, consumer demand and currency), six assertion modalities, uneven publisher mix, and a time-bounded source corpus. It is neither representative nor blind. Do not report precision@k, nDCG or production quality against these labels as human-validated metrics.

Author self-review cases for the synthetic stress set, including proposed and forecast boundary examples, are listed below:

- A held key rate is a candidate financing monitor for a positive loan-product signal; it is `none` for the no-loan synthetic exporter. A marker alone does not establish debt amount, rate type or pass-through.
- A proposed education-admissions rule is `none` for construction and exporters even though it is a policy proposal.
- A ruble-strengthening expert opinion is `monitor`, not a claimed exporter benefit, because currency and hedge exposures are unspecified.
- A proposed fuel-price increase is `monitor` for fictional input users, not an enacted price increase.
- Resumed diesel exports and rising Brent are conditional opportunity hypotheses only for the fictional energy/raw-material exporter; the food fixture is excluded from diesel output, and construction receives only a fuel-input risk hypothesis for the oil-price event.

These are author self-review examples, not independent review. Run the inexpensive consistency check from the repository root:

```sh
python3 ml/eval/dataset/scripts/validate_dataset.py
```

On a clean checkout without the ignored event corpus, use `python3 ml/eval/dataset/scripts/validate_dataset.py --metadata-only`; this still checks all 256 unique news/client pairs in both slices, profile IDs/features and profile provenance, but skips saved-event offset verification.
