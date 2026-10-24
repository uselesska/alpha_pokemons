# ML-04.3 review ledger

Spec review by a separate Discovery agent covered semantic/service/Inspector files;
its own Discovery implementation was not independently reviewed by that agent.
Standards/security review by the Semantic agent covered service/Inspector files;
its own semantic implementation was not independently reviewed by that agent.
Root integration review covered callers, persistence, UI consent, original matcher
defaults and cache behavior. These are code reviews, not independent human labels.

Spec findings and disposition:

- Live initially had no metadata-to-pricing connection. Added runner preflight
  reading Gateway discovery, model info and budget; real missing metadata now
  blocks explicitly. The paid pilot, paired benchmark and real semantic feed
  quality remain unfinished, rather than represented by synthetic predictions.
- Existing IDs do not prove an economic bridge. Added inactive-product rejection,
  stricter profile/source identity, unsupported-premise and modality tests.
  All accepted model outputs remain AI-assisted pending review; the UI labels
  its feed as proposed and does not publish/promote a confirmed production card.
  A model can still omit an unsupported premise; that semantic risk is unresolved
  without evidence review. No claim of fully automated semantic correctness.
- P44's “fewer than 15” range includes zero. Corrected diagnostic to thematic
  with missing positive workforce rather than asserting employees exist.
- Successful reservation bounds are conservatively double counted. Retained as
  an explicit safe limit; released-cost reconciliation requires trustworthy
  per-attempt Gateway charges. No fabricated reconciliation was added.

Standards findings and disposition:

- Persist a per-pair `verification_unavailable` result on scheduler failure:
  fixed, with allowlisted failure code and progress; tested pricing refusal.
- History sorted random UUID filenames: fixed chronological `created_at` order.
- Filter applied only to the research list: now applies to proposed feed too.
- Existing loopback Host/Origin policy, explicit Live consent and textContent
  rendering retained. Credentials/provider exception text do not reach UI.

Ponytail/YAGNI review: reuses existing corpus, matcher, profile validator, ledger,
OS writer lock, HTTP server and Inspector. No dependency, vector DB, RAG framework,
new critic cascade or team-service modification. Related topics are displayed
without merging separate publications or claiming economic-event identity.
