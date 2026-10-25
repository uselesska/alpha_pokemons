# Eval dataset: extracted news events × demo clients

The current offline set contains 64 full-text news records from local event-corpus run `corpus-ml063a-final`, paired with four explicitly synthetic exposure fixtures (256 pairs). `news.jsonl` stores event type, assertion modality, subject, source reference and evidence field offsets. Article bodies are not copied into this folder. `scripts/validate_dataset.py` opens the local corpus SQLite file read-only and checks every evidence reference and pair.

The SQLite source is `ml/.scratch/ml063a-event-corpus/corpus.sqlite3`, an ignored local research artifact. A clean checkout without that file cannot independently replay the evidence-offset validation; the dataset keeps run ID, item version, source version and processing key so the exact saved record can be found when the corpus is available. Snapshot positions are corpus row version IDs, not array positions. The corpus's `text_origin` field distinguishes full article text from feed summaries; selected records have factual body evidence, but an extracted event is still a model judgment.

`demo_clients.json` defines fictional exposure rules. These four fixtures are not product demo companies and are not derived from the observed 115 profiles. In particular, `demo_exporter_no_loans` has no bank-loan feature by construction. The separate actual observed-profile demo candidates are documented in [`docs/product/demo-clients.md`](../../../../docs/product/demo-clients.md). The synthetic fixtures must not be connected to production or interpreted as actual company facts.

Labels in `labels.jsonl` are provisional agent judgments, not product-approved or human-reviewed gold. I compared the extracted event facts, assertion modality and each fictional profile's stated exposure logic; I did not verify the publisher's truth or all implications of the full article. Each label contains an explicit `expected_impact` enum (`risk`, `opportunity`, `monitor`, `none`), an exposure feature and a rationale. Proposals, forecasts, opinions and uncertain claims remain qualified as conditional scenarios. No paid calls were made for this dataset work. Model extraction errors may flow into the labels.

Selection is a convenience sample balanced to eight items for each of eight extracted event families: key rate, inflation, commodity prices, logistics, sanctions, regulation, consumer demand and currency. The set spans six assertion modalities (`occurred`, `announced`, `proposed`, `forecast`, `opinion`, `uncertain`) and multiple publishers, but publisher mix is uneven and the local source corpus is time-bounded. It is neither representative nor blind.

Self-review examples:

- `cbr_press_42b35a14adfe` states an occurred decision to hold the key rate at 14%. The construction loan-product marker supports a conditional financing-risk candidate; the no-loan exporter is labelled `none` for a direct loan-cost channel. A product flag does not establish loan balance, rate type or pass-through.
- `interfax_ac490ae55198` is a proposed education-admissions rule. Its extracted body facts concern university admission thresholds, so I labelled it `none` for both construction and exporter fixtures despite the policy/proposal wording. It is a negative boundary example.
- `lenta_economics_378a2f744c4a` is an expert opinion that the ruble strengthened. The exporter fixture gets `monitor`, not a claimed benefit: the profile does not establish transaction currency, export settlement or hedge position. Other fixtures have no explicit currency exposure and are `none`.
- `finmarket_c76d5f2efb80` reports a proposed fuel-price increase. The construction and energy-exporter fixtures receive `monitor` because fuel can be an input, but the extraction does not establish their purchases, and the proposal is not treated as enacted.
- `lenta_economics_eb966bf0c601` reports resumed Russian diesel exports to Turkey and Brazil. Only the fictional energy/raw-material exporter receives an `opportunity` hypothesis; the food exporter is `none` because the described product is diesel, not its stated products. Market/customer match remains unknown.
- `lenta_economics_9a3fcc443845` reports a Brent price rise. The energy exporter receives a conditional `opportunity` hypothesis and construction receives `risk` through its assumed fuel input. Food-sector fixtures receive `none`: no generic pass-through is inferred from this item alone.

These examples are author self-review only, not independent review. Before claiming ranking precision or nDCG, a product/domain reviewer should inspect the source evidence, confirm or change each pair, record reviewer/date, and freeze a separate blind holdout. The current labels must not be presented as human-validated quality.

Run the inexpensive consistency check from the repository root:

```sh
python3 ml/eval/dataset/scripts/validate_dataset.py
```
