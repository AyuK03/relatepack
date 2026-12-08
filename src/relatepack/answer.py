"""Answer a compiled prompt: a deterministic stub for tests and CI, or a local Ollama model."""

import json
import os
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any

from relatepack.packer import Status
from relatepack.verifier import ABSTENTION

DEFAULT_MODEL = "qwen2.5:3b"
INSTRUCTIONS = f"""\
Answer the question using only the facts below. Each fact is a relationship between two entities.
Write short sentences. Put the [N...] reference of every entity you mention right after its name.
If the facts do not answer the question, reply exactly: {ABSTENTION}.
Example: PR pr-1 [N111] modified Config cfg-a [N222]."""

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


def build_prompt(compilation: Mapping[str, Any]) -> str:
    return f"{INSTRUCTIONS}\n\n{compilation['ir']}\nQuestion: {compilation['question']}\nAnswer:"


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


def ollama_answer(compilation: Mapping[str, Any], *, timeout: float = 300) -> str:
    """Ask the model in RELATEPACK_MODEL. Raises AnswererUnavailable if OLLAMA_HOST is not usable."""
    host = ollama_host()
    if host is None:
        raise AnswererUnavailable("OLLAMA_HOST is not set")
    model = os.environ.get("RELATEPACK_MODEL") or DEFAULT_MODEL
    body = {
        "model": model,
        "prompt": build_prompt(compilation),
        "stream": False,
        "options": {"temperature": 0, "seed": 0},
    }
    try:
        _request(f"{host}/api/version", None, 2)
        reply = _request(f"{host}/api/generate", body, timeout)
        return reply["response"].strip() + "\n"
    except urllib.error.HTTPError as error:
        raise AnswererUnavailable(f"Ollama refused {model}: {error}") from error
    except (OSError, ValueError, KeyError) as error:
        raise AnswererUnavailable(f"Ollama at {host} did not answer: {error}") from error
