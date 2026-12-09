"""D2, the Relate documentation graph: the pinned file, the build and compiling on it."""

import time

import pytest
import relate

from relatepack import d2
from relatepack.compiler import compile_question
from relatepack.cypher import run_script
from relatepack.verifier import verify

pytestmark = pytest.mark.skipif(
    not d2.SOURCE.exists(), reason="data/external/d2/graph.cypher is missing"
)


def test_prepare_adds_what_the_compiler_needs():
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


def test_a_changed_file_is_refused(tmp_path):
    changed = tmp_path / "graph.cypher"
    changed.write_bytes(d2.SOURCE.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="D2 has changed"):
        d2.build(changed, tmp_path / "d2.rl")


@pytest.fixture(scope="module")
def d2_store(tmp_path_factory):
    path = tmp_path_factory.mktemp("d2") / "d2_docs.rl"
    counts = d2.build(store=path)
    assert counts == {"nodes": 4319, "rels": 9521, "renamed_ids": 22}
    with pytest.raises(FileExistsError):
        d2.build(store=path)
    db = relate.connect(str(path), read_only=True)
    yield db
    db.close()


@pytest.mark.parametrize(
    ("question", "anchor", "target"),
    [
        (
            "How do I create a vector index?",
            "guides/cypher/vector-search#create-a-vector-index",
            None,
        ),
        ("Which flags does relate query have?", "reference/cli/query", "Flag"),
        ("What is hybrid search?", "reference/cypher/search#hybrid-search", None),
    ],
)
def test_compiles_quickly_and_the_stub_answer_holds(d2_store, question, anchor, target):
    started = time.perf_counter()
    compilation = compile_question(d2_store, question, max_tokens=450)
    # Around D2's hubs, a quantified path pattern once took minutes (L-022).
    assert time.perf_counter() - started < 10
    result = compilation.result
    assert compilation.stats.default_profile
    assert anchor in result.anchors
    assert result.query.target == target
    assert result.used <= 450
    report = verify(
        f"{result.anchors[0]} [{next(iter(result.citations))}] is here.", compilation.to_json()
    )
    assert report.findings


def test_ordinary_words_are_not_names(d2_store):
    # "command" and "related" are also ids or section names in D2.
    compilation = compile_question(
        d2_store, "Which page documents the clone command?", max_tokens=450
    )
    assert "command" not in compilation.result.anchors
    related = compile_question(
        d2_store, "How are hybrid search and full-text search related?", max_tokens=450
    )
    assert not any(a.endswith("#related") for a in related.result.anchors)
