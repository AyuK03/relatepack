import itertools
import json
import random
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
import relate
from test_bridges import AGAINST, FOLLOW, random_graph

from relatepack.compiler import (
    BridgeSearch,
    Stats,
    compile_question,
    expand,
    match_anchors,
    match_text,
    profile_for_store,
    read_timeline,
    resolve_anchors,
)
from relatepack.cypher import open_fixture, plain, read_graph, write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, TimeRule, default_profile
from relatepack.packer import Status, find_bridges, pack
from relatepack.render import make_aliases
from relatepack.time_order import PathRule
from relatepack.verifier import verify


def store(graph):
    db = relate.connect(":memory:")
    write_graph(db, graph)
    return db


def aliases_of(data):
    return {v: k for k, v in data["aliases"].items()}


class FakeSearch:
    def __init__(self, hits):
        self.hits, self.calls = hits, 0

    def top(self, question, k):
        self.calls += 1
        return [{"id": h, "text": "", "score": 1.0} for h in self.hits[:k]]


NAMED = [
    ("Why did checkout-api return 504s after PR 412?", ("pr-412", "svc-checkout")),
    ("Did PR-415 fix inc-88?", ("INC-88", "pr-415")),
    ("What is jwt_ttl, and who reads it?", ("cfg-jwt-ttl",)),
    ("What does the payments team own?", ("team-payments",)),
    ("Who runs Session-Cache's hosts?", ("svc-cache",)),
    ("Is session-cache-v2 down?", ()),
    ("Was the PR, 412 lines long, merged?", ()),
    ("", ()),
]
BY_TEXT = [  # D-024: question, anchors, anchor found by text, a warning
    ("What caused the 504 spike at checkout?", ("INC-88",), "INC-88", "found by its text"),
    ("Did PR 412 cause the 504 spike at checkout?", ("INC-88", "pr-412"), "INC-88", "its text"),
    ("Which PR caused the empty search results?", (), None, "several match about equally"),
    ("Why did the auth token change break things?", (), None, "several match about equally"),
    ("Is session-cache-v2 down?", (), None, "not found in the store: session-cache-v2"),
    ("Did pr-999 break the 504 spike at checkout?", ("INC-88",), "INC-88", "store: pr-999"),
    ("Why is the sky blue?", (), None, "no entity in the question was found"),
    ("Is the full-text spike at checkout a 504?", ("INC-88",), "INC-88", "found by its text"),
]


def test_schema_and_anchor_resolution(seed_db, monkeypatch, tmp_path, subtests):
    # Fixture schema and unique node IDs.
    with subtests.test("fixture covers D1 schema"):
        rows = seed_db.execute(
            "MATCH (a:Entity)-[r]->(b:Entity) UNWIND labels(a) AS la UNWIND labels(b) AS lb "
            "WITH la, type(r) AS rel, lb WHERE la <> 'Entity' AND lb <> 'Entity' "
            "RETURN DISTINCT la, rel, lb ORDER BY la, rel, lb"
        ).fetchall()
        assert {(r["la"], r["rel"], r["lb"]) for r in rows} == {
            ("PR", "MODIFIED", "Config"),
            ("PR", "MODIFIED", "Service"),
            ("Service", "DEPENDS_ON", "Service"),
            ("Service", "READS", "Config"),
            ("Incident", "AFFECTED", "Service"),
            ("Incident", "CAUSED_BY", "PR"),
            ("Incident", "CAUSED_BY", "Config"),
            ("Incident", "RESOLVED_BY", "PR"),
            ("ADR", "GOVERNS", "Service"),
            ("ADR", "GOVERNS", "Config"),
            ("ADR", "SUPERSEDES", "ADR"),
            ("Team", "OWNS", "Service"),
        }
        counts = seed_db.execute(
            "MATCH (n) RETURN count(n) AS nodes, count(n.id) AS ids, "
            "count(DISTINCT n.id) AS distinct_ids"
        ).fetchall()[0]
        entities = seed_db.execute("MATCH (n:Entity) RETURN count(n) AS c").fetchall()[0]["c"]
        assert set(counts.values()) == {entities}
        with pytest.raises(relate.IntegrityError):
            seed_db.execute("CREATE (:Entity:PR {id: 'INC-88'})")

    # Anchor matching by exact name (case, length, ambiguity, limit).
    for question, expected in NAMED:
        with subtests.test("named anchor", question=question):
            assert resolve_anchors(seed_db, question)[0] == expected

    with subtests.test("name ambiguity and anchor cap"):
        db = store(
            Subgraph(
                [
                    Node("s1", ("Service",), {"name": "auth"}),
                    Node("s2", ("Service",), {"name": "auth gateway"}),
                    Node("s3", ("Service",), {"name": "Auth Gateway"}),
                ]
            )
        )
        assert resolve_anchors(db, "Is Auth up?") == (("s1",), ())
        assert resolve_anchors(db, "Is auth up?")[0] == ()
        anchors, warnings = resolve_anchors(db, "Is the auth gateway up?")
        assert anchors == ("s2",) and "s2, s3" in warnings[0]

        anchors, warnings = resolve_anchors(
            seed_db, "Compare search-api, INC-91, PR 420 and INC-88"
        )
        assert anchors == ("INC-91", "pr-420", "svc-search") and "ignored INC-88" in warnings[0]

    # Anchor matching by full-text search fallback.
    for question, anchors, by_text, warning in BY_TEXT:
        with subtests.test("text anchor", question=question):
            matches, warnings = match_anchors(seed_db, question)
            assert tuple(sorted(m.id for m in matches)) == anchors
            assert [m.id for m in matches if m.by == "full_text"] == ([by_text] if by_text else [])
            assert any(warning in w for w in warnings) if warning else warnings == ()

    with subtests.test("text index requirements and match metadata"):
        db = store(Subgraph([Node("INC-1", ("Incident",), {"summary": "504 spike at checkout"})]))
        assert match_anchors(db, "What caused the 504 spike at checkout?") == (
            (),
            ("the store has no full-text index on :Entity, so only exact names were matched",),
        )
        assert match_text(seed_db, "which PR caused it")[0] is None

        data = compile_question(seed_db, "What caused the 504 spike at checkout?", max_tokens=450)
        data = data.to_json()
        assert data["anchor_matches"] == [
            {"id": "INC-88", "by": "full_text", "words": ["504", "spike", "checkout"]}
        ]
        assert data["anchors"] == ["INC-88"]

    # Hybrid search fallback and budget truncation (state-mutating monkeypatch last).
    with subtests.test("anchors by hybrid search"):
        search = FakeSearch(["svc-cache", "svc-checkout"])
        named = compile_question(seed_db, "Which PR caused INC-88?", max_tokens=450, search=search)
        assert named.result.anchors == ("INC-88",) and search.calls == 0
        vague = compile_question(
            seed_db, "Why are tokens expiring too soon?", max_tokens=450, search=search
        )
        assert vague.result.anchors == ("svc-cache", "svc-checkout")
        assert [m.by for m in vague.matches] == ["hybrid", "hybrid"]
        assert any("hybrid search" in w for w in vague.warnings)
        offline = compile_question(seed_db, "Why are tokens expiring too soon?", max_tokens=450)
        assert offline.result.anchors == ()

        long = "a long description of this document " * 3
        ids = [f"doc-{i}" for i in range(8)]
        docs = store(
            Subgraph(
                [Node(i, ("Doc",), {"name": i, "summary": long}) for i in ids],
                [Edge(a, "LINKS_TO", b) for a, b in itertools.pairwise(ids)],
            )
        )
        search = FakeSearch(["doc-0", "doc-2", "doc-4"])
        guessed = compile_question(docs, "Which document is it?", max_tokens=150, search=search)
        assert guessed.result.anchors in {("doc-0", "doc-2"), ("doc-0",)}
        assert guessed.result.used <= 150
        assert any(w.startswith("dropped search anchor doc-4") for w in guessed.warnings)
        both = compile_question(
            docs, "How are doc-0 and doc-4 linked?", max_tokens=150, search=search
        )
        assert both.result.anchors == ("doc-0", "doc-4") and both.result.used > 150

        ids = ("doc-a", "doc-b", "doc-c", "lone-answer")
        docs = store(
            Subgraph(
                [Node(i, ("Doc",), {"name": i}) for i in ids],
                [Edge("doc-a", "LINKS_TO", "doc-b"), Edge("doc-b", "LINKS_TO", "doc-c")],
            )
        )
        search = FakeSearch(list(ids))
        guessed = compile_question(docs, "Which document says so?", max_tokens=450, search=search)
        assert "lone-answer" not in guessed.result.anchors
        assert "lone-answer" in guessed.result.citations.values()
        named = compile_question(docs, "What links to doc-b?", max_tokens=450, search=search)
        assert "lone-answer" not in named.result.citations.values()

        from relatepack import search as search_module
        from relatepack.datasets import Dataset

        assert search_module.search_for("fixture", "Which PR?") == (None, None)
        path = tmp_path / "x.rl"
        path.write_text("")
        chunks = tmp_path / "x_chunks.rl"
        monkeypatch.setattr(
            search_module, "DATASETS", {"X": Dataset("X", path, tmp_path / "q", False)}
        )
        monkeypatch.setattr(Dataset, "chunk_store", property(lambda self: chunks))
        assert search_module.search_for(str(path), "Which PR?") == (None, None)
        chunks.write_text("")
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
        found, note = search_module.search_for(str(path), "Which PR?")
        assert found is None and "hybrid search needs Ollama" in note


def _bridges_match(time, direction):
    rng = random.Random(5)
    types = frozenset({"CAUSED_BY", "MODIFIED", "READS"})
    stats, rerouted, missing = Stats(), 0, 0
    for i in range(60):
        graph = Subgraph(*random_graph(rng))
        db = store(graph)
        try:
            anchors = ["n0", "n3", "n7"]
            edge_types = types if i % 2 else None
            timeline = read_timeline(db)
            way = {"follow": FOLLOW, "against": AGAINST} if direction else {}
            rule = PathRule.build(timeline, anchors, time, edge_types=edge_types, **way)
            found = BridgeSearch(db, rule, edge_types, timeline).all_pairs(anchors, stats)
            whole = PathRule.build(graph, anchors, time, edge_types=edge_types, **way)
            expected = find_bridges(graph, anchors, rule=whole)
            as_keys = [[e.key for e in p.edges] for p in found.paths]
            assert as_keys == [[e.key for e in p.edges] for p in expected.paths]
            assert found.missing == expected.missing
            free = find_bridges(graph, anchors, rule=PathRule(edge_types=edge_types))
            lengths = {(p.start, p.end): len(p.edges) for p in free.paths}
            rerouted += any(len(p.edges) > lengths[p.start, p.end] for p in found.paths)
            missing += bool(found.missing)
        finally:
            db.close()
    assert missing > 0
    assert stats.anchor_pairs == 180
    if time is TimeRule.CAUSE_NOT_AFTER_INCIDENT:
        assert rerouted > 0
    assert stats.relate_bridges > stats.python_fallbacks
    if time is TimeRule.NONE and not direction:
        assert stats.python_fallbacks == 0


def test_relate_bridges_and_expansion(seed_db, subtests):
    for time, direction in itertools.product(TimeRule, (False, True)):
        with subtests.test("bridges match python search", time=time.name, direction=direction):
            _bridges_match(time, direction)

    with subtests.test("python fallback on late hub PRs"):
        late = [Node(f"pr-{i}", ("PR",), {"merged_at": "2026-12-05"}) for i in range(3)]
        graph = Subgraph(
            [
                *late,
                *(Node(i) for i in ("a", "c", "d", "z")),
                Node("inc", ("Incident",), {"occurred_at": "2026-12-01"}),
            ],
            [
                *(Edge("a", "READS", n.id) for n in late),
                *(Edge(n.id, "READS", "inc") for n in late),
                Edge("a", "READS", "c"),
                Edge("c", "READS", "d"),
                Edge("d", "READS", "inc"),
                Edge("inc", "READS", "z"),
            ],
        )
        db = store(graph)
        timeline = read_timeline(db)
        rule = PathRule.build(timeline, ["a", "z"], TimeRule.CAUSE_NOT_AFTER_INCIDENT)
        stats = Stats()
        (path,) = BridgeSearch(db, rule, None, timeline).all_pairs(["a", "z"], stats).paths
        assert path.node_ids == ("a", "c", "d", "inc", "z")
        assert stats.python_fallbacks == 1

    with subtests.test("expansion keeps nearest sorted records"):
        near = expand(seed_db, "INC-88", 2)
        assert (near["INC-88"], near["svc-checkout"], near["cfg-jwt-ttl"]) == (0, 1, 2)
        assert "svc-search" not in near
        assert set(expand(seed_db, "INC-88", 2, limit=2)) == {"INC-88", "pr-415", "svc-checkout"}
        assert set(expand(seed_db, "INC-88", 4, frozenset())) == {"INC-88"}
        rng = random.Random(9)
        for _ in range(30):
            graph = Subgraph(*random_graph(rng))
            db = store(graph)
            types = rng.choice([None, frozenset({"READS", "MODIFIED"})])
            expected = {"n0": 0}
            for hop in range(1, 5):
                for node_id in [i for i, h in expected.items() if h == hop - 1]:
                    for edge in graph.edges_at(node_id):
                        if types is None or edge.rel_type in types:
                            expected.setdefault(edge.other(node_id), hop)
            assert expand(db, "n0", 4, types) == expected
            ranked = sorted((h, i) for i, h in expected.items() if i != "n0")
            assert set(expand(db, "n0", 4, types, limit=3)) == {"n0", *(i for _, i in ranked[:3])}
            db.close()


def test_compile_question_and_profiles(seed_db, subtests):
    with subtests.test("compile question matches full pack"):
        ids = [r["id"] for r in seed_db.execute("MATCH (n:Entity) RETURN n.id AS id").fetchall()]
        whole = read_graph(seed_db, ids)
        for question in (
            "Did PR 412 cause INC-88?",
            "Did PR 415 fix INC-88?",
            "Which PR caused INC-88?",
        ):
            result = compile_question(seed_db, question, max_tokens=250).result
            direct = pack(
                whole, result.anchors, max_tokens=250, query=result.query, aliases=make_aliases(ids)
            )
            assert result.proof_edges
            assert [e.key for e in result.proof_edges] == [e.key for e in direct.proof_edges]

        expected = make_aliases(ids)
        result = compile_question(seed_db, "Who owns session-cache?", max_tokens=450).result
        assert all(expected[node_id] == alias for alias, node_id in result.citations.items())

    with subtests.test("compile error and edge states"):
        late = compile_question(seed_db, "Did PR 420 cause INC-88?", max_tokens=450)
        assert late.result.status is Status.NO_GROUNDED_PATH
        assert [g["reason"] for g in late.to_json()["gaps"]] == ["time_order"]
        nothing = compile_question(seed_db, "Why is the sky blue?", max_tokens=450)
        assert nothing.result.status is Status.NO_GROUNDED_PATH
        with pytest.raises(ValueError, match="no :Entity nodes"):
            compile_question(relate.connect(":memory:"), "Why?", max_tokens=450)
        owns = store(Subgraph([Node("a-1"), Node("b-1")], [Edge("a-1", "OWNS", "b-1")]))
        result = compile_question(owns, "Why did a-1 break b-1?", max_tokens=450).result
        assert result.status is Status.NO_GROUNDED_PATH

        graph = Subgraph(
            [Node("s1", ("Service",), {"name": "api"}), Node("s2")], [Edge("s1", "READS", "s2")]
        )
        compilation = compile_question(store(graph), "Which PR caused api to fail?", max_tokens=450)
        assert compilation.result.query.intent is Intent.CAUSAL
        assert compilation.result.query.target is None
        assert "no PR nodes" in compilation.warnings[0]

        profile = default_profile()
        rules = replace(profile.intents[Intent.CAUSAL], edge_types=frozenset({"OWNS"}))
        narrow = replace(profile, intents={**profile.intents, Intent.CAUSAL: rules})
        result = compile_question(
            seed_db, "Did PR 412 cause INC-88?", max_tokens=450, profile=narrow
        )
        assert result.result.status is Status.NO_GROUNDED_PATH

        row = (
            relate.connect(":memory:")
            .execute("RETURN datetime('2026-12-01T02:00:00Z') AS t, date('2026-12-01') AS d")
            .single()
        )
        assert (plain(row["t"]), plain(row["d"])) == ("2026-12-01T02:00:00+00:00", "2026-12-01")
        values = {
            "a": [datetime(2026, 1, 1, tzinfo=UTC), date(2026, 1, 1)],
            "b": float("nan"),
            "c": True,
        }
        assert json.loads(json.dumps(plain(values), allow_nan=False)) == {
            "a": ["2026-01-01T00:00:00+00:00", "2026-01-01"],
            "b": "nan",
            "c": True,
        }

    with subtests.test("other schemas and unconnected lookup"):
        assert profile_for_store(seed_db, default_profile()) == (default_profile(), False)
        db = store(
            Subgraph(
                [
                    Node("page-1", ("DocPage",), {"name": "vector index"}),
                    Node("page-2", ("DocPage",), {"name": "full-text index"}),
                    Node("c-1", ("Concept",), {"name": "hybrid search"}),
                ],
                [Edge("page-1", "MENTIONS", "c-1"), Edge("page-2", "MENTIONS", "c-1")],
            )
        )
        profile, generic = profile_for_store(db, default_profile())
        assert generic
        assert profile.targets["DocPage"] == (
            "which doc page",
            "which doc pages",
            "what doc page",
            "what doc pages",
        )
        why = compile_question(db, "Why does vector index need full-text index?", max_tokens=450)
        assert why.stats.default_profile and why.result.query.intent is Intent.LOOKUP
        assert why.result.status is Status.GROUNDED
        assert [e.key for e in why.result.proof_edges] == [
            ("page-1", "MENTIONS", "c-1"),
            ("page-2", "MENTIONS", "c-1"),
        ]
        which = compile_question(db, "Which concept links to vector index?", max_tokens=450)
        assert which.result.query.target == "Concept"
        assert [p.end for p in which.result.candidates] == ["c-1"]

        nodes = [Node(i, ("Doc",), {"name": i.upper()}) for i in ("a-1", "b-1", "c-1", "d-1")]
        db = store(Subgraph(nodes, [Edge("a-1", "LINKS_TO", "b-1"), Edge("c-1", "CITES", "d-1")]))
        compilation = compile_question(db, "How are a-1 and c-1 related?", max_tokens=450)
        assert compilation.result.status is Status.UNCONNECTED
        assert {"a-1", "b-1", "c-1", "d-1"} <= set(compilation.result.citations.values())
        assert any("do not connect" in w for w in compilation.warnings)
        data = compilation.to_json()
        alias = aliases_of(data)
        assert verify(f"Doc a-1 [{alias['a-1']}] links to Doc b-1 [{alias['b-1']}].", data).ok
        causal = compile_question(
            open_fixture(), "Why did INC-88 happen after pr-999?", max_tokens=450
        )
        assert causal.result.status is not Status.UNCONNECTED
