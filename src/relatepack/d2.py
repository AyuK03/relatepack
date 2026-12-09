"""D2: the Relate documentation graph, published by the Relate project (Apache-2.0).

    uv run python -m relatepack.d2 fetch   # download the pinned version (needs the network once)
    uv run python -m relatepack.d2 build   # load it into data/d2_docs.rl, offline

The graph has its own schema (Page, Section, Term, Command and more), so the build adds what the
compiler needs: the label :Entity on every node, a unique id across labels, a `name` and a `summary`
taken from the node's own properties, and the same full-text index as D1. Nothing else is changed.
"""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

import relate

from relatepack.cypher import run_script

URL = "https://relatedb.ai/docs/graph.cypher"
SHA256 = "0dc76ad5300fef9f36c542c3c315a31be9b03797279bb2b29f4460868c03c30b"
ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "external" / "d2" / "graph.cypher"
STORE = ROOT / "data" / "d2_docs.rl"
# The first of these properties that a node has becomes its name, and its summary.
NAME_FROM = ("name", "title", "term", "word", "flag", "heading", "text")
SUMMARY_FROM = ("summary", "description", "short", "problem")


def check(data: bytes) -> None:
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        raise ValueError(
            f"D2 has changed: SHA-256 {digest}, pinned {SHA256}. Update the pin on purpose."
        )


def fetch(path: Path = SOURCE) -> Path:
    """Download the pinned version. Raises ValueError if the published file has changed."""
    request = urllib.request.Request(URL, headers={"User-Agent": "relatepack-d2-fetch"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    check(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def prepare(db: relate.Connection) -> dict[str, int]:
    """Add what the compiler needs to a loaded graph. Return counts of what was changed.

    Ids are unique within each label in D2. An id used by two labels becomes `label:id` on every
    node that has it, so no node keeps an ambiguous id.
    """
    rows = db.execute(
        "MATCH (n) WITH n.id AS id, count(n) AS c WHERE id IS NOT NULL AND c > 1 "
        "RETURN id ORDER BY id"
    ).fetchall()
    shared = [row["id"] for row in rows]
    if shared:
        db.execute(
            "MATCH (n) WHERE n.id IN $ids "
            "SET n.id = toLower(head([l IN labels(n) WHERE l <> 'Entity'])) + ':' + n.id",
            {"ids": shared},
        )
    missing = db.execute("MATCH (n) WHERE n.id IS NULL RETURN count(n) AS c").fetchall()[0]["c"]
    if missing:
        raise ValueError(f"{missing} nodes have no id")
    name = "coalesce(" + ", ".join(f"n.{p}" for p in NAME_FROM) + ")"
    summary = "coalesce(" + ", ".join(f"n.{p}" for p in SUMMARY_FROM) + ")"
    db.execute("MATCH (n) WHERE n.name IS NULL SET n.name = " + name)
    db.execute(
        "MATCH (n) WHERE n.summary IS NULL AND "
        + summary
        + " IS NOT NULL SET n.summary = "
        + summary
    )
    db.execute("MATCH (n) WHERE NOT n:Entity SET n:Entity")
    db.execute("CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE")
    db.execute(
        "CREATE FULLTEXT INDEX entity_text IF NOT EXISTS FOR (n:Entity) "
        "ON EACH [n.name, n.title, n.summary, n.key]"
    )
    counts = db.execute(
        "MATCH (n:Entity) WITH count(n) AS nodes MATCH ()-[r]->() RETURN nodes, count(r) AS rels"
    ).fetchall()[0]
    return {"nodes": counts["nodes"], "rels": counts["rels"], "renamed_ids": len(shared)}


def build(source: Path = SOURCE, store: Path = STORE) -> dict[str, int]:
    """Load the pinned graph into a new store. Raises FileExistsError if the store exists."""
    data = source.read_bytes()
    check(data)
    if store.exists():
        raise FileExistsError(f"{store} exists; delete it to rebuild")
    db = relate.connect(str(store))
    try:
        run_script(db, data.decode("utf-8"))
        return prepare(db)
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m relatepack.d2", description=__doc__.split("\n")[0]
    )
    parser.add_argument("command", choices=["fetch", "build"])
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            print(f"wrote {fetch()}")
        else:
            print(build())
    except (OSError, ValueError, relate.Error) as error:
        print(f"d2: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
