"""One question to one checked answer: ask, its command, the model client and the server
(docs/INTEGRATION_PLAN.md, W1 to W7)."""

import http.client
import json
import re
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import ClassVar

import pytest
import relate

from relatepack.answer import AnswererUnavailable, Generation, openai_generate
from relatepack.ask import Asker, AskWorker, Names
from relatepack.cli import main
from relatepack.cypher import FIXTURE, run_script
from relatepack.datasets import ROOT
from relatepack.serve import make_server

SCHEMA = json.loads((ROOT / "docs" / "schema" / "ask-result.json").read_text(encoding="utf-8"))
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "null": type(None)}
# What people must never see outside `details`: references, relationship types, raw ids.
GRAPH_WORDS = re.compile(
    r"\[N\d+|\b(AFFECTED|CAUSED_BY|DEPENDS_ON|GOVERNS|MODIFIED|OWNS|READS|RESOLVED_BY|SUPERSEDES)\b"
    r"|\b(svc|cfg|team|pr)-[a-z0-9-]+"
)


def problems(value, schema=SCHEMA, where="result"):
    """The ways a value breaks the schema (the subset the schema uses), so no new dependency."""
    if "$ref" in schema:
        schema = SCHEMA["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    if "const" in schema and value != schema["const"]:
        return [f"{where}: not {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {value!r} not allowed"]
    if "type" in schema:
        allowed = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(isinstance(value, TYPES[t]) and not isinstance(value, bool) for t in allowed):
            return [f"{where}: not {schema['type']}"]
    found = []
    if isinstance(value, dict):
        found += [f"{where}: no {k}" for k in schema.get("required", ()) if k not in value]
        props, extra = schema.get("properties", {}), schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                found += problems(item, props[key], f"{where}.{key}")
            elif extra is False:
                found.append(f"{where}: unexpected {key}")
            elif isinstance(extra, dict):
                found += problems(item, extra, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            found += problems(item, schema["items"], f"{where}[{i}]")
    return found


def for_people(data):
    return json.dumps({k: v for k, v in data.items() if k != "details"}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    for name in ("OLLAMA_HOST", "RELATEPACK_ENDPOINT", "RELATEPACK_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="module")
def asker():
    with Asker("fixture", use_model=False) as a:
        yield a


def test_status_wording_and_shape(asker, capsys, subtests):
    # question, previous question, status, text the answer or choices must contain
    cases = [
        ("Which PR caused INC-91?", None, "grounded", "PR #420 caused INC-91."),
        ("Did PR 415 fix INC-88?", None, "grounded", "resolved by PR #415"),
        # No record states INC-88's cause: the linked change is "Likely", and Missing says why.
        ("Which PR caused INC-88?", None, "partly_grounded", "PR #412 caused INC-88."),
        ("Did PR 420 cause INC-88?", None, "not_enough_information", "couldn't establish"),
        # A look-alike name is never taken for the record it resembles: the user is asked.
        (
            "Is session-cache-v2 down?",
            None,
            "needs_clarification",
            "session-cache (Service: Stores",
        ),
        # A follow-up that names nothing uses the names in the previous question.
        ("Who owns it?", "Is checkout-api down?", "partly_grounded", "Payments Team"),
    ]
    for question, context, code, text in cases:
        with subtests.test("status wording", question=question):
            result = asker.ask(question, context=context)
            data = result.to_json()
            assert problems(data) == [], question
            assert result.status["code"] == code, question
            assert text in result.answer + " " + " ".join(result.choices), question
            assert not GRAPH_WORDS.search(for_people(data)), question
    with subtests.test("prevention, sources, and missing reasons"):
        linked = asker.ask("Which PR caused INC-88?")
        assert linked.missing[0].startswith("No record states the cause directly")
        assert linked.extras["prevention"][1:] and "PR #412 modified jwt_ttl." in linked.explanation
        assert {
            "name": "PR #412",
            "kind": "PR",
            "description": "Reduce auth token TTL",
        } in linked.sources
        assert "Breaking" not in " ".join(asker.ask("Did PR 420 cause INC-88?").missing)
        assert "PR #420" in asker.ask("Did PR 420 cause INC-88?").missing[0]

    with subtests.test("ask CLI command"):
        assert main(["ask", "Which PR caused INC-91?", "--no-model"]) == 0
        printed = capsys.readouterr().out
        assert printed.startswith("PR #420 caused INC-91.") and "[Confirmed]" in printed
        assert main(["ask", "Is session-cache-v2 down?", "--no-model", "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert problems(data) == [] and data["status"]["code"] == "needs_clarification"


def cite(compilation, node_id):
    return "[" + {v: k for k, v in compilation["aliases"].items()}[node_id] + "]"


def model_says(*replies):
    """A stand-in model: one reply per call, each a function of the compilation."""
    calls = []

    def answer(compilation, prompt):
        calls.append(prompt)
        reply = replies[min(len(calls), len(replies)) - 1]
        return reply(compilation) if callable(reply) else reply

    return answer, calls


def right(c):
    return f"PR pr-412 {cite(c, 'pr-412')} modified Config cfg-jwt-ttl {cite(c, 'cfg-jwt-ttl')}.\n"


def wrong(c):  # the link stated backwards: the incident did not cause the PR
    return f"Incident INC-88 {cite(c, 'INC-88')} caused PR pr-412 {cite(c, 'pr-412')}.\n"


def test_model_answers_are_checked(subtests):
    question = "Which PR caused INC-88?"
    with subtests.test("failing sentence removed"):
        answerer, _ = model_says(lambda c: wrong(c) + right(c))
        with Asker("fixture", answerer=answerer) as a:
            r = a.ask(question)
        assert r.answer == "PR #412 modified jwt_ttl."
        assert [x["sentence"].startswith("Incident INC-88") for x in r.details["removed"]] == [True]
        assert r.details["answer_source"] == "model" and r.status["code"] == "partly_grounded"

    with subtests.test("retry hook"):
        answerer, calls = model_says(lambda c: wrong(c) + right(c), right)
        with Asker("fixture", answerer=answerer, retry=1) as a:
            r = a.ask(question)
        assert len(calls) == 2 and "caused PR pr-412" in calls[1] and r.details["retries"] == 1
        assert r.details["removed"] == [] and r.answer == "PR #412 modified jwt_ttl."

    with subtests.test("graph draft fallback"):
        for answerer in (
            model_says(wrong)[0],
            lambda c, p: (_ for _ in ()).throw(AnswererUnavailable("down")),
        ):
            with Asker("fixture", answerer=answerer) as a:
                r = a.ask(question)
            assert r.details["answer_source"] == "graph" and r.answer.startswith("PR #412 caused")

    def as_json(c):
        cites = [cite(c, "pr-412")[1:-1], cite(c, "cfg-jwt-ttl")[1:-1]]
        text = "PR pr-412 modified Config cfg-jwt-ttl."
        return json.dumps({"abstain": False, "sentences": [{"text": text, "cites": cites}]})

    def fact_line(c):
        return (
            f"{cite(c, 'INC-88')} Incident:INC-88 --RESOLVED_BY--> {cite(c, 'pr-415')} PR:pr-415\n"
        )

    for q, reply, text in [
        (question, as_json, "PR #412 modified jwt_ttl."),
        ("Did PR 415 fix INC-88?", fact_line, "INC-88 was resolved by PR #415"),
    ]:
        with subtests.test("structured or fact line reworded", question=q):
            with Asker("fixture", answerer=model_says(reply)[0]) as a:
                r = a.ask(q)
            assert r.details["answer_source"] == "model" and r.answer.startswith(text), q
            assert not GRAPH_WORDS.search(r.answer), q

    uncited = "PR pr-415 caused Incident INC-88.\n"
    empty_cites = json.dumps({"abstain": False, "sentences": [{"text": uncited, "cites": []}]})
    for mode, reply in (("free text", uncited), ("empty JSON cites", empty_cites)):
        with subtests.test("uncited claim never kept (D-068)", mode=mode):
            answerer, calls = model_says(reply, right)
            with Asker("fixture", answerer=answerer, retry=1) as a:
                r = a.ask(question)
            assert (
                "#415" not in r.answer
                and len(calls) == 2
                and r.answer == "PR #412 modified jwt_ttl."
            )
            with Asker("fixture", answerer=model_says(reply)[0]) as a:
                r = a.ask(question)
            assert r.details["answer_source"] == "graph" and "#415" not in r.answer
            assert r.details["model_answer"].startswith("PR pr-415")

    with subtests.test("model answer kept in details and tokens tracked"):
        with Asker("fixture", answerer=model_says(wrong)[0]) as a:
            assert a.ask(question).details["model_answer"].startswith("Incident INC-88")

        with Asker(
            "fixture", answerer=lambda c, p: Generation(right(c), "m", 123, 4, 1, 2, 0)
        ) as a:
            r = a.ask(question)
        assert (r.details["model"], r.details["prompt_tokens"]) == ("m", 123)


class Upstream(BaseHTTPRequestHandler):
    """A stand-in OpenAI-compatible model server that records what it was sent."""

    seen: ClassVar[list] = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Upstream.seen.append((self.path, body, dict(self.headers)))
        reply = json.dumps(
            {
                "model": body["model"],
                "choices": [{"message": {"role": "assistant", "content": "Checkout outage"}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 3},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)


# Nothing listens here: a model server that is down.
DOWN = "http://127.0.0.1:9/v1"


def running(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    return f"http://{host}:{port}"


@pytest.fixture(scope="module")
def upstream():
    server = HTTPServer(("127.0.0.1", 0), Upstream)
    yield running(server) + "/v1"
    server.shutdown()
    server.server_close()


def post(url, data):
    request = urllib.request.Request(
        url, json.dumps(data).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.headers["Content-Type"], response.read().decode()


def test_serve_and_openai_client(upstream, monkeypatch, subtests):
    worker = AskWorker(lambda: Asker("fixture", use_model=False))
    server = make_server(worker, port=0, upstream=upstream, model="qwen2.5:3b")
    base = running(server)
    try:
        with subtests.test("HTML UI, schema, openapi, models, ask"):
            with urllib.request.urlopen(f"{base}/", timeout=30) as response:
                html = response.read().decode()
                assert "text/html" in response.headers["Content-Type"] and "RelatePack" in html

            with urllib.request.urlopen(f"{base}/schema", timeout=30) as response:
                schema = json.load(response)
                assert schema["labels"] and schema["relationship_types"] and schema["samples"]

            with urllib.request.urlopen(f"{base}/openapi.json", timeout=30) as response:
                spec = json.load(response)
                assert "/ask" in spec["paths"] and "/schema" in spec["paths"]

            with urllib.request.urlopen(f"{base}/v1/models", timeout=30) as response:
                assert json.load(response)["data"][0]["id"] == "relatepack-qwen2.5:3b"

            _, text = post(f"{base}/ask", {"question": "Which PR caused INC-91?"})
            data = json.loads(text)
            assert problems(data) == [] and data["status"]["label"] == "Confirmed"

        chat = f"{base}/v1/chat/completions"
        ask = {"messages": [{"role": "user", "content": "Which PR caused INC-88?"}]}
        with subtests.test("chat completions non-stream, stream, follow-up, passthrough"):
            reply = json.loads(post(chat, ask)[1])
            content = reply["choices"][0]["message"]["content"]
            assert content.startswith("PR #412 caused INC-88.") and "**Likely**" in content
            assert not GRAPH_WORDS.search(content) and problems(reply["relatepack"]) == []

            kind, events = post(chat, {**ask, "stream": True})
            chunks = [json.loads(e[6:]) for e in events.split("\n\n") if e.startswith("data: {")]
            assert kind == "text/event-stream" and events.rstrip().endswith("data: [DONE]")
            assert [c["choices"][0]["delta"].get("content") for c in chunks] == [content, None]

            history = [
                {"role": "user", "content": [{"type": "text", "text": "Is checkout-api down?"}]},
                {"role": "assistant", "content": "..."},
                {"role": "user", "content": "Who owns it?"},
            ]
            reply = json.loads(post(chat, {"messages": history})[1])
            assert "Payments Team" in reply["choices"][0]["message"]["content"]

            Upstream.seen.clear()
            title = {
                "messages": [{"role": "user", "content": "### Task:\nGenerate a concise title"}]
            }
            reply = json.loads(post(chat, title)[1])
            assert reply["choices"][0]["message"]["content"] == "Checkout outage"
            assert "relatepack" not in reply and Upstream.seen[0][1]["model"] == "qwen2.5:3b"
    finally:
        server.shutdown()
        server.server_close()
        worker.close()

    with subtests.test("openai_generate client"):
        Upstream.seen.clear()
        monkeypatch.setenv("RELATEPACK_API_KEY", "k-1")
        gen = openai_generate("prompt text", endpoint=upstream, model="qwen2.5:3b")
        assert (gen.text, gen.model, gen.prompt_tokens, gen.output_tokens) == (
            "Checkout outage\n",
            "qwen2.5:3b",
            42,
            3,
        )
        path, body, headers = Upstream.seen[0]
        assert path == "/v1/chat/completions" and headers["Authorization"] == "Bearer k-1"
        assert body["temperature"] == 0 and body["seed"] == 0 and body["stream"] is False
        with pytest.raises(AnswererUnavailable, match="did not answer"):
            openai_generate("p", endpoint=DOWN)


def status_of(method, url, data=None):
    """The HTTP status and error message of one request; data may be raw bytes."""
    raw = data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
    request = urllib.request.Request(url, raw, {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, ""
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)["error"]["message"]


def test_serve_errors_are_answered(subtests):
    def fails(c, p):
        raise ValueError("model broke")

    worker = AskWorker(lambda: Asker("fixture", answerer=fails))
    server = make_server(worker, port=0)
    base = running(server)
    chat = f"{base}/v1/chat/completions"
    side = {"messages": [{"role": "user", "content": "### Task:\nSuggest tags"}]}
    try:
        cases = [
            ("POST", f"{base}/ask", b"not json", 400, "not JSON"),
            ("POST", f"{base}/ask", {}, 400, "question"),
            ("POST", f"{base}/nope", {}, 404, "no such path"),
            ("GET", f"{base}/nope", None, 404, "no such path"),
            ("POST", chat, {"messages": []}, 400, "no user message"),
            ("POST", chat, {"messages": None}, 400, "no user message"),
            ("POST", chat, {"messages": [123, "x"]}, 400, "no user message"),
            ("POST", chat, side, 502, "no upstream"),
            ("POST", f"{base}/ask", {"question": "Which PR caused INC-91?"}, 500, "model broke"),
            ("POST", f"{base}/ask", {"question": "Is session-cache-v2 down?"}, 200, ""),
        ]
        for method, url, data, code, message in cases:
            with subtests.test("error row", method=method, path=url.removeprefix(base), code=code):
                got = status_of(method, url, data)
                assert got[0] == code and message in got[1], (url, data)
        with subtests.test("negative content-length"):
            conn = http.client.HTTPConnection(base.split("//")[1], timeout=10)
            conn.putrequest("POST", "/ask")
            conn.putheader("Content-Length", "-1")
            conn.endheaders()
            assert conn.getresponse().status == 400
            conn.close()
        with subtests.test("unreachable upstream 502"):
            server.upstream = DOWN
            got = status_of("POST", chat, side)
            assert got[0] == 502 and "did not answer" in got[1]
    finally:
        server.shutdown()
        server.server_close()
        worker.close()
    with subtests.test("missing store fails at start"), pytest.raises(FileNotFoundError):
        AskWorker(lambda: Asker("no-such-store.rl"))


def test_less_common_answers(tmp_path, asker, monkeypatch, subtests):
    # Two records with one name: the user picks, told what each one is.
    with subtests.test("twin names clarification"):
        store = tmp_path / "twins.rl"
        db = relate.connect(str(store))
        run_script(db, FIXTURE.read_text("utf-8"))
        db.execute(
            "CREATE (:Entity:Service {id: 'svc-checkout-2', name: 'checkout-api', summary: 'Old checkout'})"
        )
        db.close()
        with Asker(str(store), use_model=False) as twins:
            r = twins.ask("Is checkout-api down?")
        assert r.status["code"] == "needs_clarification"
        assert r.choices == [
            "checkout-api (Service: Takes orders)",
            "checkout-api (Service: Old checkout)",
        ]

    # Every kind of gap, twin id-name substitution, and prevention edge cases.
    with subtests.test("gap wordings, id substitution, and prevention extras"):
        gaps = [
            ("too_far", "pr-420", "PR #420 are connected only through a long chain"),
            ("edge_types", "pr-420", "links that show no cause or fix"),
            ("disconnected", "pr-420", "No record links INC-88 to PR #420."),
            ("disconnected", None, "No PR is linked to INC-88."),
        ]
        c = {"nodes": [], "warnings": []}
        names = Names(c)
        names.add(asker.db, ["INC-88", "pr-420"])
        for reason, end, text in gaps:
            gap = {"start": "INC-88", "end": end, "target": "PR", "reason": reason}
            assert text in asker._missing({**c, "gaps": [gap]}, names)[0], reason

        twins = Names(
            {
                "nodes": [
                    {
                        "id": "svc-a",
                        "labels": ["Entity", "Service"],
                        "props": {"name": "proxy for cfg-b"},
                    },
                    {"id": "cfg-b", "labels": ["Entity", "Config"], "props": {"key": "timeout"}},
                ]
            }
        )
        assert twins.plain("Service svc-a reads Config cfg-b.") == "proxy for cfg-b reads timeout."

        assert asker._extras({"prevention": None}, names) == {}
        assert asker._extras({"prevention": {"links": []}}, names) == {
            "prevention": ["Another route remains, so no single link would have prevented it."]
        }

    # Records chosen by search are never Confirmed; unknown names ask for a record (monkeypatch last).
    class Search:
        chunks = type("Chunks", (), {"close": lambda self: None})()

        def top(self, question, k):
            return [{"id": "svc-checkout", "text": "", "score": 1.0}][:k]

    monkeypatch.setattr("relatepack.ask.search_for", lambda store, q: (Search(), None))
    with subtests.test("search anchors are partly_grounded"):
        with Asker("fixture", use_model=False) as searched:
            r = searched.ask("Who looks after the service that takes orders?")
        assert r.details["anchors"] == ["svc-checkout"] and r.status["code"] == "partly_grounded"
        assert r.missing[0].startswith("The records were found by searching")
    for question, choices in [
        ("hi", []),
        ("Is billing-v9 down?", []),
        ("Is checkout-api-v9 down?", ["checkout-api (Service: Takes orders)"]),
    ]:
        with subtests.test("unknown or vague asks for record", question=question):
            with Asker("fixture", use_model=False) as searched:
                r = searched.ask(question)
            assert (r.status["code"], r.choices, r.related) == (
                "needs_clarification",
                choices,
                [],
            ), question
