"""RelatePack as an MCP server: an agent compiles a small, cited prompt from a Relate store, and
checks an answer against it.

    uv run python -m relatepack.mcp_server            # stdio, for an MCP client
    RELATEPACK_STORE=data/d2_docs.rl uv run python -m relatepack.mcp_server

Tools: compile_context and verify_citations. Resources: relatepack://schema and
relatepack://node/{id}. Everything runs offline and read-only: the store is opened read-only for
each call, and no model is called.
"""

import json
import os
from pathlib import Path
from typing import Any

import relate
from mcp.server.mcpserver import MCPServer

from relatepack.compiler import compile_question
from relatepack.cypher import open_fixture, plain
from relatepack.datasets import ROOT
from relatepack.search import search_for
from relatepack.store import open_store
from relatepack.verifier import verify

DEFAULT_STORE = ROOT / "data" / "eng_vault.rl"
MAX_TOKENS = 450
NEIGHBOURS = 25


def store_path() -> str:
    """The store this server reads: RELATEPACK_STORE, or D1; "fixture" is the seed graph."""
    return os.environ.get("RELATEPACK_STORE") or str(DEFAULT_STORE)


def _open() -> relate.Connection:
    path = store_path()
    return open_fixture() if path == "fixture" else open_store(Path(path))


server = MCPServer(
    name="relatepack",
    instructions=(
        "Call compile_context with a question to get a small prompt of cited facts from the graph, "
        "answer from those facts only, citing [N...] references, then call verify_citations with "
        "your answer and the compilation to see which sentences the graph supports."
    ),
)


@server.tool(description="Compile a question into a small prompt of cited graph facts.")
def compile_context(question: str, max_tokens: int = MAX_TOKENS) -> dict[str, Any]:
    """Return the prompt text (ir), its hash and status, and the whole compilation, which
    verify_citations needs."""
    if not 50 <= max_tokens <= 4000:
        raise ValueError("max_tokens must be between 50 and 4000")
    db = _open()
    search, note = search_for(store_path(), question)
    try:
        compilation = compile_question(db, question, max_tokens=max_tokens, search=search).to_json()
    finally:
        db.close()
        if search is not None:
            search.chunks.close()
    if note:
        compilation["warnings"].append(note)
    return {
        "ir": compilation["ir"],
        "sha256": compilation["sha256"],
        "status": compilation["status"],
        "warnings": compilation["warnings"],
        "compilation": compilation,
    }


@server.tool(description="Check each sentence of an answer against the facts of a compilation.")
def verify_citations(answer: str, compilation: dict[str, Any]) -> dict[str, Any]:
    """Return a verdict per sentence, the grounding score, and the answer without the sentences
    the graph does not support."""
    report = verify(answer, compilation)
    return {
        "ok": report.ok,
        "grounding_score": report.grounding_score,
        "counts": report.counts,
        "findings": [
            {"sentence": f.sentence, "verdict": str(f.verdict), "reason": f.reason}
            for f in report.findings
        ],
        "gated_answer": report.gate("drop"),
    }


@server.resource("relatepack://schema", mime_type="application/json")
def schema() -> str:
    """The store's labels and relationship types, with counts."""
    db = _open()
    try:
        labels = db.execute(
            "MATCH (n:Entity) UNWIND labels(n) AS label RETURN label, count(*) AS n ORDER BY label"
        ).fetchall()
        types = db.execute(
            "MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY type"
        ).fetchall()
    finally:
        db.close()
    return json.dumps(
        {
            "store": store_path(),
            "labels": {r["label"]: r["n"] for r in labels},
            "relationship_types": {r["type"]: r["n"] for r in types},
        },
        indent=1,
    )


@server.resource("relatepack://node/{node_id}", mime_type="application/json")
def node(node_id: str) -> str:
    """One node's properties and up to NEIGHBOURS of its links, sorted."""
    db = _open()
    try:
        rows = db.execute(
            "MATCH (n:Entity {id: $id}) RETURN labels(n) AS labels, properties(n) AS props",
            {"id": node_id},
        ).fetchall()
        if not rows:
            raise ValueError(f"no node with id {node_id!r}")
        links = db.execute(
            "MATCH (n:Entity {id: $id})-[r]-(m:Entity) "
            "RETURN startNode(r).id AS src, type(r) AS rel, endNode(r).id AS dst "
            "ORDER BY src, rel, dst LIMIT $k",
            {"id": node_id, "k": NEIGHBOURS},
        ).fetchall()
    finally:
        db.close()
    props = {k: v for k, v in plain(dict(rows[0]["props"])).items() if k != "embedding"}
    return json.dumps(
        {
            "id": node_id,
            "labels": rows[0]["labels"],
            "properties": props,
            "links": [[r["src"], r["rel"], r["dst"]] for r in links],
        },
        indent=1,
        ensure_ascii=False,
    )


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
