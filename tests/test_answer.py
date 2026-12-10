import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from relatepack.answer import (
    OPTIONS,
    SHARED_INSTRUCTION,
    AnswererUnavailable,
    generate,
    ollama_answer,
    ollama_host,
    stub_answer,
)
from relatepack.compiler import compile_question
from relatepack.cypher import write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.verifier import Verdict, verify


@pytest.fixture
def compilation(seed_db):
    return compile_question(seed_db, "Did PR 415 fix INC-88?", max_tokens=450).to_json()


def test_stub_states_only_the_best_candidate(seed_db):
    data = compile_question(seed_db, "Who owns session-cache?", max_tokens=450).to_json()
    assert len(data["candidates"]) > 1
    answer = stub_answer(data)
    assert "team-platform" in answer
    assert "team-payments" not in answer


def test_stub_handles_unknown_types_and_single_anchors():
    import relate

    db = relate.connect(":memory:")
    write_graph(db, Subgraph([Node("a-1"), Node("b-1")], [Edge("a-1", "LINKS_TO", "b-1")]))
    data = compile_question(db, "How are a-1 and b-1 linked?", max_tokens=450).to_json()
    assert "LINKS_TO" in stub_answer(data)
    assert [f.verdict for f in verify(stub_answer(data), data).findings] == [Verdict.SUPPORTED]
    alone = compile_question(db, "What is a-1?", max_tokens=450).to_json()
    assert stub_answer(alone).startswith("The question is about Node a-1 [N")


def test_ollama_needs_a_reachable_host(compilation, monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    with pytest.raises(AnswererUnavailable, match="not set"):
        ollama_answer(compilation)
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:1")
    assert ollama_host() == "http://127.0.0.1:1"
    with pytest.raises(AnswererUnavailable, match="did not answer"):
        ollama_answer(compilation)


def test_ollama_request(compilation, monkeypatch):
    """A local stand-in for the server: the request is deterministic and holds the prompt, and the
    streamed answer comes back with the model's own token counts and the timings."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, *bodies):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"".join(json.dumps(b).encode() + b"\n" for b in bodies))

        def do_GET(self):
            self.reply({"version": "0"})

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.reply(
                {"response": " INC-88 [N695] was resolved", "done": False},
                {"response": " by pr-415 [N395]. ", "done": False},
                {"response": "", "done": True, "prompt_eval_count": 321, "eval_count": 12},
            )

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("OLLAMA_HOST", f"http://127.0.0.1:{server.server_port}/")
        monkeypatch.setenv("RELATEPACK_MODEL", "test-model")
        answer = ollama_answer(compilation)
        generation = generate("Say hi.")
    finally:
        server.shutdown()
        server.server_close()
    assert answer == "INC-88 [N695] was resolved by pr-415 [N395].\n"
    assert verify(answer, compilation).ok
    assert seen[0]["model"] == "test-model"
    assert seen[0]["options"] == OPTIONS == {"temperature": 0, "seed": 0, "num_ctx": 16384}
    assert seen[0]["stream"] is True
    assert seen[0]["prompt"].startswith(SHARED_INSTRUCTION)
    assert compilation["ir"] in seen[0]["prompt"]
    assert compilation["question"] in seen[0]["prompt"]
    assert (generation.prompt_tokens, generation.output_tokens) == (321, 12)
    assert 0 <= generation.ttft_ms <= generation.total_ms


def test_a_stream_cut_off_before_its_end_is_an_error(monkeypatch):
    """An answer without Ollama's final message is incomplete; it must not be recorded."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"version": "0"}')

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"response": "Half an ans", "done": false}\n')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("OLLAMA_HOST", f"http://127.0.0.1:{server.server_port}")
        with pytest.raises(AnswererUnavailable, match="stopped before finishing"):
            generate("Say hi.")
    finally:
        server.shutdown()
        server.server_close()


def test_graph_draft_leads_with_a_checkable_answer(seed_db):
    """P12.5 (arm I): the graph's own answer, with no model, names the best candidate first in a
    sentence the verifier supports, then the facts behind it; no path means abstaining."""
    from relatepack.answer import graph_draft

    data = compile_question(seed_db, "Which PR caused INC-88?", max_tokens=450).to_json()
    draft = graph_draft(data)
    first = draft.splitlines()[0]
    assert first.startswith("PR pr-412 [") and " caused Incident INC-88 [" in first
    assert verify(draft, data).ok
    none = compile_question(seed_db, "Did PR 420 cause INC-88?", max_tokens=450).to_json()
    assert graph_draft(none) == "Not enough information.\n"


def test_constrained_answer_keeps_only_the_prompts_citations(seed_db):
    """P12.6: the schema allows only this prompt's aliases; a stray one is removed, an abstention
    gives the marker, and output that does not parse falls back to the graph draft."""
    import json as _json

    from relatepack.answer import answer_schema, from_structured, graph_draft

    data = compile_question(seed_db, "Which PR caused INC-88?", max_tokens=450).to_json()
    alias = {v: k for k, v in data["aliases"].items()}
    enum = answer_schema(data)["properties"]["sentences"]["items"]["properties"]["cites"]
    assert set(enum["items"]["enum"]) == set(data["aliases"])
    reply = {
        "abstain": False,
        "sentences": [
            {
                "text": f"PR pr-412 [{alias['pr-412']}] modified Config cfg-jwt-ttl [N999].",
                "cites": [],
            },
            {
                "text": "Service svc-cache reads Config cfg-jwt-ttl.",
                "cites": [alias["svc-cache"], alias["cfg-jwt-ttl"]],
            },
        ],
    }
    text = from_structured(_json.dumps(reply), data)
    assert "N999" not in text and f"[{alias['pr-412']}]" in text
    assert text.splitlines()[1].endswith(f"[{alias['svc-cache']}, {alias['cfg-jwt-ttl']}].")
    assert from_structured('{"abstain": true}', data) == "Not enough information.\n"
    assert from_structured("not json", data) == graph_draft(data)
