"""Draw a store, or the area around one node, as a Mermaid diagram that GitHub renders.

uv run relatepack graph --store data/eng_vault.rl --out docs/graph-d1.md
uv run relatepack graph --store data/d2_docs.rl --around reference/cli/query --hops 1
"""

import re

import relate

from relatepack.compiler import expand
from relatepack.cypher import read_graph
from relatepack.graph import Subgraph

MAX_NODES = 150  # a diagram larger than this is unreadable; --around narrows it


def _key(node_id: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", node_id)


def _label(text: str) -> str:
    return str(text).replace('"', "'")[:48]


def mermaid(graph: Subgraph, title: str) -> str:
    """A left-to-right flowchart: one box per node (label and id), one arrow per relationship."""
    lines = [f"# {title}", "", "```mermaid", "flowchart LR"]
    for n in graph.nodes:
        label = next((x for x in n.labels if x != "Entity"), "Node")
        name = n.props.get("name") or n.props.get("title") or ""
        text = _label(f"{label}: {n.id}") + (
            f"<br/>{_label(name)}" if name and name != n.id else ""
        )
        lines.append(f'  {_key(n.id)}["{text}"]')
    for e in graph.edges:
        lines.append(f"  {_key(e.src_id)} -->|{e.rel_type}| {_key(e.dst_id)}")
    lines.append("```")
    return "\n".join(lines) + "\n"


def node_ids(db: relate.Connection, around: str | None, hops: int) -> list[str]:
    if around:
        found = expand(db, around, hops, limit=MAX_NODES)
        if (
            len(found) == 1
            and not db.execute("MATCH (n:Entity {id: $id}) RETURN n.id", {"id": around}).fetchall()
        ):
            raise ValueError(f"no node with id {around!r}")
        return sorted(found)
    rows = db.execute(
        "MATCH (n:Entity) RETURN n.id AS id ORDER BY id LIMIT $k", {"k": MAX_NODES + 1}
    )
    ids = [r["id"] for r in rows.fetchall()]
    if len(ids) > MAX_NODES:
        raise ValueError(
            f"the store has more than {MAX_NODES} nodes; draw part of it with --around"
        )
    return ids


def draw(db: relate.Connection, title: str, around: str | None = None, hops: int = 1) -> str:
    return mermaid(read_graph(db, node_ids(db, around, hops)), title)
