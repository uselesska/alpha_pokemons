import json

from ml.eval.event_scope_v1 import compare
from ml.event_scope_v1 import discovery


def test_slots_quota_moves_feed_away_from_macro(tmp_path):
    news = [
        (
            "Банк России сохранил ключевую ставку, кредит дорожает",
            "2026-11-01T10:00:00Z",
        ),
        ("ЦБ Турции снизил ключевую ставку", "2026-11-02T10:00:00Z"),
        ("В России повысят МРОТ, работодатели готовятся", "2026-11-03T10:00:00Z"),
        ("Цены на пищевые продукты выросли", "2026-10-01T10:00:00Z"),
    ]
    path = tmp_path / "news.jsonl"
    path.write_text(
        "\n".join(
            json.dumps({"id": f"n_{i:012x}", "title": t, "lead": t, "published_at": d})
            for i, (t, d) in enumerate(news)
        )
    )
    profiles = {
        uid: p
        for uid, p in discovery.portfolio().items()
        if p["raw"]["MAINOKVED_CODE"].startswith("46.3")
    }
    report = compare.slots(path, profiles)
    assert report["legacy"]["macro_share"] > report["v4_text_fallback"]["macro_share"]
    titles = [t for t, _ in report["v4_text_fallback"]["top_news"]]
    assert "ЦБ Турции снизил ключевую ставку" not in titles
