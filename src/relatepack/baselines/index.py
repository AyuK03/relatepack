"""Build a dataset's baseline index: a Relate store of chunks with vector and full-text indexes.

    uv run python -m relatepack.baselines index D2

Embeddings are written to a cache file batch by batch, with a pause between batches to keep a
laptop cool, so a stopped build resumes where it left off; a cached vector is reused only for the
same model and the same chunk text. The store is then built into a temporary path and moved into
place only when complete. Its :IndexInfo node records the embedding model and the source store's
content, so a stale index is refused rather than used.
"""

import hashlib
import json
import shutil
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import relate

from relatepack.baselines.chunks import Chunk, read_chunks
from relatepack.baselines.embed import DOCUMENT, EMBED_MODEL, embed
from relatepack.datasets import Dataset
from relatepack.store import open_store

BATCH = 16
PAUSE_S = 2.0  # between embedding batches
Embedder = Callable[[Sequence[str]], list[list[float]]]


def chunks_hash(chunks: Sequence[Chunk]) -> str:
    digest = hashlib.sha256()
    for c in chunks:
        digest.update(f"{c.id}\0{c.text}\0".encode())
    return digest.hexdigest()


def _key(model: str, chunk: Chunk) -> str:
    return hashlib.sha256(f"{model}\0{chunk.id}\0{chunk.text}".encode()).hexdigest()


def cached_vectors(
    chunks: Sequence[Chunk],
    cache: Path,
    embedder: Embedder,
    model: str,
    *,
    pause: float = PAUSE_S,
    progress: Callable[[int, int], None] | None = None,
) -> list[list[float]]:
    """Embed the chunks, reusing and extending the cache file, one batch at a time."""
    known: dict[str, list[float]] = {}
    if cache.exists():
        for line in cache.read_text("utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:  # a line cut off when the build was stopped: embed it again
                continue
            known[row["key"]] = row["v"]
    todo = [c for c in chunks if _key(model, c) not in known]
    cache.parent.mkdir(parents=True, exist_ok=True)
    with cache.open("a", encoding="utf-8") as f:
        if cache.stat().st_size and not cache.read_bytes().endswith(b"\n"):
            f.write("\n")
        for start in range(0, len(todo), BATCH):
            batch = todo[start : start + BATCH]
            for chunk, vector in zip(batch, embedder([c.text for c in batch]), strict=True):
                known[_key(model, chunk)] = vector
                f.write(json.dumps({"key": _key(model, chunk), "v": vector}) + "\n")
            f.flush()
            if progress:
                progress(len(chunks) - len(todo) + start + len(batch), len(chunks))
            if pause and start + BATCH < len(todo):
                time.sleep(pause)
    return [known[_key(model, c)] for c in chunks]


def build_index(
    dataset: Dataset,
    *,
    embedder: Embedder | None = None,
    model: str = EMBED_MODEL,
    out: Path | None = None,
    pause: float = PAUSE_S,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, object]:
    embedder = embedder or (lambda texts: embed([DOCUMENT + t for t in texts], model=model))
    out = out or dataset.chunk_store
    source = open_store(dataset.store)
    try:
        chunks = read_chunks(source)
    finally:
        source.close()
    cache = out.with_name(out.stem + ".vectors.jsonl")
    vectors = cached_vectors(chunks, cache, embedder, model, pause=pause, progress=progress)
    dims = len(vectors[0]) if vectors else 0
    tmp = out.with_name(out.stem + ".building" + out.suffix)  # Relate needs the .rl suffix
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.unlink(missing_ok=True)
    db = relate.connect(str(tmp))
    try:
        rows = [{"id": c.id, "text": c.text, "e": v} for c, v in zip(chunks, vectors, strict=True)]
        for start in range(0, len(rows), 500):
            db.execute(
                "UNWIND $rows AS r CREATE (:Chunk {id: r.id, text: r.text, embedding: r.e})",
                {"rows": rows[start : start + 500]},
            )
        db.execute("CREATE CONSTRAINT chunk_id IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS UNIQUE")
        db.execute(
            "CREATE VECTOR INDEX chunk_vec IF NOT EXISTS FOR (c:Chunk) ON (c.embedding) "
            f"OPTIONS {{indexConfig: {{`vector.dimensions`: {dims:d}, "
            "`vector.similarity_function`: 'cosine'}}"
        )
        db.execute("CREATE FULLTEXT INDEX chunk_text IF NOT EXISTS FOR (c:Chunk) ON EACH [c.text]")
        info = {"dataset": dataset.name, "model": model, "chunks": len(chunks), "dims": dims}
        info["chunks_sha256"] = chunks_hash(chunks)
        db.execute("CREATE (:IndexInfo $info)", {"info": info})
    finally:
        db.close()
    if out.exists():
        shutil.rmtree(out) if out.is_dir() else out.unlink()
    tmp.rename(out)
    return info


def check_index(dataset: Dataset, db: relate.Connection) -> dict[str, object]:
    """Return the index's info, or raise ValueError if it was built from other data."""
    rows = db.execute("MATCH (i:IndexInfo) RETURN properties(i) AS info").fetchall()
    if len(rows) != 1:
        raise ValueError(f"{dataset.chunk_store} has no index info; rebuild it")
    info = dict(rows[0]["info"])
    source = open_store(dataset.store)
    try:
        current = chunks_hash(read_chunks(source))
    finally:
        source.close()
    if info.get("chunks_sha256") != current:
        raise ValueError(f"{dataset.chunk_store} is stale: {dataset.store} changed; rebuild it")
    return info
