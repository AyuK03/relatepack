"""Move graphs between Relate and Python, with one fixed conversion of values."""

import math
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

import relate

from relatepack.graph import Edge, Node, Subgraph

FIXTURE = Path(__file__).with_name("seed.cypher")  # inside the package, so an installed copy has it
ALIAS = "relatepack_alias"  # property that holds a node's citation alias in a verifier store


def quote(name: str) -> str:
    """Quote a label or relationship type, which Cypher cannot take as a parameter here."""
    return "`" + name.replace("`", "``") + "`"


def type_filter(types: Iterable[str] | None) -> str:
    """Return the type part of a relationship pattern; None allows every type."""
    return "" if types is None else ":" + "|".join(quote(t) for t in sorted(types))


def plain(value: Any) -> Any:
    """Return a property as a JSON value. Times become ISO 8601 text, which time_order reads."""
    if value is None or isinstance(value, str | int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return str(value)


def run_script(db: relate.Connection, script: str) -> None:
    """Run a Cypher script. Relate's execute() takes one statement, so each ends in `;` + newline."""
    for statement in re.split(r";[ \t]*(?:\n|$)", script):
        if re.sub(r"//[^\n]*", "", statement).strip():
            db.execute(statement)


def open_fixture(path: Path = FIXTURE) -> relate.Connection:
    """Load the seed graph into its own in-memory store."""
    if not path.is_file():
        raise FileNotFoundError(f"seed fixture not found: {path} (it is only in a source checkout)")
    db = relate.connect(":memory:")
    run_script(db, path.read_text(encoding="utf-8"))
    return db


def to_edge(row: Mapping[str, Any]) -> Edge:
    return Edge(row["src"], row["rel"], row["dst"], plain(dict(row["props"])))


def read_nodes(db: relate.Connection, ids: Iterable[str]) -> list[Node]:
    rows = db.execute(
        "MATCH (n:Entity) WHERE n.id IN $ids "
        "RETURN n.id AS id, labels(n) AS labels, properties(n) AS props ORDER BY id",
        {"ids": sorted(set(ids))},
    ).fetchall()
    return [Node(r["id"], tuple(r["labels"]), plain(dict(r["props"]))) for r in rows]


def read_graph(db: relate.Connection, ids: Iterable[str]) -> Subgraph:
    """Return the nodes with these ids and every relationship among them."""
    ids = sorted(set(ids))
    rows = db.execute(
        "MATCH (u:Entity)-[r]->(v:Entity) WHERE u.id IN $ids AND v.id IN $ids "
        "RETURN u.id AS src, type(r) AS rel, v.id AS dst, properties(r) AS props "
        "ORDER BY src, rel, dst",
        {"ids": ids},
    ).fetchall()
    return Subgraph(read_nodes(db, ids), map(to_edge, rows))


def write_graph(
    db: relate.Connection, graph: Subgraph, aliases: Mapping[str, str] | None = None
) -> None:
    """Write a graph to an empty store, with each node's alias (node id -> alias) if given."""
    db.execute("CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE")
    by_labels: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for node in graph.nodes:
        props = {**node.props, "id": node.id}
        if aliases is not None:
            props[ALIAS] = aliases[node.id]
        labels = tuple(sorted({"Entity", *node.labels}))
        by_labels.setdefault(labels, []).append({"props": props})
    for labels, rows in by_labels.items():
        pattern = ":".join(map(quote, labels))
        db.execute(f"UNWIND $rows AS row CREATE (n:{pattern}) SET n = row.props", {"rows": rows})
    by_type: dict[str, list[dict[str, Any]]] = {}
    for edge in graph.edges:
        row = {"src": edge.src_id, "dst": edge.dst_id, "props": dict(edge.props)}
        by_type.setdefault(edge.rel_type, []).append(row)
    for rel_type, rows in by_type.items():
        db.execute(
            "UNWIND $rows AS row MATCH (a:Entity {id: row.src}), (b:Entity {id: row.dst}) "
            f"CREATE (a)-[r:{quote(rel_type)}]->(b) SET r = row.props",
            {"rows": rows},
        )
