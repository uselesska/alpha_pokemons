# ML-04.4 Standards / Ponytail review

What this change does: Adds explicit experimental decision layers, role-aware
presentation, portable restored paths and a bounded three-case Analyst experiment.
It reuses existing evidence, Analyst, Gate and Critic components.

Reviewed by the separate Validator agent: other agents' personalized feed,
Inspector, portability, restoration audit, experiment adapter and engine settings
changes, including their callers/tests. **The reviewer's own validator-v2 code is
excluded from independent review.** Assumed load: sequential local research and a
single three-case experiment, not concurrent runs of that same experiment across
machines. This is code review, not independent human economic labeling.

## Findings and disposition

1. Saved v1/reviewed layers lacked complete trace identity checks. Fixed: all
   layers verify identity/context/raw fingerprints; reviewed overlays bind to
   exact cache key and pair. Regression mutations cover all four layers.
2. Intact traces could be assigned to another saved pair/company/news/category.
   Fixed: feed composition checks those assignments before creating supported
   cards; four regressions reject mismatches.
3. Asynchronous UI responses could replace the current feed with stale cards.
   Fixed: request sequence and selected run/role/layer checks; a Node regression
   deliberately returns requests in reverse order.
4. Experiment resume could replace budget observations or select another pair.
   Fixed for the sequential experiment: prior history/reset epoch is restored;
   each company freezes its exact cache/context/role/validator/registry identity.
   Original three calls are explicitly marked retrospectively frozen, without
   pretending a pre-dispatch manifest existed. Resume refuses changed inputs.
5. Displayed final drafts/Critic decisions were not tied to original responses.
   Fixed: responses must parse to the displayed fields, actual requests must
   match context/draft/model/settings, Gate is recomputed, Critic must accept.
   Blocked attempts expose findings only, without accepted draft prose. Six
   tampering regressions and a settings round-trip cover these boundaries.

Actual three saved requests inspected: GLM `high`, omitted `max_tokens`, successful
transport finishes; all three drafts are **blocked by Gate**, each with three
findings and no Critic dispatch. The accepted attachment test is explicitly
synthetic; it does not prove a successful real business insight. Existing engine
defaults remain unchanged; explicit settings reach actual and saved requests.

Verification: **44 focused tests passed**, including delayed UI response ordering.
One local HTTP test was excluded here because sandbox socket binding is denied;
root runs the broader permitted suite. No reviewer model/network calls occurred.

Verdict: Ship as explicitly labeled experimental research. No remaining blocking
finding in this reviewed scope. UI trust is code/contract-tested; this reviewer
has not performed a full visual browser acceptance test. Real accepted Insight
quality remains unverified. Validator recovery remains a narrow development-derived
MROT rule with exact reviewed wording; its regression gains do not establish
independent precision, general coverage, or production readiness.
