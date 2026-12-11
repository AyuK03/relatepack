"""RelatePack as an MCP server: an agent compiles a small, cited prompt from a Relate store, and
checks an answer against it.

    uv run python -m relatepack.mcp_server            # stdio, for an MCP client
    RELATEPACK_STORE=data/d2_docs.rl uv run python -m relatepack.mcp_server

Tools: ask (one question to one checked answer), and compile_context and verify_citations for
agents that want the parts. Resources: relatepack://schema and relatepack://node/{id}. Everything is
read-only. ask calls the model set in RELATEPACK_ENDPOINT or OLLAMA_HOST, or answers from the graph
alone if neither is set; the other tools call no model.
"""

import json
import os
import threading
from pathlib import Path
from typing import Any

import relate
from mcp.server.mcpserver import MCPServer

from relatepack import adapters
from relatepack.ask import Asker, AskWorker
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
    """The store this server reads: RELATEPACK_STORE, or D1 when run from a clone, else the seed
    graph ("fixture"), which ships inside the package so an installed server always answers."""
    if chosen := os.environ.get("RELATEPACK_STORE"):
        return chosen
    return str(DEFAULT_STORE) if DEFAULT_STORE.exists() else "fixture"


def _open() -> relate.Connection:
    path = store_path()
    return open_fixture() if path == "fixture" else open_store(Path(path))


server = MCPServer(
    name="relatepack",
    instructions=(
        "Call ask with a question to get one checked answer with its sources. Or, step by step: "
        "call compile_context with a question to get a small prompt of cited facts from the graph, "
        "answer from those facts only, citing [N...] references, then call verify_citations with "
        "your answer and the compilation to see which sentences the graph supports."
    ),
)


_askers: dict[str, AskWorker] = {}
_askers_lock = threading.Lock()  # two first questions at once must not open the store twice


def _asker() -> AskWorker:
    """One Asker per store, opened at the first question and kept open on its own thread."""
    path = store_path()
    with _askers_lock:
        if path not in _askers:
            _askers[path] = AskWorker(lambda: Asker(path))
        return _askers[path]


@server.tool(
    description=(
        "Answer a question from the knowledge graph in one step. Returns a checked answer, a status "
        "(Confirmed, Likely, Couldn't establish, or Which one did you mean?), why, what is missing, "
        "and the sources. Sentences the records do not support are already removed."
    )
)
def ask(question: str, context: str = "") -> dict[str, Any]:
    """The result of relatepack.ask, with graph detail under details."""
    return _asker().ask(question, context=context or None).to_json()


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
        found = adapters.schema(db)
    finally:
        db.close()
    return json.dumps(
        {
            "store": store_path(),
            "labels": found.labels,
            "relationship_types": found.relationship_types,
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
