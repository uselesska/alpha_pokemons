"""Поиск по аналитике Альфа-Банка (research_chunks): полнотекстовый, по русской морфологии.

Источник фрагмента — `alfa:<документ>#p<страница>`, как в карточке (agent-event.schema.json, SourceId).
"""

import asyncio
from dataclasses import dataclass

import psycopg

PUBLISHER = "Центр макроэкономического анализа Альфа-Банка"

# Слова вопроса и события через OR (_or_query): находим и частичные совпадения, лучшие — выше по ts_rank.
_QUERY = """
SELECT source_ref, title, published, stale, excerpt, url
FROM (
    SELECT DISTINCT ON (c.source_ref)
        c.source_ref, d.title, d.published, d.stale, left(c.content, 600) AS excerpt, d.url,
        ts_rank(c.tsv, to_tsquery('russian', %(q)s)) AS rank
    FROM research_chunks c
    JOIN research_documents d ON d.id = c.document_id
    WHERE c.tsv @@ to_tsquery('russian', %(q)s) AND NOT (c.source_ref = ANY(%(exclude)s))
    ORDER BY c.source_ref, rank DESC, c.chunk_no
) AS pages
ORDER BY rank DESC, published DESC, source_ref
LIMIT %(limit)s
"""


@dataclass
class ResearchHit:
    source_id: str
    title: str
    published: str
    stale: bool
    excerpt: str
    url: str | None = None

    def as_source(self) -> dict:
        """Дата обзора сохраняет исходную точность."""
        document, _, page = self.source_id.removeprefix("alfa:").partition("#p")
        return {
            "id": self.source_id,
            "type": "alfa",
            "title": self.title,
            "publisher": PUBLISHER,
            "url": self.url,
            "published_at": f"{self.published}T00:00:00Z" if len(self.published) == 10 else None,
            "bank_document": {"id": document, "date": self.published, "page": int(page)},
            "excerpt": self.excerpt,
            "stale": self.stale,
        }


def _or_query(text: str) -> str:
    """Слова текста через OR для to_tsquery; короткие и служебные отбрасываются по длине."""
    words = {w.strip(".,!?:;«»\"'()").lower() for w in text.split()}
    return " | ".join(sorted(w for w in words if len(w) >= 4 and w.isalnum())) or "ставка"


async def search_research(database_url: str, text: str, exclude: list[str], limit: int = 3) -> list[ResearchHit]:
    async with asyncio.timeout(4):
        async with await psycopg.AsyncConnection.connect(database_url, connect_timeout=3) as conn:
            cur = await conn.execute(_QUERY, {"q": _or_query(text), "exclude": exclude, "limit": limit})
            rows = await cur.fetchall()
    return [ResearchHit(*row) for row in rows]
