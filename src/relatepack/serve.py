"""RelatePack as a local server (docs/INTEGRATION_PLAN.md, W6). Standard library only.

    relatepack serve --store data/eng_vault.rl --upstream http://localhost:11434/v1 --model qwen2.5:3b

- POST /ask {"question": "...", "context": "..."} returns the result of relatepack.ask.ask.
- POST /v1/chat/completions and GET /v1/models make RelatePack look like a model server, so a chat
  app with a custom base URL (Open WebUI, LM Studio, Jan, LibreChat...) can use it. The last user
  message is the question and the one before it the context. The app's own side requests (chat
  titles, tags, follow-up suggestions) go straight to the upstream model.
- The whole answer is checked before anything is sent; a streaming request gets it as one chunk.

The store is opened once, at start, on a thread of its own (AskWorker), and questions are answered
one at a time.
"""

import json
import re
import time
import uuid
from functools import cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import Any

from relatepack.answer import AnswererUnavailable, openai_forward
from relatepack.ask import AskWorker, render_markdown

# Prompts chat apps send for their own housekeeping, not from the user. Open WebUI starts them with
# "### Task:"; others ask for a title or tags in so many words.
_SIDE = re.compile(
    r"^\s*(### Task:|Generate a (concise|short)[^\n]*(title|tags)|Create a (concise|short)[^\n]*title)",
    re.IGNORECASE,
)

MAX_BODY = 1_000_000  # bytes; a chat request is far smaller


@cache
def _ui_html() -> bytes:
    return files("relatepack").joinpath("chat_ui.html").read_bytes()


def _openapi_spec(host_header: str | None) -> dict[str, Any]:
    """OpenAPI 3.1 schema so Open WebUI and agents can attach RelatePack as an OpenAPI tool."""
    spec: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {
            "title": "RelatePack Graph Tool",
            "version": "0.1.0",
            "description": (
                "Query and verify facts in the connected Relate knowledge graph. Use this tool when "
                "questions refer to entities, relationships, causes, fixes, or rules in the store."
            ),
        },
        "paths": {
            "/schema": {
                "get": {
                    "operationId": "graph_schema",
                    "summary": "Inspect labels, relationship types, and sample entities in the graph",
                    "responses": {"200": {"description": "Graph schema and sample records"}},
                }
            },
            "/ask": {
                "post": {
                    "operationId": "ask_graph",
                    "summary": "Look up and verify facts from the Relate graph for a question",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["question"],
                                    "properties": {
                                        "question": {
                                            "type": "string",
                                            "description": "Question about records in the graph.",
                                        },
                                        "context": {
                                            "type": ["string", "null"],
                                            "description": "Optional prior question for follow-up names.",
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Verified answer, status, and sources"}},
                }
            },
        },
    }
    if host_header:
        spec["servers"] = [{"url": f"http://{host_header}"}]
    return spec


def _text(content: Any) -> str:
    """A message's text: a string, or the text parts of a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    return ""


def _messages(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The request's messages that are objects; anything else in the list is ignored."""
    messages = body.get("messages")
    return [m for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []


def is_side_request(body: dict[str, Any]) -> bool:
    users = [m for m in _messages(body) if m.get("role") == "user"]
    return bool(users) and bool(_SIDE.match(_text(users[-1].get("content"))))


class RelatePackServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self, address: tuple[str, int], asker: AskWorker, upstream: str | None, model: str
    ):
        super().__init__(address, Handler)
        self.asker = asker
        self.upstream = upstream
        self.model = model

    @property
    def model_id(self) -> str:
        return f"relatepack-{self.model}"


class Handler(BaseHTTPRequestHandler):
    server: RelatePackServer

    def log_message(self, format: str, *args: Any) -> None:
        pass  # quiet; errors are returned to the caller

    def _send(self, code: int, data: Any, content_type: str = "application/json") -> None:
        body = (
            b""
            if data is None
            else (
                data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            )
        )
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        if data is not None:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if data is not None:
            self.wfile.write(body)

    def _error(self, code: int, message: str) -> None:
        self._send(code, {"error": {"message": message, "type": "relatepack_error"}})

    def _body(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:  # a negative length would wait forever for the end
            self._error(
                400, f"the request body must be 0 to {MAX_BODY} bytes, with its length given"
            )
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._error(400, "the request body is not JSON")
            return None
        if not isinstance(data, dict):
            self._error(400, "the request body must be a JSON object")
            return None
        return data

    def do_OPTIONS(self) -> None:
        self._send(204, None)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/")
        if path in ("", "/index.html"):
            self._send(200, _ui_html(), "text/html; charset=utf-8")
        elif path == "/schema":
            data = self.server.asker.schema()
            data["model"] = self.server.model_id
            data["has_model"] = self.server.asker.has_model
            self._send(200, data)
        elif path == "/openapi.json":
            self._send(200, _openapi_spec(self.headers.get("Host")))
        elif path == "/v1/models":
            model = {"id": self.server.model_id, "object": "model", "owned_by": "relatepack"}
            self._send(200, {"object": "list", "data": [model]})
        else:
            self._error(404, f"no such path: {self.path}")

    def do_POST(self) -> None:
        try:
            self._post()
        except Exception as error:  # noqa: BLE001 - the caller gets the error, the server keeps running
            self._error(500, f"{type(error).__name__}: {error}")

    def _post(self) -> None:
        path = self.path.rstrip("/")
        body = self._body()
        if body is None:
            return
        if path == "/ask":
            question = body.get("question")
            if not isinstance(question, str) or not question.strip():
                self._error(400, 'send {"question": "..."}')
                return
            result = self.server.asker.ask(question, context=body.get("context"))
            self._send(200, result.to_json())
        elif path == "/v1/chat/completions":
            self._chat(body)
        else:
            self._error(404, f"no such path: {self.path}")

    def _chat(self, body: dict[str, Any]) -> None:
        stream = bool(body.get("stream"))
        if is_side_request(body):
            if not self.server.upstream:
                self._error(502, "no upstream model server is set for the chat app's own requests")
                return
            try:
                reply = openai_forward(
                    {**body, "model": self.server.model}, endpoint=self.server.upstream
                )
            except AnswererUnavailable as error:
                self._error(502, str(error))
                return
            text = str(
                ((reply.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            )
            self._reply(text, stream, extra=None)
            return
        users = [_text(m.get("content")) for m in _messages(body) if m.get("role") == "user"]
        if not users or not users[-1].strip():
            self._error(400, "the request has no user message")
            return
        context = users[-2] if len(users) > 1 else None
        result = self.server.asker.ask(users[-1], context=context)
        self._reply(render_markdown(result), stream, extra=result.to_json())

    def _reply(self, text: str, stream: bool, extra: dict[str, Any] | None) -> None:
        ident, now = f"chatcmpl-{uuid.uuid4().hex[:24]}", int(time.time())
        model = self.server.model_id
        if not stream:
            reply = {
                "id": ident,
                "object": "chat.completion",
                "created": now,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
            }
            if extra is not None:
                reply["relatepack"] = extra
            self._send(200, reply)
            return

        def chunk(delta: dict[str, Any], finish: str | None) -> bytes:
            data = {
                "id": ident,
                "object": "chat.completion.chunk",
                "created": now,
                "model": model,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode()

        events = (
            chunk({"role": "assistant", "content": text}, None)
            + chunk({}, "stop")
            + b"data: [DONE]\n\n"
        )
        self._send(200, events, "text/event-stream")


def make_server(
    asker: AskWorker,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    upstream: str | None = None,
    model: str = "graph",
) -> RelatePackServer:
    """A server ready to run (serve_forever); port 0 picks a free port."""
    return RelatePackServer((host, port), asker, upstream, model)
