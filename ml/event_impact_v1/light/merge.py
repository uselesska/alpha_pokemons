"""Conservative exact-mechanism merge; never mutates the stage-1 artifact."""

import re

from ..contracts import fingerprint
from .contracts import CombinedResult


def normalize(value):
    return re.sub(r"\s+", " ", value).strip()


def mechanism_key(hypothesis):
    # Never merge by channel alone: conditions, direction, chain and target all matter.
    return fingerprint(
        [
            hypothesis.event_id,
            hypothesis.event_version,
            hypothesis.channel,
            hypothesis.event_modality,
            hypothesis.trigger_direction,
            [normalize(x) for x in hypothesis.causal_chain],
            sorted(normalize(x) for x in hypothesis.target_features),
            sorted(
                (normalize(x.code), normalize(x.description))
                for x in hypothesis.applicability_conditions
            ),
            sorted(
                (normalize(x.code), normalize(x.description))
                for x in hypothesis.realization_conditions
            ),
            sorted(normalize(x) for x in hypothesis.possible_exclusions),
        ]
    )


def combine(rules, light):
    if (rules.event_id, rules.event_version, rules.input_fingerprint) != (
        light.event_id,
        light.event_version,
        light.input_fingerprint,
    ):
        raise ValueError("stage_inputs_do_not_match")
    if any(
        (h.event_id, h.event_version) != (rules.event_id, rules.event_version)
        for h in [*rules.hypotheses, *light.hypotheses]
    ):
        raise ValueError("hypothesis_event_mismatch")
    if rules.status == "needs_review":
        light_hypotheses = []
        warnings = ["upstream_rule_integrity_review_blocks_combined_hypotheses"]
    else:
        light_hypotheses = (
            light.hypotheses if light.status in {"complete", "partial"} else []
        )
        warnings = []
    grouped = {}
    removed = 0
    for candidate in [*rules.hypotheses, *light_hypotheses]:
        key = mechanism_key(candidate)
        if key not in grouped:
            grouped[key] = candidate.model_copy(deep=True)
            continue
        removed += 1
        current = grouped[key]
        provenance = {
            fingerprint(p.model_dump()): p
            for p in [*current.provenance, *candidate.provenance]
        }
        current.provenance = [provenance[k] for k in sorted(provenance)]
        kinds = {p.kind for p in current.provenance}
        if kinds == {"rule", "model"}:
            current.origin = "both"
            current.mechanism_basis = "mixed_candidate"
        evidence = {e.ref_id: e for e in [*current.evidence, *candidate.evidence]}
        current.evidence = [evidence[k] for k in sorted(evidence)]
        current.information_gaps = sorted(
            set(current.information_gaps + candidate.information_gaps)
        )
    if light.status not in {"complete", "partial"}:
        warnings.append("light_" + light.status)
    if light.execution_mode == "fixture_replay":
        warnings.append("authored_replay_not_live_model_quality")
    coverage = (
        "rules_and_light"
        if light.status == "complete"
        else "rules_and_partial_light"
        if light.status == "partial"
        else "rules_only"
    )
    if rules.status == "needs_review":
        coverage = "rules_only"
    data = {
        "event_id": rules.event_id,
        "event_version": rules.event_version,
        "input_fingerprint": rules.input_fingerprint,
        "rules_artifact_id": rules.artifact_id,
        "light_artifact_id": light.artifact_id,
        "light_status": light.status,
        "execution_mode": light.execution_mode,
        "coverage": coverage,
        "hypotheses": [grouped[key].model_dump() for key in sorted(grouped)],
        "duplicate_proposals_removed": removed,
        "warnings": warnings,
    }
    return CombinedResult(
        artifact_id=fingerprint(["impact-discovery-combined/1", data]), **data
    )
