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
