# ML-04.4 restored evaluation and evidence gaps

This is an offline, AI-assisted audit of saved decisions. It is not a human gold
set, a precision/recall estimate, a new holdout experiment or a production approval.
No model, Gateway balance or external article endpoint was called.

## Restoration

The reproducible command is:

```bash
python -m ml.semantic_feed_v1.reports.ml044.audit --output ml/.scratch/my-audit.json
```

It refuses to overwrite the requested output. The checked-in
`restoration-audit.json` records byte hashes, corpus raw-response content hashes,
cache keys, original Event/Profile fingerprints, physical attempt links and
read-only SQLite integrity. The new audit understands Windows relative artifact
references without changing the stored corpus.

All control values reproduce: 727 news; 115 profiles; 424 Events; 253 extraction
failures; 50 insufficient-data sources; 294 economic/2 accepted pairs; 4,443
Discovery pairs over 113 distinct Events. Discovery is recomputed from the actual
inputs. Economic counts are replayed from the saved 48,760-row decision matrix.
The baseline accepts 1,470 pairs in that matrix; economic/2 returns 12,639 thematic,
35,827 no_match and 294 conditional decisions. These counts alone do not measure
quality.

All 727 referenced raw response files resolve and match their recorded content
hashes. The profile byte hash differs from the historical Windows report only
because the tracked checkout uses LF: converting its 115 lines to CRLF **in memory**
exactly reproduces the historical SHA256
`486072c16e74caeace0dc304f953cec30e099d61a30faa584770a0374107a792`.
The current LF hash is
`7595997b243e63981e6f609cb9f2d9f533ac0ad1c0d51a4655c646b3ef2cb546`.
All 60 cached profile fingerprints also match current parsed profiles. This is
line-ending normalization, not a changed company feature. No profile was rewritten.

## Paid evidence already present

The local archive is ahead of the older Git continuation report. It contains
**60** successful continuation physical attempts: 48 development attempts
1523–1570 and 12 holdout attempts 1571–1582. All have exactly matching saved
reservation/result records, one corresponding cache trace and matching ledger
identity/status. There are no missing continuation results or continuation
unknown_spent entries. All 60 report finish_reason=stop and omit max_tokens.

The 48 development calls are 24 low plus 24 high, including the four high smoke
calls later reused from cache. Their paired saved requests differ only in the
reasoning setting. Low has 16 valid decisions, high 18; both raw outputs contain
six supported_conditional decisions and their accepted economic partition is the
same. Validation blocks those six under the old validator. Five employer/MROT
cases are diagnosed ordinary-condition false blocks (P04/P06/P10/P18/P22); P08
lacks a substantive policy premise and must remain blocked. The old reviewed
artifacts remain separate AI-assisted overlays, not replacements for raw data.

The shared ledger has 1,582 attempts in total and passes SQLite integrity_check.
Three earlier records (197, 773, 945) remain unknown_spent and must not be retried
automatically. The other statuses are 1,555 ok, 21 invalid_response, two timeout,
one http_error. These are physical research attempts across prior work, not
1,582 continuation calls. This restoration/evaluation workstream adds **zero**
paid attempts. This is the pre-Analyst snapshot; the separately authorized
ML044 Analyst experiment and final ledger state are reported in
`analyst-results.json`, `final-preservation.json` and `../../ML044_REPORT.md`.

Development usage is 248,273 tokens and reported cost 5.8508055245211; holdout
usage is 56,999 tokens and reported cost 1.4078087262954. Cost units/currency are
undisclosed; these numbers must not be described as RUB/USD or a verified current
balance. Old shared budget observations are historical and can include other users.
No current balance check was made by this offline evaluation workstream.
The later Analyst experiment separately records fresh Gateway observations.

## Actual frozen holdout

The saved holdout manifest is complete. Its 12 selected pair IDs match the frozen
selection, and its freeze matches the continuation freeze. Saved prompt/schema
hashes match the original files. This establishes traceable pre-dispatch artifacts,
not independent human labeling or proof of absence of earlier model exposure.
The frozen titles were already inspected for stratification and all outputs have
now been observed. Validator-v2 replay is a **post-hoc development diagnostic**.

The raw holdout contains six thematic_needs_evidence and six no_match decisions,
with **zero supported candidates**. The original validator accepts four thematic
and six no_match outputs; two remain verification_unavailable:

- `U_34911:vedomosti_economics_978db84a88c9`: the model emitted news ID
  `978db84c9` instead of `978db84a88c9`, corrupting identity and evidence IDs.
- `U_111822:vedomosti_economics_2f842b1eeaa6`: an evidence ref uses the source prefix
  `vedomostii_economics` instead of `vedomosti_economics`.

These are real reference errors. No fuzzy identity repair, silent acceptance or
paid rerun was performed. They are technical absence, not evidence of irrelevance.

Six source families are represented (fish substitution, agro-exporter carrier tax,
school budget proposal, yuan/ruble move, EU car sales and critical-infrastructure
loan relief). The absence of supported output is a legitimate negative result.
It does not prove that none of these companies can ever be affected.

## Economic examination of real holdout outputs

| Pair | Original result | Evidence boundary / remaining problem |
|---|---|---|
| U_102920 / lenta_economics_44ad8aeab2bc | thematic | OKVED mentions fish wholesale. Actual whole-fish versus prepared-fish assortment and customer procurement response are missing. Peru/Chile/Denmark FTS entries do not prove fish imports. The raw narrative calls these countries “consistent with fish import”; this is an unsourced suggestion, retained only as research text, not a verified fact. |
| U_111822 / lenta_economics_44ad8aeab2bc | no_match | Building construction does not establish fish-market exposure. Product flags or absent FTS records do not prove the absence of every indirect relationship. |
| U_34911 / vedomosti_economics_978db84a88c9 | unavailable, raw thematic | Grain wholesale and FTS countries do not prove exporter status or a foreign agricultural-carrier contract. Rostov as a “major grain-export region” is extra model narrative, not company evidence. Literal IDs are corrupted. |
| U_111822 / vedomosti_economics_2f842b1eeaa6 | unavailable, raw thematic | School budget is proposed. Building OKVED does not establish school tenders, qualifications or actual contracts. Literal source ref is corrupted. |
| U_20244 / prime_c296ae16c87e | thematic | China in FTS does not establish yuan settlement, transaction direction, balances or contractual pricing. |
| U_44245 / prime_724b17866430 | no_match | Moscow car retail plus Poland FTS does not establish EU retail revenue or EU-demand transmission. |
| U_150736 / prime_724b17866430 | no_match | General packaging production does not establish EU automotive customers or contracts. |
| U_19717 / cbr_press_a7804e384dbe | thematic | Observed loan/leasing flags do not establish critical-infrastructure designation, qualifying protection project or targeted borrowing. Banks' capital treatment does not guarantee cheaper terms. |
| U_111822 / cbr_press_a7804e384dbe | thematic | Generic construction does not establish a protection-project contract or qualifying loan. The hypothesized contractor path remains explicitly unverified. |

The three showcase companies still have no supported semantic output from these
saved development/holdout inputs. U_27148 has one development thematic diesel pair;
U_19717 has one development thematic Turkey-rate pair and one holdout thematic
critical-infrastructure pair; U_111822 has one development no_match oil-demand pair
and four holdout pairs (two no_match, one thematic, one unavailable).
Economic/2 has three employer/MROT cards each for U_27148 and U_19717, and zero for
U_111822. Three announcements about MROT are one economic topic. Roles cannot turn
these missing principal exposures into evidence or create new acceptance.

## Targeted enrichment decision

505 of 727 source snapshots have no lead; the other 222 have a saved lead, not a
full article. All corpus leads match the immutable snapshot. This is a major
input limitation distinct from validator quality. Existing parser full text is a
future separate input version; it cannot be spliced into a frozen cache identity.

The current local Go parser CSV was checked read-only: 224 rows and **zero exact
URL matches** against the 727-source frozen snapshot. It therefore cannot supply
verified full-text additions to these cases. No body was inferred from a URL,
category, domain or another similarly titled article. No enriched event/profile
version was fabricated.

Priority for a subsequent explicitly versioned enrichment:

1. P08 `U_3263:cbr_events_215d3dba6fb0`: retrieve the actual discussion summary and
   retain exact passages, publication time and source hash. A substantive policy
   signal must be observed before considering any contract-rate channel.
2. FX pair U_20244: company-confirmed settlement currency, transaction direction
   and contractual pricing. Foreign counterparty country alone is insufficient.
3. Fish U_102920: actual traded product groups and customer demand evidence.
4. Agro U_34911: confirmed export direction and foreign-carrier contracts; missing
   actor role cannot be filled by FTS geography.
5. School U_111822: public-procurement participation and relevant project/region
   evidence; proposal/enactment remains separate from exposure.
6. Critical infrastructure U_19717: qualifying asset/project status and loan
   purpose. Loan flags alone are not an eligibility document.
7. MROT cases: enactment and affected pay bands remain realization conditions;
   their absence does not erase already observed employer principal exposure.

Source fetches and company evidence collection were not performed in this offline
stage. No Alfa-Bank analytical position or forecast is present in these inputs;
none may be attributed to the bank. A real article fetch would create an append-only
source-context version with URL, retrieval time, content hash and exact quotes,
followed by an explicitly separate non-frozen evaluation.

## Frozen validator-v2 post-hoc holdout replay

After validator-v2 was frozen, `replay_holdout_v2.py` replayed these same 12
immutable responses. All decisions are unchanged: four thematic, six no_match and
two verification_unavailable. No pair becomes supported. Both literal ID failures
remain blocked. Exact validator/registry fingerprints and full separate overlays
are recorded in `holdout-posthoc-v2.json`. This supports regression stability on
these observed examples; it does not make the replay an unseen evaluation.
