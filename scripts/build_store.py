"""Build a Relate .rl store and its MANIFEST.json from a markdown vault (P1.2).

The vault is only read: Relate works on a temporary copy, because it adds files to a vault that it
opens. The store and manifest are replaced only after the new graph has passed every check.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import relate

from relatepack.cypher import plain
from relatepack.store import open_store

ENTITY_CONSTRAINT = (
    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE"
)
# Anchors that a question describes instead of naming are found with this index (D-024, D-033).
# A read-only store cannot create it, so the build does.
TEXT_INDEX = (
    "CREATE FULLTEXT INDEX entity_text IF NOT EXISTS FOR (n:Entity) "
    "ON EACH [n.name, n.title, n.summary, n.key]"
)


def _run_relate(*args: str) -> str:
    binary = shutil.which("relate")
    if binary is None:
        raise RuntimeError("relate CLI not found on PATH")
    result = subprocess.run(
        [binary, *args], capture_output=True, text=True, encoding="utf-8", timeout=120, check=False
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"relate {args[0]} failed: {detail}")
    return result.stdout


def check_nodes(db: relate.Connection) -> None:
    """Refuse nodes the compiler could not find, and ids used twice.

    Relate turns a link to a missing note into a node that has only a name, so this also finds
    broken links.
    """
    rows = db.execute("MATCH (n) RETURN labels(n) AS labels, properties(n) AS props").fetchall()
    problems, ids = [], Counter()
    for row in rows:
        props = dict(row["props"])
        node_id = props.get("id")
        if isinstance(node_id, str) and node_id.strip():
            ids[node_id] += 1
            if "Entity" in row["labels"]:
                continue
        labels = ":".join(sorted(row["labels"]))
        name = node_id or props.get("name") or props.get("body") or "unnamed"
        problems.append(f"{labels} '{name}' needs the Entity label and a text id, or is missing")
    problems += [f"id '{node_id}' is used {n} times" for node_id, n in ids.items() if n > 1]
    if problems:
        raise ValueError("vault has invalid notes or links:\n  " + "\n  ".join(sorted(problems)))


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


def _counts(db: relate.Connection) -> dict[str, Any]:
    labels = db.execute(
        "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS count ORDER BY label"
    ).fetchall()
    types = db.execute(
        "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(*) AS count ORDER BY rel_type"
    ).fetchall()
    return {
        "by_label": {row["label"]: row["count"] for row in labels},
        "by_rel_type": {row["rel_type"]: row["count"] for row in types},
        "nodes": db.execute("MATCH (n) RETURN count(n) AS count").fetchone()["count"],
        "relationships": sum(row["count"] for row in types),
    }


def build_store(vault: Path, out: Path, manifest_path: Path | None = None) -> dict[str, Any]:
    """Build the store and manifest; on any error, leave the existing ones as they are."""
    if not vault.is_dir():
        raise FileNotFoundError(f"vault directory not found: {vault}")
    manifest_path = manifest_path or out.parent / "MANIFEST.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory(dir=out.parent) as new:
        copy, staged = Path(work) / "vault", Path(new) / out.name
        shutil.copytree(vault, copy, ignore=shutil.ignore_patterns(".*"))
        _run_relate("query", "-d", str(copy), "--snapshot-format", "markdown", "RETURN 1")
        _run_relate("clone", "--to-snapshot-format", "parquet", str(copy), str(staged))

        db = open_store(staged, read_only=False)
        try:
            check_nodes(db)
            db.execute(ENTITY_CONSTRAINT)
            db.execute(TEXT_INDEX)
        finally:
            db.close()

        db = open_store(staged)
        try:
            manifest = {
                "content_sha256": content_sha256(db),
                "counts": _counts(db),
                "relate_cli_version": _run_relate("--version").splitlines()[0].strip(),
                "relate_db_version": importlib.metadata.version("relate-db"),
                "store": out.name,
            }
        finally:
            db.close()
        os.replace(staged, out)

    text = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    manifest_path.write_text(text, encoding="utf-8", newline="\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a Relate .rl store and MANIFEST.json.")
    parser.add_argument("--vault", type=Path, required=True, help="path to the markdown vault")
    parser.add_argument("--out", type=Path, required=True, help="path of the .rl store to write")
    parser.add_argument("--manifest", type=Path, help="default: MANIFEST.json next to the store")
    args = parser.parse_args(argv)
    try:
        manifest = build_store(args.vault, args.out, args.manifest)
    except (OSError, RuntimeError, ValueError, relate.Error) as error:
        print(f"build_store: {error}", file=sys.stderr)
        return 2
    print(json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
