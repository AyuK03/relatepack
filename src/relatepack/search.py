"""Relate's hybrid search over a dataset's chunk index: vector and full-text, fused by weighted
reciprocal rank (WRRF). Baseline B and RelatePack's anchor step use this one query (D-048, D-050)."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import relate

from relatepack.baselines.embed import QUERY, embed
from relatepack.compiler import STOP_WORDS

SOURCE_K = 32  # candidates from each source before fusion
RRF_CONSTANT = 60


def search_words(question: str) -> str:
    """The question as plain words, which is all Relate's full-text search accepts (probe 12)."""
    words = re.findall(r"[a-z0-9]+", question.lower())
    return " ".join(dict.fromkeys(w for w in words if w not in STOP_WORDS))


@dataclass
class HybridSearch:
    """A chunk index opened with the hybrid-search preview, and a query embedder."""

    chunks: relate.Connection
    embedder: Callable[[str], list[float]] = field(default=lambda text: embed([QUERY + text])[0])

    def top(self, question: str, k: int) -> list[dict[str, Any]]:
        """The k best chunks for the question: id, text and fused score, best first."""
        words = search_words(question)
        vector = self.embedder(question)
        if not words:
            query = (
                "MATCH (c:Chunk) SEARCH c IN (VECTOR INDEX chunk_vec FOR $v LIMIT $k) SCORE AS score "
                "RETURN c.id AS id, c.text AS text, score ORDER BY score DESC, id LIMIT $k"
            )
            return [dict(r) for r in self.chunks.execute(query, {"v": vector, "k": k}).fetchall()]
        rows = self.chunks.execute(
            "MATCH (c:Chunk) SEARCH c IN (COMBINE ("
            "VECTOR INDEX chunk_vec FOR $v LIMIT $n WEIGHT 0.5, "
            "FULLTEXT INDEX chunk_text FOR $t LIMIT $n WEIGHT 0.5"
            f") USING WRRF WITH CONSTANT {RRF_CONSTANT:d} LIMIT $k) SCORE AS score "
            "RETURN c.id AS id, c.text AS text, score ORDER BY score DESC, id LIMIT $k",
            {"v": vector, "t": words, "n": SOURCE_K, "k": k},
        ).fetchall()
        return [dict(r) for r in rows]
