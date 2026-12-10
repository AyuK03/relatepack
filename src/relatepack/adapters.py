"""Open a data source as a read-only Relate store, and describe its schema (P4.4).

Two sources: a Relate store (`.rl` file or directory store), and a markdown vault, which is built
into a temporary store with the Relate CLI first (the vault itself is never written).
"""

import atexit
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import relate

from relatepack.store import open_store
from relatepack.vault import build_store


@dataclass(frozen=True)
class Schema:
    labels: dict[str, int]  # label -> node count, without the shared :Entity label
    relationship_types: dict[str, int]


def schema(db: relate.Connection) -> Schema:
    """The store's labels and relationship types, found with db.labels() and counted."""
    labels = [r["label"] for r in db.execute("CALL db.labels()").fetchall()]
    counts = {
        label: db.execute(f"MATCH (n:`{label}`) RETURN count(n) AS n").fetchall()[0]["n"]
        for label in sorted(set(labels) - {"Entity"})
    }
    types = db.execute(
        "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type"
    ).fetchall()
    return Schema(counts, {r["type"]: r["n"] for r in types})


def is_vault(path: Path) -> bool:
    """A folder of markdown notes that is not itself a Relate directory store."""
    return path.is_dir() and path.suffix != ".rl" and any(path.rglob("*.md"))


def open_source(path: str | Path) -> relate.Connection:
    """Open a Relate store read-only, or build a vault into a temporary store and open that.

    The temporary store is removed when the process exits."""
    path = Path(path)
    if not is_vault(path):
        return open_store(path)
    work = Path(tempfile.mkdtemp(prefix="relatepack-vault-"))
    atexit.register(shutil.rmtree, work, True)
    out = work / "vault.rl"
    build_store(path, out, work / "MANIFEST.json")
    return open_store(out)
