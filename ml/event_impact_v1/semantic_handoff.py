"""Bind untrusted impact candidates to the existing Semantic's actual evidence."""

from copy import deepcopy
from datetime import datetime

from .contracts import Hypothesis
from .exposure import bind


def attach(
    context,
    hypotheses,
    *,
    news_version_id,
    source_hash,
    event_version=1,
    profile=None,
):
    """Attach candidates; with a profile, keep only those bound to observed exposure.

    A hypothesis that names affected sectors reaches Semantic for this company only
    when `exposure.bind` finds an observed link (registered activity or a material
    payment share). The link is added as an explicit company feature, so Semantic
    can cite it as the relevant observed feature, or reject it. Hypotheses without
    affected sectors (formats 1-3) pass unchanged, as before.
    """
    result = deepcopy(context)
    research = []
    seen = set()
    added_features = {}
    unbound = 0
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
        bound = []
        if profile is not None and h.affected_sectors:
            bound = bind(
                [s.model_dump() for s in h.affected_sectors],
                profile,
                observed_features=context["company_features"],
            )
            if not bound:
                unbound += 1
                continue
            for link in bound:
                added_features.setdefault(link["feature"]["id"], link["feature"])
        item = {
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
        if h.affected_sectors:
            item["affected_sectors"] = [s.model_dump() for s in h.affected_sectors]
        if bound:
            item["bound_exposures"] = [
                {
                    key: link[key]
                    for key in (
                        "okved",
                        "effect_on",
                        "direction",
                        "link",
                        "granularity",
                        "share_of_all",
                    )
                }
                | {"feature_id": link["feature"]["id"]}
                for link in bound
            ]
        research.append(item)
    known = {f["id"] for f in result["company_features"]}
    result["company_features"] += [
        f for fid, f in added_features.items() if fid not in known
    ]
    if research:
        result["impact_research"] = research
    if unbound:
        result["impact_research_unbound"] = unbound
    return result
