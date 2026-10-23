# Local engineering workflow

G0 discovery evidence is in current-state.md. G1 resolved one-publication annotations and author-labeled/self-reviewed evaluation. User explicitly approved G2 spec.md. Three local dependent implementation tickets were used; implemented standalone slice and offline evidence are recorded in verification.md. Live quality/deployment gates remain open.

Adapted sequence: repository research → Grill with Docs → domain/interface design → specification → risk review → approval → local tickets → TDD/implementation → Spec/Standards/Ponytail review → offline verification → backend handoff → retrospective. No separate AI Logistics source document was supplied; this adapts the sequence in the user request, not a verified copy of that project's workflow.

Use installed skill instructions when their stage begins. to-spec is applied locally: user scope overrides publication to an external tracker. No architecture-rework skill needed; no structural team-code problem established. No separate ADR yet: current choices are small and reversible.

For each implementation increment: inspect current git status; list intended ml paths; write a failing behavioral test where meaningful; implement minimum; run narrow checks; inspect diff; record evidence, review findings and remaining limitations. Only claim PASS for an actually executed check. Keep user work and all company profiles intact. Mark review by the implementing agent self-review; use independent review selectively after there is a reviewable implementation.

Expected dependency chain after approval: reader/baseline + contracts → extractor/evidence/cache/budget → evaluation + adapter/handoff. Split tickets only when the dependency or acceptance differs. No blocked ticket starts early.
