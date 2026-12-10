"""Open existing Relate stores, and hash a store's content."""

import hashlib
import json
from pathlib import Path

import relate

from relatepack.cypher import plain


def open_store(path: str | Path, read_only: bool = True) -> relate.Connection:
    """Open an existing store. A writable open of a missing path would create an empty one."""
    if str(path) == ":memory:" or not Path(path).exists():
        raise FileNotFoundError(f"store not found: {path}")
    return relate.connect(str(path), read_only=read_only)


def content_sha256(db: relate.Connection) -> str:
    """Hash every node and relationship in a fixed order. The bytes of a .rl file are not stable."""
    nodes = db.execute(
        "MATCH (n) RETURN n.id AS id, labels(n) AS labels, properties(n) AS props"
    ).fetchall()
    edges = db.execute(
        "MATCH (u)-[r]->(v) RETURN u.id AS src, type(r) AS rel, v.id AS dst, properties(r) AS props"
    ).fetchall()
    lines = [
        json.dumps(row, sort_keys=True, ensure_ascii=False)
        for row in (
            *(["node", r["id"], sorted(r["labels"]), plain(dict(r["props"]))] for r in nodes),
            *(["edge", r["src"], r["rel"], r["dst"], plain(dict(r["props"]))] for r in edges),
        )
    ]
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()
