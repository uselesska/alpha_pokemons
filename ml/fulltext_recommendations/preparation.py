"""Conservative service-block selection; every span retains original offsets."""

import re

from ml.semantic_feed_v1.semantic import fingerprint

VERSION = "fulltext-preparation/1"
LINE = r"\r*\n"
PRIME_NOTICE = re.compile(
    r"\AРегистрация пройдена успешно!"
    + LINE
    + r"Пожалуйста, перейдите по ссылке из письма, отправленного на"
    + LINE
)
PRIME_CARD = re.compile(
    r"(?m)^ПРАЙМ"
    + LINE
    + r"1"
    + LINE
    + r"5"
    + LINE
    + r"4\.7"
    + LINE
    + r"96"
    + LINE
    + r"internet-group@rian\.ru"
    + LINE
    + r"7 495 645-6601"
    + LINE
    + r"ФГУП МИА «Россия сегодня»"
    + LINE
    + r"https://xn--c1acbl2abdlkab1og\.xn--p1ai/awards/"
    + LINE
    + r"192"
    + LINE
    + r"40"
    + LINE
    + r"192"
    + LINE
    + r"40(?:"
    + LINE
    + r"|$)"
)
RBC_PROMO = re.compile(r"(?m)^Оставайтесь на связи с РБК в «Максе»\.(?:\r*\n|$)")


def prepare(news):
    """Return disjoint original-body spans; do not normalize or change the source.

    shortcut: only observed exact service signatures are removed; extend with
    reviewed source examples when another recurring service block is confirmed.
    """
    body = news.body
    rules = []
    if news.source_id == "prime":
        rules = [
            ("prime_registration_notice", PRIME_NOTICE),
            ("prime_publisher_card", PRIME_CARD),
        ]
    elif news.source_id == "rbc":
        rules = [("rbc_social_promo", RBC_PROMO)]
    removed = sorted(
        [
            {"start": match.start(), "end": match.end(), "rule": name}
            for name, pattern in rules
            for match in pattern.finditer(body)
        ],
        key=lambda span: span["start"],
    )
    spans, start = [], 0
    for block in removed:
        if block["start"] < start:
            raise ValueError("overlapping_preparation_rules")
        if block["start"] > start:
            spans.append(
                {
                    "start": start,
                    "end": block["start"],
                    "text": body[start : block["start"]],
                }
            )
        start = block["end"]
    if start < len(body) or not spans:
        spans.append({"start": start, "end": len(body), "text": body[start:]})
    result = {
        "version": VERSION,
        "source_fingerprint": fingerprint(news.model_dump()),
        "spans": spans,
        "removed": removed,
    }
    result["fingerprint"] = fingerprint(result)
    return result
