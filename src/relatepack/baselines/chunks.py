"""The baselines' text chunks: one per node of the store, holding the node's own properties.

A chunk carries the same facts as the node RelatePack would cite, without its relationships, so the
baselines and RelatePack read the same data. Fields that only place a node in the source (positions,
lengths, vectors) are left out.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import relate

from relatepack.cypher import plain

SKIP = frozenset(
    {"id", "embedding", "position", "length", "level", "tokens", "md_url", "schema_url", "runnable"}
)


@dataclass(frozen=True)
class Chunk:
    id: str  # the node's id
    text: str


def chunk_text(node_id: str, labels: list[str], props: Mapping[str, Any]) -> str:
    label = next((x for x in labels if x != "Entity"), "Node")
    lines = [f"{label} {node_id}"]
    for key in sorted(props):
        value = plain(props[key])
        if key in SKIP or value is None or value == "" or isinstance(value, dict | list):
            continue
        lines.append(f"{key}: {' '.join(str(value).split())}")
    return "\n".join(lines)


def read_chunks(db: relate.Connection) -> list[Chunk]:
    rows = db.execute(
        "MATCH (n:Entity) RETURN n.id AS id, labels(n) AS labels, properties(n) AS props ORDER BY id"
    ).fetchall()
    return [Chunk(r["id"], chunk_text(r["id"], r["labels"], dict(r["props"]))) for r in rows]
