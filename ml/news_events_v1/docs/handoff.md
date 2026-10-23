# Resume - after NE-05

Read ne05-results.md, ne05-metrics.json and ne05-control-freeze.json. NE-04 used 5 attempts; separate NE-05 used exactly 30 additional dispatches (6+6+8+10). Both budgets exhausted. No further paid requests authorized. No push/PR/merge authorized.

Recommended development candidate is prompts/extract-v3.txt; production extractor still defaults to extract/2. No production-limit, taxonomy, payload-schema or evidence-validation change. Frozen v3 control yields 5/10 accepted annotations, 4/10 accepted-and-correct category and 4/10 modality. Not ready for unattended Back-2 model enrichment; DB integration remains UNVERIFIED.

47 offline tests and Ruff check/format pass. Independent read-only Spec/Standards agents reviewed experiment/scorer without seeing control evidence; primary authored semantic fact review and implemented fixes. Source news, 115 profiles and author labels remain unchanged. Known NE-05 reported usage is 41,425 tokens on 29 responses; one interrupted attempt has unknown token/billing usage. Price/balance unknown.

Fixed experiment storage: ml/.scratch/ne05, ledger attempts.json=30. Do not reset/remove ledger or change storage to bypass the ceiling. The control indices 25..34 have now been evaluated: do not tune on them and claim they remain unseen. Remaining five original control items have not been called. Development checkpoints and response artifacts are ignored local evidence; tracked plan, summary and full request table are in docs.

Next NE-06: offline investigation of exact-quote copying, schema-enforcement/duplicate-key policy, partial/gaps invariant and per-fact attribution/modality. Any further live experiment needs explicit new authorization and fresh evaluation discipline. Backend owns queue/cluster routing, persistence, shared spend coordination and deployment. Do not implement its worker in ML or claim integration without DB checks.
