"""Answer a compiled prompt: a deterministic stub for tests and CI, a local Ollama model, or any
server that speaks the OpenAI chat API."""

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from relatepack.packer import Status
from relatepack.verifier import ABSTENTION

DEFAULT_MODEL = "qwen2.5:3b"
# The one instruction every arm gets, word for word (D-039). Everything after it is the arm's own
# context, which must not contain the marker or a denial phrase (tests/test_abstention.py).
SHARED_INSTRUCTION = f"""\
Answer the question using only the context below. Write short sentences.
If the context does not answer the question, reply exactly: {ABSTENTION}."""
# RelatePack's context starts by saying how to cite its facts.
CITATIONS = """\
Each fact below is a relationship between two entities. Put the [N...] reference of every entity
you mention right after its name. Example: PR pr-1 [N111] modified Config cfg-a [N222]."""
# Same for every arm and model: temperature 0, a fixed seed, and a window that holds the largest
# context of any arm, so no prompt is cut silently (a result records prompt_tokens >= NUM_CTX).
NUM_CTX = 16384
OPTIONS = {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX}

# How the stub states a relationship; every phrase is in profiles/verbs.yaml.
SAYS = {
    "AFFECTED": "affected",
    "CAUSED_BY": "was caused by",
    "DEPENDS_ON": "depends on",
    "GOVERNS": "governs",
    "MODIFIED": "modified",
    "OWNS": "owns",
    "READS": "reads",
    "RESOLVED_BY": "was resolved by",
    "SUPERSEDES": "supersedes",
}


class AnswererUnavailable(RuntimeError):
    """The model server cannot be reached."""


def stub_answer(compilation: Mapping[str, Any]) -> str:
    """State the proof core as cited sentences, one per relationship. No model is involved.

    For a question with a target, only the path to the best candidate is stated. The stub shows that
    the pipeline works; it says nothing about how well a model answers.
    """
    if compilation["status"] != Status.GROUNDED:
        return f"{ABSTENTION}.\n"
    aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
    labels = {
        n["id"]: next((x for x in n["labels"] if x != "Entity"), "Node")
        for n in compilation["nodes"]
    }

    def name(node_id: str) -> str:
        return f"{labels[node_id]} {node_id} [{aliases[node_id]}]"

    edges = [(e["src"], e["rel"], e["dst"]) for e in compilation["edges"] if e["part"] == "proof"]
    if compilation["candidates"]:
        # From the answer back to the entity in the question.
        edges = [tuple(e) for e in reversed(compilation["candidates"][0]["path"])]
    replaced = {e["dst"] for e in compilation["edges"] if e["rel"] == "SUPERSEDES"}
    replaced |= {n["id"] for n in compilation["nodes"] if n["props"].get("status") == "superseded"}

    def says(src: str, rel: str) -> str:
        return "governed" if rel == "GOVERNS" and src in replaced else SAYS.get(rel, rel)

    lines = [f"{name(src)} {says(src, rel)} {name(dst)}." for src, rel, dst in edges]
    if not lines:  # a single anchor without a target: there is no path to state
        lines = [f"The question is about {name(node_id)}." for node_id in compilation["anchors"]]
    return "\n".join(lines) + "\n"


def graph_draft(compilation: Mapping[str, Any]) -> str:
    """The graph's own answer, with no model (P12.5, arm I): the best candidate first, as a
    sentence the verifier can check, then the facts that connect it. With no grounded path it
    abstains; with anchors that do not connect, it names them."""
    status = compilation["status"]
    if status not in (Status.GROUNDED, Status.UNCONNECTED):
        return f"{ABSTENTION}.\n"
    aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
    labels = {
        n["id"]: next((x for x in n["labels"] if x != "Entity"), "Node")
        for n in compilation["nodes"]
    }

    def name(node_id: str) -> str:
        return f"{labels.get(node_id, 'Node')} {node_id} [{aliases[node_id]}]"

    lead = []
    if compilation["candidates"]:
        best, anchor = compilation["candidates"][0]["id"], compilation["anchors"][0]
        if compilation["intent"] == "causal":
            lead = [f"{name(best)} caused {name(anchor)}."]
        else:
            lead = [f"The answer is {name(best)}."]
    body = stub_answer({**compilation, "status": Status.GROUNDED})
    return "\n".join(lead) + ("\n" if lead else "") + body


# P12.6: how a constrained answer is laid out. The citations a sentence may use are limited to the
# aliases of this prompt; that prevents unknown ids, not false sentences, so the verifier still
# checks every sentence.
STRUCTURE = (
    'Reply in JSON: {"abstain": true} if the facts do not answer the question, otherwise '
    '{"abstain": false, "sentences": [{"text": "...", "cites": ["N..."]}]}. Each text is one short '
    'sentence in plain words, not a copied fact line, for example "PR pr-1 modified Config cfg-a."'
)
_ALIAS = re.compile(r"\[(N\d+(?:\s*[,;]\s*N\d+)*)\]")


def answer_schema(compilation: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON schema for a constrained answer to this prompt (Ollama's `format` field)."""
    aliases = sorted(compilation["aliases"])
    sentence = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "cites": {"type": "array", "items": {"type": "string", "enum": aliases}},
        },
        "required": ["text", "cites"],
    }
    return {
        "type": "object",
        "properties": {
            "abstain": {"type": "boolean"},
            "sentences": {"type": "array", "items": sentence, "maxItems": 6},
        },
        "required": ["abstain"],
    }


def from_structured(text: str, compilation: Mapping[str, Any]) -> str:
    """Turn a constrained reply into cited sentences. A reference that is not in the prompt is
    removed; a reply that does not parse falls back to the graph's own draft (P12.5)."""
    try:
        data = json.loads(text)
        if data.get("abstain"):
            return f"{ABSTENTION}.\n"
        sentences = data["sentences"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return graph_draft(compilation)
    known = set(compilation["aliases"])

    def keep(match: re.Match[str]) -> str:
        ids = [a for a in re.findall(r"N\d+", match[1]) if a in known]
        return f"[{', '.join(ids)}]" if ids else ""

    lines = []
    for s in sentences if isinstance(sentences, list) else []:
        body = _ALIAS.sub(keep, str(s.get("text", ""))).strip()
        cites = [c for c in s.get("cites", []) if c in known]
        if not _ALIAS.search(body) and cites:
            body = body.rstrip(".") + f" [{', '.join(cites)}]."
        if body:
            lines.append(body)
    return "\n".join(lines) + "\n" if lines else f"{ABSTENTION}.\n"


def prompt_for(context: str, question: str) -> str:
    """The prompt every arm sends: the shared instruction, the arm's context, the question."""
    return f"{SHARED_INSTRUCTION}\n\n{context.rstrip()}\n\nQuestion: {question}\nAnswer:"


def build_prompt(compilation: Mapping[str, Any]) -> str:
    return prompt_for(f"{CITATIONS}\n\n{compilation['ir']}", compilation["question"])


def ollama_host() -> str | None:
    """Return the address in OLLAMA_HOST, or None if it is not set."""
    host = os.environ.get("OLLAMA_HOST", "").strip().rstrip("/")
    if not host:
        return None
    return host if "://" in host else f"http://{host}"


def _request(url: str, body: Mapping[str, Any] | None, timeout: float) -> dict[str, Any]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


@dataclass(frozen=True)
class Generation:
    """One model call, with the counts and timings the benchmark reports."""

    text: str
    model: str
    prompt_tokens: int  # Ollama's prompt_eval_count: tokens the model read
    output_tokens: int  # eval_count
    ttft_ms: float  # client-side, from sending the request to the first non-empty token
    total_ms: float  # client-side, the whole call
    load_ms: float  # time Ollama spent loading the model, reported by the server


def generate(
    prompt: str,
    *,
    model: str | None = None,
    timeout: float = 300,
    schema: Mapping[str, Any] | None = None,
) -> Generation:
    """Stream one answer from Ollama, in the JSON schema if one is given (P12.6). Raises
    AnswererUnavailable if OLLAMA_HOST is not usable."""
    host = ollama_host()
    if host is None:
        raise AnswererUnavailable("OLLAMA_HOST is not set")
    model = model or os.environ.get("RELATEPACK_MODEL") or DEFAULT_MODEL
    body = {"model": model, "prompt": prompt, "stream": True, "options": OPTIONS}
    if schema is not None:
        body["format"] = dict(schema)
    try:
        _request(f"{host}/api/version", None, 2)
        request = urllib.request.Request(
            f"{host}/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        parts, first, last = [], None, {}
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for line in response:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise AnswererUnavailable(f"Ollama refused {model}: {chunk['error']}")
                if chunk.get("response"):
                    first = first or time.perf_counter()
                    parts.append(chunk["response"])
                if chunk.get("done"):
                    last = chunk
        ended = time.perf_counter()
    except urllib.error.HTTPError as error:
        raise AnswererUnavailable(f"Ollama refused {model}: {error}") from error
    except (OSError, ValueError, KeyError, http.client.HTTPException) as error:
        raise AnswererUnavailable(f"Ollama at {host} did not answer: {error}") from error
    if not last:
        # The stream ended without its final message: the answer and its counts are incomplete.
        raise AnswererUnavailable(f"Ollama at {host} stopped before finishing the answer")
    return Generation(
        text="".join(parts).strip() + "\n",
        model=model,
        prompt_tokens=int(last.get("prompt_eval_count", 0)),
        output_tokens=int(last.get("eval_count", 0)),
        ttft_ms=round(((first or ended) - started) * 1000, 1),
        total_ms=round((ended - started) * 1000, 1),
        load_ms=round(last.get("load_duration", 0) / 1e6, 1),
    )


def ollama_answer(compilation: Mapping[str, Any], *, timeout: float = 300) -> str:
    """Ask the model in RELATEPACK_MODEL. Raises AnswererUnavailable if OLLAMA_HOST is not usable."""
    return generate(build_prompt(compilation), timeout=timeout).text


# Any server that speaks the OpenAI chat API: llama.cpp, LM Studio, vLLM, Jan, and Ollama's own
# /v1. RELATEPACK_ENDPOINT is its base address, such as http://localhost:11434/v1.
def openai_endpoint() -> str | None:
    """Return the address in RELATEPACK_ENDPOINT, or None if it is not set."""
    endpoint = os.environ.get("RELATEPACK_ENDPOINT", "").strip().rstrip("/")
    return endpoint or None


def openai_forward(
    body: Mapping[str, Any], *, endpoint: str, timeout: float = 300
) -> dict[str, Any]:
    """Send one chat request, unchanged except that it never streams, and return the reply.
    RELATEPACK_API_KEY is sent as a bearer token when set; local servers need none."""
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("RELATEPACK_API_KEY", "").strip():
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps({**body, "stream": False}).encode()
    request = urllib.request.Request(f"{endpoint}/chat/completions", data, headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise AnswererUnavailable(f"{endpoint} refused the request: {error}") from error
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise AnswererUnavailable(f"{endpoint} did not answer: {error}") from error


def openai_generate(
    prompt: str,
    *,
    endpoint: str,
    model: str | None = None,
    timeout: float = 300,
    schema: Mapping[str, Any] | None = None,
) -> Generation:
    """One answer from an OpenAI-compatible server, with the same settings as generate():
    temperature 0 and a fixed seed (servers that do not support a seed ignore it). A schema is sent
    as response_format; a server that refuses it is asked again without one."""
    model = model or os.environ.get("RELATEPACK_MODEL") or DEFAULT_MODEL
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "seed": 0,
    }
    started = time.perf_counter()
    if schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": dict(schema)},
        }
    try:
        reply = openai_forward(body, endpoint=endpoint, timeout=timeout)
    except AnswererUnavailable:
        if schema is None:
            raise
        body.pop("response_format")
        reply = openai_forward(body, endpoint=endpoint, timeout=timeout)
    ended = time.perf_counter()
    try:
        text = str(reply["choices"][0]["message"]["content"] or "")
    except (KeyError, IndexError, TypeError) as error:
        raise AnswererUnavailable(f"{endpoint} sent a reply without an answer") from error
    usage = reply.get("usage") or {}
    total = round((ended - started) * 1000, 1)
    return Generation(
        text=text.strip() + "\n",
        model=str(reply.get("model") or model),
        prompt_tokens=int(usage.get("prompt_tokens", 0)),
        output_tokens=int(usage.get("completion_tokens", 0)),
        ttft_ms=total,  # not streamed: the first token arrives with the whole answer
        total_ms=total,
        load_ms=0.0,
    )


def default_model() -> str:
    """The model in RELATEPACK_MODEL, or the default."""
    return os.environ.get("RELATEPACK_MODEL") or DEFAULT_MODEL
