# AI-assisted continuation review

Development is complete: 24 identical-input low/high pairs, 48 physical requests
including four high smoke requests reused from cache. This evaluator inspected all
24 actual high responses against their saved original title/lead, Event facts and
company features. The rubric was recorded before inspecting continuation outputs.
Holdout contexts were opened only after root confirmed the prompt/schema/settings
freeze. No prompt, schema, validator or original cache was changed for this review.

Every judgment and overlay here is **AI-assisted, pending review**. None is a human
label or human-approved production card. A separate evaluator agent reviewed the
outputs, but statistical independence from earlier AI diagnostics is not claimed.

## Exact paired development comparison

Every pair matches the entire saved identity/request after removing only
`reasoning_effort`. Both modes send the same model, prompt, schema, context,
temperature and omitted `max_tokens`. All 48 responses report finish reason `stop`;
no response reports truncation by an output limit. Low and high were accepted by
the Gateway; all return reasoning token counts and reasoning content. This is
empirical request/response evidence, not proof of provider-internal implementation.

| Observation | low | high |
|---|---:|---:|
| Physical requests | 24 | 24 |
| Raw no_match | 11 | 8 |
| Raw thematic_needs_evidence | 7 | 10 |
| Raw supported_conditional | 6 | 6 |
| Deterministically validated decisions | 16 | 18 |
| Unavailable after validation | 8 | 6 |
| Prompt tokens | 104,764 | 104,764 |
| Completion tokens | 14,138 | 24,607 |
| Reported reasoning tokens | 1,406 | 7,076 |
| Total tokens | 118,902 | 129,371 |
| Summed response latency, seconds | 234.735 | 378.466 |
| Summed reported usage.cost | 2.6239754328788 | 3.2268300916423 |

Five raw decisions change: P02, P07, P21 and P24 move no_match → thematic; P20
moves thematic → no_match. None changes feed acceptance. Both modes make the same
six conditional acceptances. The high setting uses about five times the reported
reasoning tokens and more completion tokens, latency and reported cost; it does
not demonstrate a better accepted economic partition on this frozen small sample.
Its two extra deterministic valid decisions arise because low P02 and P21 have
literal evidence-reference errors, not because deeper reasoning establishes new
economic bridges. Larger reasoning also leaves event-scope errors and unsupported
generic narratives. No human precision/recall or causal quality improvement follows.

The reported 48-request usage.cost sum is 5.8508055245211 in **undisclosed Gateway
units**. Observed shared spend moves 47.19308526897297 → 53.04389079349406, a delta
5.8508055245210855 over the same reset period. The totals coincide to floating-point
rounding at this observation boundary. Individual immediate balance snapshots can
lag billing. Shared spend could include other users; this numerical match does not
establish exclusive attribution, a monetary currency or a future request price.
Full timestamped observations and unresolved reservation checks are in
`development-summary.json`. All 48 reservation IDs have saved result records.

## Economic errors and false blocking

P04, P06, P10, P18 and P22 are observed Russian employers with an explicit
minimum-wage planning channel. Raw responses preserve forecast/announcement status
and unknown salary distribution. The frozen validator blocks them because
`unsupported_premises` redundantly lists enactment and affected pay levels, even
though those are explicit ordinary realization conditions. These are five
AI-diagnosed technical false blocks, not model economic rejections. Reviewed
overlays keep conditional status, move the ordinary unknowns exclusively into
conditions/missing evidence, and strip invented low-paid roles, sector
labor-intensity, material staff-cost shares and wage-floor-binding assertions.

P08 is different: publication of a rate discussion summary is observed, but its
contents and any substantive policy signal are absent. A leasing flag cannot fill
that event-side evidence gap. Both modes nevertheless propose supported_conditional.
The raw high bridge additionally invents a rate channel to RKO/ZPP servicing costs.
The frozen guard correctly blocks this economic false acceptance proxy; its reviewed
overlay is thematic. Explicit conditions cannot manufacture the principal premise.

Other material review corrections preserve non-acceptance:

- P05 says a view was voiced in Russia, not that it forecasts Russia-specific oil
  prices. High incorrectly supplies that market scope; review removes it.
- P09 never explicitly identifies the central bank in saved title/lead. High
  supplies Bank of Russia identity; review preserves uncertain jurisdiction.
- P21 forecasts aggregate customs receipts, not a tariff-rate rise or a new levy.
  The raw high bridge conflates those events; review separates them and retains
  unresolved import direction and legal subject scope.
- P24 supplies no actual customer structure. Review removes the model's typical
  customer list and retains missing retail-chain relationships.

P01/P03/P11/P15/P17/P19/P23 refusals are supported by missing concrete transmission
or a different subject/jurisdiction. P13 and P16 correctly distinguish fuel/US FTS
and Turkey FTS/product clues from actual heating-diesel or Turkish-rate exposure.
Opinion-related thematic/no_match differences do not change acceptance. Inactive
product flags are lack of observed exposure, not proof that financing is absent.

`adjudications.json` preserves raw decision, original deterministic result/error,
manual assessment and a separate full `reviewed_result`, keyed by cache key. Every
reviewed result passes the unchanged validator. The overlay is a checked research
artifact, not an overwrite of a failed model response or a revised benchmark score.

## Three-company development coverage

Only one development pair is tested for each showcase company: U_111822 with the
oil-demand forecast (no_match), U_27148 with US heating-diesel reserves (thematic),
and U_19717 with Turkey's rate cut (thematic). There are zero supported reviewed
development cards for these three. The five reviewed employer cards concern other
companies and one economic subject, MROT; repeated announcements do not establish
five new themes. A diverse three-company feed must be assessed from the actual
holdout or further explicitly authorized inputs; it cannot be inferred from this
development result or manufactured by weakening the principal-exposure requirement.

Skipped human labeling and production approval; all available review evidence is
AI-assisted and the sample cannot establish general precision/recall.
