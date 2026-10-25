# ML-06.3 P0 — six ML-06.2 insufficient_data cases

All six final cases were inspected against their pinned raw source version,
canonical company profile, Event, exact paid Semantic request/response and
saved validation trace. All six stopped at `thematic_needs_evidence` with
`validator.error=None`. Analyst, Gate5 and Critic7 were not reached.

The offline harness verified quote offsets against the original body, exact
cache request/response hashes, linkage to immutable paid attempts in the shared
ledger, and replay of all six saved Semantic responses. No cache miss, timeout,
schema failure, or deterministic false rejection was demonstrated. No paid
requests were made for this diagnosis.

| Case / pair | Root cause and categories | Fixable? / change | Before → after saved replay |
|---|---|---|---|
| `fresh-inflation`: U_19717 × vedomosti_economics_b37454e1c524 | Extraction selected headline CPI and forecasts but omitted the body sentence about gasoline prices. The company's observed activity is retail motor fuel. Categories 4 + 2: recoverable evidence coverage loss; the Semantic refusal is understandable on the evidence it actually received. | Yes: a new extraction version should retain concrete sector components with exact original offsets, then re-evaluate conditional retail-fuel market planning. This does not prove procurement costs, margins or actual company effects. | insufficient_data → insufficient_data; no new inference claimed |
| `fresh-fish-demand`: U_102920 × lenta_economics_44ad8aeab2bc | Registered OKVED 46.38 overlaps fish, but actual fish assortment and downstream sales channel are unknown. Conditional assortment planning may be useful; a supported company effect is not established. Categories 2/3, possible Semantic conservatism (6), unproven. | Borderline research case: explicitly distinguish registered activity from current product assortment. Do not treat it as a proven false rejection or infer current fish sales. | insufficient_data → insufficient_data |
| `fresh-fx`: U_102920 × lenta_economics_a5de5b0d4446 | FTS country associations do not establish import direction, settlement currency, FX balances, or FX debt. Categories 2/3. | Keep refusal until actual currency/exposure evidence exists. | insufficient_data → insufficient_data |
| `fresh-insurance`: U_19717 × cbr_events_08aac01eeb6e | Fuel-retail activity does not prove ownership/operation of a legally covered hazardous facility, its insurance contract or tariff category. Categories 2/3. | Keep refusal; facility status and contract/category evidence are missing. | insufficient_data → insufficient_data |
| `fresh-tax-proposal`: U_102920 × vedomosti_economics_4283e318cb5d | Broad seafood activity does not prove trade in the named delicacies; the proposal's final goods list and timing are unknown. Additionally, Discovery matched VAT-rate wording as financing because of the broad `ставк` stem. Categories 2/3/5. | Keep substantive refusal. Improve precision of financing Discovery cues in a new version; preserve proposal modality and missing product exposure. | insufficient_data → insufficient_data |
| `fresh-wages`: U_107248 × lenta_economics_26fbf47f7bc1 | Moscow employer; article describes regional extrema elsewhere rather than a wage change in its observed operating/hiring market. Worker count alone does not establish this exposure. Categories 2/3. | Keep refusal; relevant geography or actual wage-change evidence is needed. | insufficient_data → insufficient_data |

Categories refer to the user task's P0 classification. These are AI-assisted
source inspections, not independent human ground truth. Four refusals are
well justified by missing exposure; one case has demonstrated extraction
coverage loss; the fish case remains borderline rather than a fabricated
positive. Broad shortlist membership is not the same as proven applicability.

## Concrete recovery location

For inflation, source version 536, `body[547:653]` (Unicode codepoints,
end-exclusive) contains the omitted gasoline-price component. Its exact text
and source SHA are recorded in the private evidence bundle. The old Event has
no fact ID for that component. A new run must create ordinary versioned fact
IDs from the original quote; it must not rewrite the historical Event or raw
response.

Recovery target: an explicitly conditional retail-price planning channel from
observed registered fuel-retail activity. This is not evidence of supplier
contracts, cost pass-through, margin, realized profit, or a numerical effect.
The existing Validator/Gate rules should remain unchanged.

## Engineering result

Added `ml.fulltext_recommendations.diagnose.diagnose(trace)`: a pure read-only
summary of the actual stop stage, reason codes and missing evidence. It does
not call a model, assign quality labels, or convert refusals into candidates.
Seven targeted tests pass, including the invariant that a Semantic abstention
cannot be labelled a failure of an unreached Gate/Critic. Ruff check passes.

Reproducible local command:

```powershell
& ml/.scratch/venv/Scripts/python.exe -X utf8 ml/.scratch/ml063/failure/analyze.py
& ml/.scratch/venv/Scripts/python.exe -X utf8 -m pytest ml/fulltext_recommendations/test_diagnose.py -q
```

Private evidence: `ml/.scratch/ml063/failure/<case>.json` contains pinned full
source/profile/trace/raw linkage; `summary.json` contains classifications and
before/after replay results. Existing paid artifacts remain unchanged.

No global Gate relaxation, historical response editing, or new paid inference
was performed. Any later positive result must be reported separately with its
new request/version and actual validation outcome.
