# Regional news baseline

The runner uses frozen news versions and company profiles. Export the regional source records from the benchmark database. Keep gold labels and expected links out of the worker input. The freeze command excludes articles and publication URLs included in the prior input snapshot.

```text
python -m ml.eval.gold_benchmark_v02.real_news.freeze --source REGIONAL_JSONL --prior PRIOR_INPUTS --root RUN_DIR --as-of YYYY-MM-DD --commit GIT_SHA
```

Mount that run directory as `/run-data`, its `inputs` as `/inputs`, and the approved gateway settings file as `/gateway.env`. Run the following in the recommendation worker image with the committed source on the Python path.

```text
python -c "from ml.eval.gold_benchmark_v02.real_news.worker import main; main()"
```

Set `ML_DISCOVERY_LLM_MODE=low_20k` and `ML_SEMANTIC_RULE_RECHECK=1` to match the preceding benchmark. The worker submits requests serially. It records progress, extraction, grouping, Discovery, Semantic, shared cards, role decisions and gateway receipts in the run directory. The completion index contains references to the role bundles. A published view would also need to resolve each `shared_card_id`. These artifacts are benchmark candidates for review.

The shared card uses the canonical event and exact source evidence once. Role cards use only an approved Semantic assessment. A Critic rejection ends the role. Only an explicit, actionable revision keeps the role eligible for a second Analyst call. Every revised draft passes Gate and Critic again. A conditional Semantic link stays conditional.


Regional Discovery uses exact event citations to identify affected operations and goods, then compares them with observed activity codes and, where required, reported trading markets. Scope matches enter review with explicit missing evidence. Generic references to a sector, company registration or a banking product do not prove the route, contract, sales channel or scale of impact. The original Discovery configuration stays available for evaluation.

For offline comparisons count both unique publication–company pairs and event–company requests. A publication can contain multiple events. The regional reference labels mark candidates for review, so unlabelled pairs do not count as known false positives.

## Applicability checks

This evaluation path produces tasks for reviewing uncertain applicability. The model selects a task type and exact evidence anchors. The server renders every condition and action using fixed language. The check is useful where the observed company activity already matches the affected role or product class and the remaining uncertainty is verifiable.

The contract requires the exact source version and quote coordinates. The only observed company field passed to the model is the cited company activity. Registered geography and lists of trading countries cannot prove operating routes, imports or exports. Evidence and activity are returned separately from the rendered condition and action. The prototype deliberately defers location-bound checks because these profiles contain no operating geography.

The exact rules can prepare a check without a model call for an official drug lot withdrawal addressed to pharmaceutical wholesalers or an effective national food-service rule addressed to restaurant operators. The source must provide the matching directive as a literal quote, and the profile must contain the matching primary activity. The rendered check asks the company to verify its own inventory or operating practices.

The private comparison uses 18 previously reviewed cases plus 12 additional cases drawn from other regional publications in the same frozen benchmark. The additional reference labels are authored for this test. They measure whether a company should receive an applicability check. They do not prove actual company exposure or estimate feed-wide precision.

## Frozen zero-card replay

Run `python -m ml.eval.gold_benchmark_v02.real_news.replay_zero_priority` inside the Linux worker image. Mount the original regional run at `/regional` and the archived 94-publication run at `/baseline94`, both read-only. Mount a separate writable result directory at `/run-data`. The replay checks the version fingerprints, saved-card exclusions and profile equality before evaluation. It expects exactly 205 eligible publications.

The default run uses only saved responses. An authorized live run uses a separate result directory, the approved gateway settings at `/gateway.env` and the `--paid` option. Use `--retry-invalid` on a copy of the paid run directory to retry failed extraction while retaining receipts and completed reviews. The replay writes per-publication outcomes, exact checks, progress and a completion summary. It prepares applicability checks for evaluation.

See the [experiment report](../../reports/2026-11-26-radar-recall/REPORT.md) for the frozen selection, experiment results and interpretation limits.
