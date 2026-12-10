"""The baseline arms (SPEC, "Arms"): what context each one gives the model.

Every arm returns its own context only; the shared answer instruction and the question are added by
relatepack.answer.prompt_for, identically for every arm.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

import relate

from relatepack.baselines.chunks import chunk_text
from relatepack.baselines.embed import QUERY, embed
from relatepack.compiler import expand, match_anchors, profile_for_store
from relatepack.intent import default_profile
from relatepack.search import HybridSearch
from relatepack.tokens import count_tokens

TOP_K = 8  # arms A, B and D
NEIGHBOURS = 20  # arm D: links shown per retrieved node, nearest by (type, id)


@dataclass(frozen=True)
class Context:
    text: str
    node_ids: tuple[str, ...]  # the nodes the context came from, in order
    notes: tuple[str, ...] = field(default=())


@dataclass
class Sources:
    """What the arms read: the dataset's store, the chunk index, and a query embedder."""

    store: relate.Connection
    chunks: relate.Connection | None
    embedder: Callable[[str], list[float]] = field(default=lambda text: embed([QUERY + text])[0])


def _numbered(rows: Iterable[Mapping[str, object]]) -> Context:
    rows = list(rows)
    text = "\n\n".join(f"[{i}] {row['text']}" for i, row in enumerate(rows, 1))
    return Context(f"Context:\n{text}", tuple(str(row["id"]) for row in rows))


def _vector_rows(sources: Sources, question: str, k: int) -> list[Mapping[str, object]]:
    return sources.chunks.execute(
        "MATCH (c:Chunk) SEARCH c IN (VECTOR INDEX chunk_vec FOR $v LIMIT $k) SCORE AS score "
        "RETURN c.id AS id, c.text AS text, score ORDER BY score DESC, id LIMIT $k",
        {"v": sources.embedder(question), "k": k},
    ).fetchall()


def vector_top_k(sources: Sources, question: str) -> Context:
    """Arm A: the TOP_K chunks nearest to the question."""
    return _numbered(_vector_rows(sources, question, TOP_K))


def hybrid_top_k(sources: Sources, question: str, *, budget: int | None = None) -> Context:
    """Arm B: Relate's own hybrid search, full text and vector fused by weighted reciprocal rank.

    With a budget (the budget curve, SPEC "Outputs"), whole chunks are kept in rank order while the
    context fits, from up to 4 * TOP_K hits, so B is compared with G and C at the same size."""
    search = HybridSearch(sources.chunks, sources.embedder)
    if budget is None:
        return _numbered(search.top(question, TOP_K))
    kept: list[dict[str, object]] = []
    for row in search.top(question, 4 * TOP_K):
        if count_tokens(_numbered([*kept, row]).text) > budget:
            break
        kept.append(row)
    return _numbered(kept)


def _node_lines(db: relate.Connection, ids: list[str]) -> dict[str, str]:
    rows = db.execute(
        "MATCH (n:Entity) WHERE n.id IN $ids "
        "RETURN n.id AS id, labels(n) AS labels, properties(n) AS props ORDER BY id",
        {"ids": ids},
    ).fetchall()
    return {
        r["id"]: chunk_text(r["id"], r["labels"], dict(r["props"])).replace("\n", "; ")
        for r in rows
    }


def _links(db: relate.Connection, ids: list[str], limit: int | None) -> list[tuple[str, str, str]]:
    rows = db.execute(
        "MATCH (u:Entity)-[r]-(v:Entity) WHERE u.id IN $ids "
        "RETURN u.id AS u, startNode(r).id AS src, type(r) AS rel, endNode(r).id AS dst "
        "ORDER BY u, rel, src, dst",
        {"ids": ids},
    ).fetchall()
    seen, per_node, links = set(), {}, []
    for r in rows:
        key = (r["src"], r["rel"], r["dst"])
        if key in seen or (limit is not None and per_node.get(r["u"], 0) >= limit):
            continue
        seen.add(key)
        per_node[r["u"]] = per_node.get(r["u"], 0) + 1
        links.append(key)
    return sorted(links)


def two_hop_dump(sources: Sources, question: str, *, budget: int) -> Context:
    """Arm C: every node and link within two hops of the question's anchors, nearest first, cut at
    the same token budget as RelatePack. Anchors come from RelatePack's own resolver."""
    profile, _ = profile_for_store(sources.store, default_profile())
    search = HybridSearch(sources.chunks, sources.embedder) if sources.chunks else None
    matches, _ = match_anchors(sources.store, question, profile, search)
    anchors = sorted(m.id for m in matches)
    if not anchors:
        return Context("Context:\n", (), ("no anchor in the question",))
    hops: dict[str, int] = {}
    for anchor in anchors:
        for node_id, distance in expand(sources.store, anchor, 2).items():
            hops[node_id] = min(distance, hops.get(node_id, distance))
    order = sorted(hops, key=lambda i: (hops[i], i))
    lines_by_id = _node_lines(sources.store, order)
    links = _links(sources.store, order, None)
    placed, lines, used, kept = set(), ["Context:"], count_tokens("Context:\n"), []
    for node_id in order:
        new = [lines_by_id[node_id]]
        placed.add(node_id)
        new += [f"{s} {r} {d}" for s, r, d in links if node_id in (s, d) and {s, d} <= placed]
        cost = count_tokens("\n".join(new) + "\n")
        if used + cost > budget:
            break
        lines += new
        used += cost
        kept.append(node_id)
    return Context("\n".join(lines), tuple(kept))


def vector_plus_one_hop(sources: Sources, question: str) -> Context:
    """Arm D: arm A's chunks, then the links of each retrieved node (up to NEIGHBOURS each)."""
    rows = _vector_rows(sources, question, TOP_K)
    base = _numbered(rows)
    ids = [str(r["id"]) for r in rows]
    links = _links(sources.store, ids, NEIGHBOURS)
    text = base.text + "\n\nLinked facts:\n" + "\n".join(f"{s} {r} {d}" for s, r, d in links)
    return Context(text, base.node_ids)


def full_context(sources: Sources, question: str) -> Context:
    """Arm E: every chunk of the dataset (D1 only)."""
    rows = sources.chunks.execute(
        "MATCH (c:Chunk) RETURN c.id AS id, c.text AS text ORDER BY id"
    ).fetchall()
    return _numbered(rows)
