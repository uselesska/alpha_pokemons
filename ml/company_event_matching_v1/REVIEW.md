# ML-04.2 review record

Base: `9b80912`; scope: ML-only changes on `ml-04-2-matching-quality`.

Independent static Spec and Standards/Ponytail reviews were requested from separate agents. Their first attempts failed on the service usage limit; subsequent attempts completed. They did not run tests, make paid calls or edit files. Their conclusions are code reviews, not human economic labels.

| Review | Finding | Resolution |
|---|---|---|
| Spec | Bare CB / Central Bank or a mention of Russia could admit an unknown foreign rate jurisdiction. | Require quoted Bank of Russia / Central Bank of Russia / CB RF. Kazakhstan, Russia+Kazakhstan and bare Central Bank boundary regressions reject; an explicitly domestic constructed fixture accepts. Real ambiguous forecasts remain thematic; no invented jurisdiction enrichment. |
| Spec | Conditional unknowns were absent from Analyst context. | Append validated candidate missing_conditions to Context.data_gaps and pass the conditional bridge in hypotheses. Real MROT regression checks preservation through upgrade_context and relevant_context. |
| Spec follow-up | Both findings closed; no new concrete defect found. | The absence of real accepted key_rate in the frozen corpus is explicitly reported as a data limitation. |
| Standards / Ponytail | No confirmed finding. Baseline/version signatures, paid applicability gate, strict candidate recomputation, cache metadata and packet separation inspected. | No dependencies or broad classifier introduced. Reviewers fill independent copies of the blinded packet; regenerating canonical unreviewed output does not represent human annotations. |

Implementer validation: 206 affected-pipeline pytest cases plus 7 standalone company-profile tests; Ruff check/format; Node syntax; git diff checks. Full saved-corpus replay for both versions covers 424 Events × 115 profiles; HTTP send is forbidden during replay, observed outbound calls=0. All 3,965 backup-manifest file hashes and the SQLite table contents agree with the preserved ML-04.1 copy. Details: `ml042/replay-verification.json`.

Historical Analyst replay/gate orchestration tests explicitly isolate the new applicability gate using a test fixture. Separate unmocked regressions enforce rejection of weak historical pairs and allow a constructed explicitly domestic positive through cached metadata validation. No synthetic fixture is described as a real corpus positive or independent human gold.

Browser smoke: full saved baseline and economic/2 traces, U_111822 6→0 cards, 48,760 pairs, all 424 company Events via 150-row pages, 115 company decisions of one US-labour Event, rejection reason/no Analyst action, positive conditional evidence and CSV provenance, loaded-version label. The final Economic trace reports 294 accepted pairs. Screenshots are local under `ml/.scratch/ml042/`.

Not validated: independent human applicability labels, population precision/recall, live Analyst behavior on these new conditional pairs. No live calls were authorized or needed for this stage. Exact employee-contract jurisdiction and wage exposure remain unknown, so MROT pairs are conditional review candidates only.
