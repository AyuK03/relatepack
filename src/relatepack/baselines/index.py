"""Build a dataset's baseline index: a Relate store of chunks with vector and full-text indexes.

    uv run python -m relatepack.baselines index D2

The store is rebuilt from scratch into a temporary path and moved into place only when complete.
Its :IndexInfo node records the embedding model and the source store's content, so a stale index is
refused rather than used.
"""

import hashlib
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

import relate

from relatepack.baselines.chunks import Chunk, read_chunks
from relatepack.baselines.embed import DOCUMENT, EMBED_MODEL, embed
from relatepack.datasets import Dataset
from relatepack.store import open_store

BATCH = 64
Embedder = Callable[[Sequence[str]], list[list[float]]]


def chunks_hash(chunks: Sequence[Chunk]) -> str:
    digest = hashlib.sha256()
    for c in chunks:
        digest.update(f"{c.id}\0{c.text}\0".encode())
    return digest.hexdigest()


def build_index(
    dataset: Dataset,
    *,
    embedder: Embedder | None = None,
    model: str = EMBED_MODEL,
    out: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, object]:
    embedder = embedder or (lambda texts: embed([DOCUMENT + t for t in texts], model=model))
    out = out or dataset.chunk_store
    source = open_store(dataset.store)
    try:
        chunks = read_chunks(source)
    finally:
        source.close()
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), BATCH):
        vectors += embedder([c.text for c in chunks[start : start + BATCH]])
        if progress:
            progress(min(start + BATCH, len(chunks)), len(chunks))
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
