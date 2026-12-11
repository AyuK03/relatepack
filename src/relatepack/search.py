"""Relate's hybrid search over a dataset's chunk index: vector and full-text, fused by weighted
reciprocal rank (WRRF). Baseline B and RelatePack's anchor step use this one query (D-048, D-050)."""

import re
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import relate

from relatepack.answer import AnswererUnavailable, ollama_host
from relatepack.baselines.embed import QUERY, embed
from relatepack.compiler import STOP_WORDS
from relatepack.datasets import DATASETS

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

    def vector_top(self, question: str, k: int) -> list[dict[str, Any]]:
        """The k chunks nearest the question by vector alone (arms A and D)."""
        rows = self.chunks.execute(
            "MATCH (c:Chunk) SEARCH c IN (VECTOR INDEX chunk_vec FOR $v LIMIT $k) SCORE AS score "
            "RETURN c.id AS id, c.text AS text, score ORDER BY score DESC, id LIMIT $k",
            {"v": self.embedder(question), "k": k},
        ).fetchall()
        return [dict(r) for r in rows]

    def top(self, question: str, k: int) -> list[dict[str, Any]]:
        """The k best chunks for the question: id, text and fused score, best first."""
        words = search_words(question)
        if not words:
            return self.vector_top(question, k)
        vector = self.embedder(question)
        rows = self.chunks.execute(
            "MATCH (c:Chunk) SEARCH c IN (COMBINE ("
            "VECTOR INDEX chunk_vec FOR $v LIMIT $n WEIGHT 0.5, "
            "FULLTEXT INDEX chunk_text FOR $t LIMIT $n WEIGHT 0.5"
            f") USING WRRF WITH CONSTANT {RRF_CONSTANT:d} LIMIT $k) SCORE AS score "
            "RETURN c.id AS id, c.text AS text, score ORDER BY score DESC, id LIMIT $k",
            {"v": vector, "t": words, "n": SOURCE_K, "k": k},
        ).fetchall()
        return [dict(r) for r in rows]


def search_for(store: str, question: str) -> tuple[HybridSearch | None, str | None]:
    """The hybrid search the benchmark's RelatePack uses (D-050, D-052), for the command line and
    the MCP server: available when the store is a known dataset with a built index and Ollama is
    set. The question is embedded only if search is used: an exact name needs no search, and on a
    laptop that keeps one model loaded, embedding would swap the answer model out. Returns the
    search (close its chunks connection when done) or None with the reason."""
    if store == "fixture":
        return None, None
    path = Path(store).resolve()
    dataset = next((d for d in DATASETS.values() if d.store.resolve() == path), None)
    if dataset is None or not dataset.chunk_store.exists():
        return None, None
    host = ollama_host()
    try:
        if host is None:
            raise AnswererUnavailable("OLLAMA_HOST is not set")
        with urllib.request.urlopen(f"{host}/api/version", timeout=2):
            pass  # reachable; no model is loaded by this
    except (OSError, AnswererUnavailable) as error:
        return None, f"anchors by name and full text only (hybrid search needs Ollama: {error})"
    vectors: dict[str, list[float]] = {}

    def embedder(text: str) -> list[float]:
        if text not in vectors:
            vectors[text] = embed([QUERY + text])[0]
        return vectors[text]

    chunks = relate.connect(str(dataset.chunk_store), read_only=True, preview="hybrid-search")
    return HybridSearch(chunks, embedder=embedder), None
