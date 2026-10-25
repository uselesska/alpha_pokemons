# Demo client candidates from the observed profile set

These are the four selected product-demo profile candidates and the primary observed-profile clients for the preliminary eval set. They come from the 115-row observed profile output, not from the synthetic eval fixtures. The identifiers are pseudonymous source IDs, not customer-facing names. The profile selections are documented here; this file does not change application seeding or runtime configuration.

| Profile candidate | Observed profile evidence | Useful contrast | What the evidence does not establish |
|---|---|---|---|
| `U_102920` | OKVED 46.38, wholesale food products; `CL_PRODUCT_LOA_MARK=1.0`; `FTS_FLAG=1.0`, countries Peru, Chile, Denmark. | Credit-product marker and FTS/country markers are both present for a food wholesaler. | No loan balance, currency, rate type, export/import direction, trade volume or contract is present. |
| `U_68157` | OKVED 41.20.9, construction of residential/non-residential buildings; `CL_PRODUCT_LOA_MARK=1.0`; `FTS_FLAG=0.0`, country field blank. | Construction-sector profile with a credit-product marker and no positive FTS marker in this row. | The product marker does not prove current borrowing amount or terms. FTS 0 / blank does not prove no cross-border activity. |
| `U_49836` | OKVED 46.38, wholesale food products; `CL_PRODUCT_LOA_MARK=0.0`; `FTS_FLAG=1.0`, countries Peru, Chile, India. | Strongest contrast to `U_102920`: same main OKVED description and observed FTS/country fields, while the loan product marker is 0. | FTS fields do not prove the company is an exporter, nor the direction, value, frequency or current status of trade. A 0 loan-product marker does not prove no debt from any source. |
| `U_10529` | OKVED 46.46, wholesale pharmaceutical products; `CL_PRODUCT_LOA_MARK=0.0`; `FTS_FLAG=0.0`, country field blank. | Different wholesale sector with neither positive loan-product nor FTS marker in the observed row. | Absence of these markers is not evidence of no borrowing, imports/exports, or international exposure. |

The exact source rows are in [`company_profiles.jsonl`](../../ml/company_profiles_v1/results/company_profiles.jsonl): `U_102920` (row 1), `U_10529` (row 2), `U_49836` (row 88), `U_68157` (row 101). The input fields are preserved in each row's `raw` object. The profile generator marks `REVENUE_COMPANY` units and period unknown; do not present its numeric scale as verified rubles or a dated revenue value.

Use these profiles to vary relevance candidates: financing/rate items can be surfaced for a positive loan-product marker, and customs/currency/trade items can be considered when FTS/country markers are present. Treat both as candidate signals only. The rules in the profile pipeline likewise warn that a product marker does not establish debt terms, and FTS does not provide trade direction or volume.

The `observed_demo_clients.json` and `observed_labels.jsonl` files in [`ml/eval/dataset`](../../ml/eval/dataset/README.md) use these same four observed profile IDs for the primary preliminary eval. `demo_clients.json` and `labels.jsonl` are a separate synthetic contrast stress set; they are not runtime demo clients.
