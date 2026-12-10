"""Embeddings from a local Ollama model, for the vector baselines (D-046)."""

import json
import urllib.error
import urllib.request
from collections.abc import Sequence

from relatepack.answer import AnswererUnavailable, ollama_host

EMBED_MODEL = "nomic-embed-text"
# nomic-embed-text expects a task prefix on every input.
DOCUMENT, QUERY = "search_document: ", "search_query: "


def embed(
    texts: Sequence[str], *, model: str = EMBED_MODEL, timeout: float = 600
) -> list[list[float]]:
    host = ollama_host()
    if host is None:
        raise AnswererUnavailable("OLLAMA_HOST is not set")
    body = json.dumps({"model": model, "input": list(texts), "truncate": True}).encode()
    request = urllib.request.Request(
        f"{host}/api/embed", body, {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            vectors = json.load(response)["embeddings"]
    except (OSError, ValueError, KeyError, urllib.error.HTTPError) as error:
        raise AnswererUnavailable(
            f"Ollama at {host} did not embed with {model}: {error}"
        ) from error
    if len(vectors) != len(texts):
        raise AnswererUnavailable(f"{model} returned {len(vectors)} vectors for {len(texts)} texts")
    return vectors
