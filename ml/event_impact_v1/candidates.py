"""Company candidates from bound sector exposures, compared with main's shortlist.

main's `discover` selects companies by keywords in the article plus product flags,
workforce and FTS countries. It never reads counterparty sectors, and its activity
families are regular expressions over the activity name (53 of 115 profiles match
none). Here a candidate exists only when `exposure.bind` finds an observed link to a
sector the mechanism names. The result says, per pair, whether main already had the
company on its shortlist, so additions and enrichments are counted separately.
"""

from ml.fulltext_recommendations import discover, features

from .contracts import Hypothesis
from .exposure import bind


def expand(event_id, news, hypotheses, profiles, **thresholds):
    """Rows for every company bound to at least one hypothesis of this event."""
    rows = []
    for profile in profiles:
        observed = features(profile)
        links = []
        for raw in hypotheses:
            h = Hypothesis.model_validate(
                raw.model_dump() if isinstance(raw, Hypothesis) else raw
            )
            if h.event_id != event_id or not h.affected_sectors:
                continue
            for link in bind(
                [s.model_dump() for s in h.affected_sectors],
                profile,
                observed_features=observed,
                **thresholds,
            ):
                links.append(
                    {
                        "hypothesis_id": h.hypothesis_id,
                        "okved": link["okved"],
                        "link": link["link"],
                        "granularity": link["granularity"],
                        "share_of_all": link["share_of_all"],
                        "feature_id": link["feature"]["id"],
                    }
                )
        if not links:
            continue
        main = discover(profile, news, version="fulltext-discovery/2")
        rows.append(
            {
                "event_id": event_id,
                "company_id": profile["company_id"],
                "main_reasons": main,
                "kind": "enrichment" if main else "addition",
                "links": links,
            }
        )
    return rows


def summary(rows):
    pairs = {(r["event_id"], r["company_id"]) for r in rows}
    links = [link for r in rows for link in r["links"]]
    return {
        "bound_pairs": len(pairs),
        "additions_not_in_main_shortlist": sum(r["kind"] == "addition" for r in rows),
        "enrichments_of_main_shortlist": sum(r["kind"] == "enrichment" for r in rows),
        "links_by_kind": {
            kind: sum(link["link"] == kind for link in links)
            for kind in ("own_activity", "customers", "suppliers")
        },
        "quality_verified": False,
        "note": "A bound pair is a candidate for Semantic, not an accepted or relevant pair.",
    }
