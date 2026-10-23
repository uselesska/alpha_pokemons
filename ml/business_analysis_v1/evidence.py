"""Explicit v1 -> v2 context migration and checked publication excerpts."""

import hashlib

from .contracts import ContextV2, Evidence, Gap


def upgrade_context(context):
    gaps = [
        Gap(
            id="source_limitations",
            explanation="Source excerpts do not establish all event details or future outcomes.",
        )
    ]
    if not context.bank_position:
        gaps.append(
            Gap(
                id="bank_analysis",
                explanation="No bank analytical material is available.",
            )
        )
    if not context.company_features:
        gaps.append(
            Gap(
                id="business_exposure",
                explanation="No supported company exposure link is available.",
            )
        )
    else:
        gaps.append(
            Gap(
                id="exposure_size",
                explanation="Feature flags do not establish company exposure magnitude or sensitivity.",
            )
        )
    if any(
        any(p in f.id for p in ("LOA", "LEA", "FACTORING"))
        for f in context.company_features
    ):
        gaps.extend(
            Gap(id=gid, explanation=text)
            for gid, text in (
                ("debt_amount", "Outstanding financing balance is unknown."),
                (
                    "contract_rate",
                    "Contractual interest rate and repricing basis are unknown.",
                ),
                ("credit_maturity", "Credit maturity and repricing dates are unknown."),
            )
        )
    gaps.extend(
        Gap(
            id="legacy_" + hashlib.sha256(text.encode()).hexdigest()[:12],
            explanation=text,
        )
        for text in context.data_gaps
    )
    return ContextV2(
        **{**context.model_dump(), "schema_version": "evidence-context/2", "gaps": gaps}
    )


def extend_context(context, news, excerpts):
    """Caller supplies reviewed public page text; only checked quotations leave this boundary."""
    result = upgrade_context(context)
    if news.id != context.news_id:
        raise ValueError("publication news mismatch")
    for index, item in enumerate(excerpts):
        if (
            item["url"] != news.url
            or not item["quote"].strip()
            or item["quote"] not in item["page_text"]
        ):
            raise ValueError("publication excerpt unsupported")
        identifier = f"news:{news.id}:excerpt:{index}"
        if identifier in {e.id for e in result.facts}:
            raise ValueError("duplicate publication evidence ID")
        result.facts.append(
            Evidence(
                id=identifier,
                kind="news",
                text=item["quote"],
                assertion_status=item["assertion_status"],
                source={
                    "url": news.url,
                    "field": "publication_excerpt",
                    "retrieved_at": item["retrieved_at"],
                    "page_sha256": hashlib.sha256(
                        item["page_text"].encode()
                    ).hexdigest(),
                    "locator": item["locator"],
                },
            )
        )
    return result
