# ML workspace

Change files only inside `ml/`. Read team services, contracts and datasets without modifying them. Preserve `company_profiles_v1/results/`.

For News → Events work, read `news_events_v1/docs/CONTEXT.md`, `current-state.md` and `handoff.md` first. Implementation is gated on the user's specification approval. Record decisions and evidence locally; do not label self-review independent.

Keep live LLM calls off by default. Never store secrets. Do not push, open PRs or merge without explicit authorization. Keep temporary output in an ignored directory inside `ml/`.

Use descriptive Git branch names such as `ml-03-2-quality-evaluation`; new branch names must never contain `codex`.

For ML-03.2 quality research, use the shared persistent ledger in `ml/.scratch/ml-quality-research/ledger.sqlite3` of the primary checkout (also across worktrees). Total authorization: 100 physical requests across all run IDs: smoke 8, Analyst 32, Critic 32, reserve 28. Reserve each attempt before dispatch; uncertain outcomes remain spent. Verify pricing and remaining shared organizer budget (500 RUB/day) before live dispatch; stop if monetary control is unavailable. Run sequential small batches and review each before continuing. This authorization does not reset earlier research ledgers or authorize unrelated workloads.

On 2026-10-23 the user explicitly approved an exception of at most two requests to `https://changellenge.up.railway.app/v1/chat/completions`, model `google/gemma-4-26b-a4b-it`, despite unknown price/shared balance: only snapshot quotes, anonymous company ID, matched features and role; no people, full profiles or bank datasets. The persistent ledger limits this exception across runs; it is not verified monetary control. See `business_analysis_v1/RESEARCH.md` for outcomes before resuming.
