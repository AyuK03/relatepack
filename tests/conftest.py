import json

import pytest
import relate

from relatepack import d2
from relatepack.baselines import arms as baseline
from relatepack.baselines.index import build_index
from relatepack.cypher import FIXTURE, open_fixture, run_script
from relatepack.datasets import Dataset


@pytest.fixture
def seed_db():
    db = open_fixture()
    yield db
    db.close()


@pytest.fixture(scope="session")
def d2_build(tmp_path_factory):
    """Build D2 once per test run (about 2 s): the store's path and the counts the build returned."""
    if not d2.SOURCE.exists():
        pytest.skip("data/external/d2/graph.cypher is missing")
    path = tmp_path_factory.mktemp("d2") / "d2_docs.rl"
    return path, d2.build(store=path)


def fake_vector(text: str) -> list[float]:
    """A deterministic stand-in for an embedding: letter counts."""
    low = text.lower()
    return [float(low.count(c)) + 0.01 for c in "abcdefghijklmnopqrstuvwxyz0123456789"]


@pytest.fixture(scope="module")
def bench_dataset(tmp_path_factory):
    """The seed graph as a store file, three questions and a chunk index with fake embeddings."""
    folder = tmp_path_factory.mktemp("bench")
    store = folder / "seed.rl"
    db = relate.connect(str(store))
    run_script(db, FIXTURE.read_text("utf-8"))
    db.close()
    questions = folder / "questions.jsonl"
    rows = [
        ("q-1", "dev", "two_hop", "Which PR caused INC-88?", ["pr-412"], False, True),
        ("q-2", "dev", "one_hop", "Who owns checkout-api?", ["team-payments"], False, None),
        ("q-3", "dev", "negative", "Which PR added GraphQL to checkout-api?", [], True, None),
    ]
    questions.write_text(
        "".join(
            json.dumps(
                {
                    "id": i,
                    "split": s,
                    "group": g,
                    "question": text,
                    "gold_node_ids": gold,
                    "expects_abstain": neg,
                    "needs_chain": chain,
                }
            )
            + "\n"
            for i, s, g, text, gold, neg, chain in rows
        )
    )
    ds = Dataset("T", store, questions, True)
    info = build_index(
        ds,
        embedder=lambda texts: [fake_vector(t) for t in texts],
        model="fake",
        pause=0,
        out=folder / "t_chunks.rl",
    )
    assert info["chunks"] > 10
    return ds, folder / "t_chunks.rl"


@pytest.fixture
def bench_sources(bench_dataset):
    ds, chunk_store = bench_dataset
    store = relate.connect(str(ds.store), read_only=True)
    chunks = relate.connect(str(chunk_store), read_only=True, preview="hybrid-search")
    yield baseline.Sources(store, chunks, embedder=fake_vector)
    store.close()
    chunks.close()
