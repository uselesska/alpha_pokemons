"""Bind untrusted impact candidates to the existing Semantic's actual evidence."""

from copy import deepcopy
from datetime import datetime

from .contracts import Hypothesis


def attach(context, hypotheses, *, news_version_id, source_hash, event_version=1):
    result = deepcopy(context)
    research = []
    seen = set()
    for raw in hypotheses:
        h = Hypothesis.model_validate(
            raw.model_dump() if isinstance(raw, Hypothesis) else raw
        )
        if (
            h.event_id != context["event_id"]
            or h.event_version != event_version
            or h.hypothesis_id in seen
        ):
            raise ValueError("impact_event_mismatch_or_duplicate")
        seen.add(h.hypothesis_id)
        fact_ids = set()
        for evidence in h.evidence:
            if (
                evidence.news_version_id != news_version_id
                or evidence.source_input_hash != source_hash
            ):
                raise ValueError("impact_source_version_mismatch")
            if evidence.url != context["source"]["url"]:
                raise ValueError("impact_source_url_mismatch")
            source = context["source"]
            if (
                datetime.fromisoformat(evidence.published_at)
                != datetime.fromisoformat(source["published_at"])
                or evidence.date_guessed != source["date_guessed"]
            ):
                raise ValueError("impact_source_date_mismatch")
            supported = [
                f["id"]
                for f in context["event_facts"]
                if f["field"] == evidence.field
                and f["start"] <= evidence.start
                and evidence.end <= f["end"]
                and f["quote"][evidence.start - f["start"] : evidence.end - f["start"]]
                == evidence.quote
            ]
            if not supported:
                raise ValueError("impact_quote_not_in_semantic_facts")
            fact_ids.update(supported)
        research.append(
            {
                "hypothesis_id": h.hypothesis_id,
                "event_version": h.event_version,
                "status": "untrusted_research_candidate",
                "effect_established": False,
                "event_modality": h.event_modality,
                "channel": h.channel,
                "causal_chain": h.causal_chain,
                "target_features": h.target_features,
                "applicability_conditions": [
                    c.model_dump() for c in h.applicability_conditions
                ],
                "realization_conditions": [
                    c.model_dump() for c in h.realization_conditions
                ],
                "exclusions": h.possible_exclusions,
                "missing_data": h.information_gaps,
                "source_fact_ids": sorted(fact_ids),
            }
        )
    if research:
        result["impact_research"] = research
    return result
