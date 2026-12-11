"""D2, the Relate documentation graph: the pinned file, the build and compiling on it."""

import json
import statistics
import time
from itertools import combinations
from pathlib import Path

import pytest
import relate

from relatepack import d2
from relatepack.compiler import BridgeSearch, compile_question
from relatepack.cypher import read_graph, run_script
from relatepack.graph import Subgraph
from relatepack.intent import TimeRule
from relatepack.packer import shortest_bridge
from relatepack.time_order import PathRule
from relatepack.verifier import verify

D2_QUESTIONS = Path(__file__).resolve().parents[1] / "eval" / "questions" / "d2.jsonl"

pytestmark = pytest.mark.skipif(
    not d2.SOURCE.exists(), reason="data/external/d2/graph.cypher is missing"
)


def test_prepare_and_hash_guard(tmp_path, subtests):
    with subtests.test("prepare adds what compiler needs"):
        db = relate.connect(":memory:")
        run_script(
            db,
            """
            CREATE (:Page {id: 'clone', title: 'relate clone', description: 'Copy a store'});
            CREATE (:Term {id: 'clone', term: 'clone', short: 'A copy'});
            CREATE (:Section {id: 'p#a', heading: 'Usage'});
            MATCH (p:Page), (t:Term) CREATE (p)-[:USES_TERM]->(t);
            """,
        )
        assert d2.prepare(db) == {"nodes": 3, "rels": 1, "renamed_ids": 1}
        rows = db.execute(
            "MATCH (n:Entity) RETURN n.id AS id, n.name AS name, n.summary AS summary ORDER BY id"
        ).fetchall()
        assert [tuple(r.values()) for r in rows] == [
            ("p#a", "Usage", None),
            ("page:clone", "relate clone", "Copy a store"),
            ("term:clone", "clone", "A copy"),
        ]
        with pytest.raises(relate.IntegrityError):
            db.execute("CREATE (:Entity {id: 'p#a'})")

    with subtests.test("changed file refused"):
        changed = tmp_path / "graph.cypher"
        changed.write_bytes(d2.SOURCE.read_bytes() + b"\n")
        with pytest.raises(ValueError, match="D2 has changed"):
            d2.build(changed, tmp_path / "d2.rl")


@pytest.fixture(scope="module")
def d2_store(d2_build):
    path, counts = d2_build
    assert counts == {"nodes": 4319, "rels": 9521, "renamed_ids": 22}
    with pytest.raises(FileExistsError):
        d2.build(store=path)
    db = relate.connect(str(path), read_only=True)
    yield db
    db.close()


COMPILES_QUICKLY_AND_THE_STUB_ANSWER_HOLDS = [
    (
        "How do I create a vector index?",
        "guides/cypher/vector-search#create-a-vector-index",
        None,
    ),
    ("Which flags does relate query have?", "reference/cli/query", "Flag"),
    ("What is hybrid search?", "reference/cypher/search#hybrid-search", None),
]


def test_d2_compile_and_ordinary_words(d2_store, subtests):
    for question, anchor, target in COMPILES_QUICKLY_AND_THE_STUB_ANSWER_HOLDS:
        with subtests.test("compiles quickly", question=question):
            started = time.perf_counter()
            compilation = compile_question(d2_store, question, max_tokens=450)
            assert time.perf_counter() - started < 10
            result = compilation.result
            assert compilation.stats.default_profile
            assert anchor in result.anchors
            assert result.query.target == target
            assert result.used <= 450
            report = verify(
                f"{result.anchors[0]} [{next(iter(result.citations))}] is here.",
                compilation.to_json(),
            )
            assert report.findings

    with subtests.test("ordinary words are not names"):
        compilation = compile_question(
            d2_store, "Which page documents the clone command?", max_tokens=450
        )
        assert "command" not in compilation.result.anchors
        related = compile_question(
            d2_store, "How are hybrid search and full-text search related?", max_tokens=450
        )
        assert not any(a.endswith("#related") for a in related.result.anchors)


def test_every_d2_question_compiles_within_2_seconds_and_relate_finds_the_paths(d2_store):
    """The benchmark questions: each compiles in under 2 s on the reference laptop, and every
    bridge Relate finds, between the anchors and between the ends of each gold chain, is the one
    the Python search finds over the same nodes (L-026)."""
    questions = [json.loads(line) for line in D2_QUESTIONS.read_text("utf-8").splitlines()]
    times, pairs = {}, 0
    for q in questions:
        started = time.perf_counter()
        compilation = compile_question(d2_store, q["question"], max_tokens=450)
        times[q["id"]] = time.perf_counter() - started
        assert compilation.stats.python_fallbacks == 0, q["id"]
        # D2 gets the generic profile: every relationship type, no time rule.
        rule = PathRule.build(Subgraph(), compilation.result.anchors, TimeRule.NONE)
        search = BridgeSearch(d2_store, rule, None, Subgraph())
        ends = [tuple(sorted((q["gold_chain"][0], q["gold_chain"][-1])))] if q["gold_chain"] else []
        for a, b in [*combinations(sorted(compilation.result.anchors), 2), *ends]:
            pairs += 1
            found, settled = search.shortest(a, b)
            assert settled
            expected = shortest_bridge(read_graph(d2_store, search.near(a, b)), a, b, rule=rule)
            assert (found and [e.key for e in found.edges]) == (
                expected and [e.key for e in expected.edges]
            ), (q["id"], a, b)
    slowest = max(times, key=times.get)
    print(
        f"median {statistics.median(times.values()):.3f} s, slowest {slowest} {times[slowest]:.3f} s"
    )
    assert times[slowest] < 2, (slowest, times[slowest])
    assert pairs == 41  # 13 anchor pairs and 28 gold-chain ends
