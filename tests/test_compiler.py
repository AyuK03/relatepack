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


# The seed fixture


def test_fixture_covers_the_d1_schema(seed_db):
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
        "MATCH (n) RETURN count(n) AS nodes, count(n.id) AS ids, count(DISTINCT n.id) AS distinct_ids"
    ).fetchall()[0]
    entities = seed_db.execute("MATCH (n:Entity) RETURN count(n) AS c").fetchall()[0]["c"]
    assert set(counts.values()) == {entities}
    with pytest.raises(relate.IntegrityError):
        seed_db.execute("CREATE (:Entity:PR {id: 'INC-88'})")


# Anchors


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Why did checkout-api return 504s after PR 412?", ("pr-412", "svc-checkout")),
        ("Did PR-415 fix inc-88?", ("INC-88", "pr-415")),
        ("What is jwt_ttl, and who reads it?", ("cfg-jwt-ttl",)),
        ("What does the payments team own?", ("team-payments",)),
        ("Who runs Session-Cache's hosts?", ("svc-cache",)),
        ("Is session-cache-v2 down?", ()),
        ("Was the PR, 412 lines long, merged?", ()),
        ("", ()),
    ],
)
def test_anchors(seed_db, question, expected):
    assert resolve_anchors(seed_db, question)[0] == expected


def test_longest_name_wins_and_ambiguity_is_reported():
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
    # One ordinary lower-case word is not taken as a name: "command" or "related" would match
    # pages and sections of the same name in D2 (D-034).
    assert resolve_anchors(db, "Is auth up?")[0] == ()
    anchors, warnings = resolve_anchors(db, "Is the auth gateway up?")
    assert anchors == ("s2",)
    assert "s2, s3" in warnings[0]


def test_at_most_three_anchors_in_question_order(seed_db):
    anchors, warnings = resolve_anchors(seed_db, "Compare search-api, INC-91, PR 420 and INC-88")
    assert anchors == ("INC-91", "pr-420", "svc-search")
    assert "ignored INC-88" in warnings[0]


# Bridges in Relate


@pytest.mark.parametrize("direction", [False, True])
@pytest.mark.parametrize("time", list(TimeRule))
def test_relate_bridges_match_the_python_search(time, direction):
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
            # P12.1: the causal direction, on top of the time rule.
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
        assert rerouted > 0  # the sample has cases where the rule forces a longer path
    assert stats.relate_bridges > stats.python_fallbacks
    if time is TimeRule.NONE and not direction:
        assert stats.python_fallbacks == 0  # with no time rule, the shortest paths always settle it


def test_fallback_when_every_shortest_path_is_invalid():
    # No anchor is an incident, so Relate cannot know that the late PRs clash with "inc".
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
    assert stats.python_fallbacks == 1  # every shortest path passes a late PR


# Expansion


def test_expand_is_sorted_before_the_limit(seed_db):
    near = expand(seed_db, "INC-88", 2)
    assert near["INC-88"] == 0
    assert near["svc-checkout"] == 1
    assert near["cfg-jwt-ttl"] == 2  # through pr-415
    assert "svc-search" not in near
    assert set(expand(seed_db, "INC-88", 2, limit=2)) == {"INC-88", "pr-415", "svc-checkout"}
    assert set(expand(seed_db, "INC-88", 4, frozenset())) == {"INC-88"}


# compile_question


def test_same_prompt_as_packing_the_whole_store_in_python(seed_db):
    """The candidate graph and Relate's bridges lose nothing on a store this small."""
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
        assert [e.key for e in result.proof_edges] == [e.key for e in direct.proof_edges]
        assert result.proof_edges


def test_aliases_cover_the_whole_store(seed_db):
    ids = [r["id"] for r in seed_db.execute("MATCH (n:Entity) RETURN n.id AS id").fetchall()]
    expected = make_aliases(ids)
    result = compile_question(seed_db, "Who owns session-cache?", max_tokens=450).result
    assert all(expected[node_id] == alias for alias, node_id in result.citations.items())


def test_target_missing_from_the_store_is_dropped_with_a_warning():
    graph = Subgraph(
        [Node("s1", ("Service",), {"name": "api"}), Node("s2")], [Edge("s1", "READS", "s2")]
    )
    compilation = compile_question(store(graph), "Which PR caused api to fail?", max_tokens=450)
    assert compilation.result.query.intent is Intent.CAUSAL
    assert compilation.result.query.target is None
    assert "no PR nodes" in compilation.warnings[0]


def test_no_path_no_anchor_and_empty_store(seed_db):
    late = compile_question(seed_db, "Did PR 420 cause INC-88?", max_tokens=450)
    assert late.result.status is Status.NO_GROUNDED_PATH
    assert [g["reason"] for g in late.to_json()["gaps"]] == ["time_order"]
    nothing = compile_question(seed_db, "Why is the sky blue?", max_tokens=450)
    assert nothing.result.status is Status.NO_GROUNDED_PATH
    with pytest.raises(ValueError, match="no :Entity nodes"):
        compile_question(relate.connect(":memory:"), "Why?", max_tokens=450)


def test_a_store_without_the_allowed_types_has_no_path():
    graph = Subgraph([Node("a-1"), Node("b-1")], [Edge("a-1", "OWNS", "b-1")])
    result = compile_question(store(graph), "Why did a-1 break b-1?", max_tokens=450).result
    assert result.status is Status.NO_GROUNDED_PATH


def test_time_rule_sees_prs_outside_the_candidate_graph(monkeypatch):
    """The config was changed before the incident by a PR that the expansion does not reach."""
    monkeypatch.setattr("relatepack.compiler.CANDIDATE_LIMIT", 1)
    graph = Subgraph(
        [
            Node("INC-1", ("Incident",), {"occurred_at": "2026-12-03"}),
            Node("cfg-1", ("Config",), {"updated_at": "2026-12-09"}),
            Node("zz-pr", ("PR",), {"merged_at": "2026-12-01"}),
            Node("svc-1", ("Service",)),
        ],
        [
            Edge("INC-1", "AFFECTED", "svc-1"),
            Edge("svc-1", "READS", "cfg-1"),
            Edge("zz-pr", "MODIFIED", "cfg-1"),
        ],
    )
    compilation = compile_question(store(graph), "Did cfg-1 cause INC-1?", max_tokens=450)
    assert compilation.result.status is Status.GROUNDED
    assert compilation.stats.truncated_expansions > 0
    assert "zz-pr" not in {n.id for n in compilation.result.graph.nodes}


def test_profile_can_be_replaced(seed_db):
    profile = default_profile()
    rules = replace(profile.intents[Intent.CAUSAL], edge_types=frozenset({"OWNS"}))
    narrow = replace(profile, intents={**profile.intents, Intent.CAUSAL: rules})
    question = "Did PR 412 cause INC-88?"
    result = compile_question(seed_db, question, max_tokens=450, profile=narrow).result
    assert result.status is Status.NO_GROUNDED_PATH


def test_values_become_json():
    db = relate.connect(":memory:")
    row = db.execute(
        "RETURN datetime('2026-12-01T02:00:00Z') AS t, date('2026-12-01') AS d"
    ).single()
    assert plain(row["t"]) == "2026-12-01T02:00:00+00:00"
    assert plain(row["d"]) == "2026-12-01"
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


# Anchors found by their text (D-024)


@pytest.mark.parametrize(
    ("question", "anchors", "by_text", "warning"),
    [
        ("What caused the 504 spike at checkout?", ("INC-88",), "INC-88", "found by its text"),
        ("Did PR 412 cause the 504 spike at checkout?", ("INC-88", "pr-412"), "INC-88", "its text"),
        ("Which PR caused the empty search results?", (), None, "several match about equally"),
        ("Why did the auth token change break things?", (), None, "several match about equally"),
        ("Is session-cache-v2 down?", (), None, "not found in the store: session-cache-v2"),
        ("Did pr-999 break the 504 spike at checkout?", ("INC-88",), "INC-88", "store: pr-999"),
        ("Why is the sky blue?", (), None, "no entity in the question was found"),
        ("Is the full-text spike at checkout a 504?", ("INC-88",), "INC-88", "found by its text"),
    ],
)
def test_anchors_by_text(seed_db, question, anchors, by_text, warning):
    matches, warnings = match_anchors(seed_db, question)
    assert tuple(sorted(m.id for m in matches)) == anchors
    assert [m.id for m in matches if m.by == "full_text"] == ([by_text] if by_text else [])
    assert any(warning in w for w in warnings) if warning else warnings == ()


def test_text_match_needs_the_index_and_ignores_question_words(seed_db):
    db = store(Subgraph([Node("INC-1", ("Incident",), {"summary": "504 spike at checkout"})]))
    assert match_anchors(db, "What caused the 504 spike at checkout?") == (
        (),
        ("the store has no full-text index on :Entity, so only exact names were matched",),
    )
    # "caused" and "PR" are words of the question's intent and target, not of an entity.
    assert match_text(seed_db, "which PR caused it")[0] is None


def test_text_anchor_is_recorded_in_the_compilation(seed_db):
    question = "What caused the 504 spike at checkout?"
    data = compile_question(seed_db, question, max_tokens=450).to_json()
    assert data["anchor_matches"] == [
        {"id": "INC-88", "by": "full_text", "words": ["504", "spike", "checkout"]}
    ]
    assert data["anchors"] == ["INC-88"]


# Any store (P5.2)


def test_a_store_with_another_schema_gets_the_generic_profile():
    graph = Subgraph(
        [
            Node("page-1", ("DocPage",), {"name": "vector index"}),
            Node("page-2", ("DocPage",), {"name": "full-text index"}),
            Node("c-1", ("Concept",), {"name": "hybrid search"}),
        ],
        [Edge("page-1", "MENTIONS", "c-1"), Edge("page-2", "MENTIONS", "c-1")],
    )
    db = store(graph)
    profile, generic = profile_for_store(db, default_profile())
    assert generic
    assert profile.targets["DocPage"] == (
        "which doc page",
        "which doc pages",
        "what doc page",
        "what doc pages",
    )
    why = compile_question(db, "Why does vector index need full-text index?", max_tokens=450)
    assert why.stats.default_profile
    assert why.result.query.intent is Intent.LOOKUP
    assert why.result.status is Status.GROUNDED
    assert [e.key for e in why.result.proof_edges] == [
        ("page-1", "MENTIONS", "c-1"),
        ("page-2", "MENTIONS", "c-1"),
    ]
    which = compile_question(db, "Which concept links to vector index?", max_tokens=450)
    assert which.result.query.target == "Concept"
    assert [p.end for p in which.result.candidates] == ["c-1"]


def test_the_seed_store_keeps_its_profile(seed_db):
    assert profile_for_store(seed_db, default_profile()) == (default_profile(), False)


def test_expansion_matches_a_breadth_first_search_and_keeps_the_nearest():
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


class FakeSearch:
    def __init__(self, hits):
        self.hits, self.calls = hits, 0

    def top(self, question, k):
        self.calls += 1
        return [{"id": h, "text": "", "score": 1.0} for h in self.hits[:k]]


def test_hybrid_search_finds_the_anchor_only_when_no_name_matches(seed_db):
    """D-050, D-052: an exact id or name wins; otherwise the best hybrid hits are the anchors."""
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


def test_unconnected_anchors_get_the_facts_nearest_each_without_a_time_rule():
    """D-052: with no time rule, anchors that do not connect give a budget-limited pack of the
    facts near each, which the verifier checks as usual; a time rule keeps the gaps report."""
    db = relate.connect(":memory:")
    nodes = [Node(i, ("Doc",), {"name": i.upper()}) for i in ("a-1", "b-1", "c-1", "d-1")]
    write_graph(db, Subgraph(nodes, [Edge("a-1", "LINKS_TO", "b-1"), Edge("c-1", "CITES", "d-1")]))
    compilation = compile_question(db, "How are a-1 and c-1 related?", max_tokens=450)
    result = compilation.result
    assert result.status is Status.UNCONNECTED
    assert {"a-1", "b-1", "c-1", "d-1"} <= set(result.citations.values())
    assert any("do not connect" in w for w in compilation.warnings)
    data = compilation.to_json()
    alias = {v: k for k, v in data["aliases"].items()}
    report = verify(f"Doc a-1 [{alias['a-1']}] links to Doc b-1 [{alias['b-1']}].", data)
    assert report.ok
    seed = open_fixture()
    causal = compile_question(seed, "Why did INC-88 happen after pr-999?", max_tokens=450)
    assert causal.result.status is not Status.UNCONNECTED


def test_command_line_search_matches_the_benchmark_or_says_why_not(monkeypatch, tmp_path):
    """Finding 1 of the audit: compile and MCP use the benchmark's hybrid search when they can."""
    from relatepack import search as search_module
    from relatepack.datasets import Dataset

    assert search_module.search_for("fixture", "Which PR?") == (None, None)
    store = tmp_path / "x.rl"
    store.write_text("")
    chunks = tmp_path / "x_chunks.rl"
    ds = Dataset("X", store, tmp_path / "q.jsonl", False)
    monkeypatch.setattr(search_module, "DATASETS", {"X": ds})
    monkeypatch.setattr(Dataset, "chunk_store", property(lambda self: chunks))
    assert search_module.search_for(str(store), "Which PR?") == (None, None)  # no index built
    chunks.write_text("")
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    found, note = search_module.search_for(str(store), "Which PR?")
    assert found is None and "hybrid search needs Ollama" in note


def test_search_anchors_are_dropped_until_the_proof_fits_but_named_ones_are_not():
    """D-053: the budget floor protects entities the question names, not search guesses."""
    db = relate.connect(":memory:")
    long = "a long description of this document " * 3
    ids = [f"doc-{i}" for i in range(8)]
    nodes = [Node(i, ("Doc",), {"name": i, "summary": long}) for i in ids]
    edges = [Edge(a, "LINKS_TO", b) for a, b in itertools.pairwise(ids)]
    write_graph(db, Subgraph(nodes, edges))
    search = FakeSearch(["doc-0", "doc-2", "doc-4"])
    guessed = compile_question(db, "Which document is it?", max_tokens=150, search=search)
    assert guessed.result.anchors in {("doc-0", "doc-2"), ("doc-0",)}
    assert guessed.result.used <= 150
    assert any(w.startswith("dropped search anchor doc-4") for w in guessed.warnings)
    named = compile_question(db, "How are doc-0 and doc-4 linked?", max_tokens=150, search=search)
    assert named.result.anchors == ("doc-0", "doc-4") and named.result.used > 150


def test_a_change_to_a_service_that_only_depends_on_the_failing_one_is_not_a_cause():
    """P12.1 (L-020): an effect spreads from a dependency to what depends on it, not back."""
    db = relate.connect(":memory:")
    nodes = [
        Node("inc-1", ("Incident",), {"occurred_at": "2026-12-05T00:00:00Z"}),
        Node("svc-failing", ("Service",)),
        Node("svc-dep", ("Service",)),
        Node("svc-caller", ("Service",)),
        Node("pr-dep", ("PR",), {"merged_at": "2026-12-04T00:00:00Z"}),
        Node("pr-caller", ("PR",), {"merged_at": "2026-12-04T00:00:00Z"}),
    ]
    edges = [
        Edge("inc-1", "AFFECTED", "svc-failing"),
        Edge("svc-failing", "DEPENDS_ON", "svc-dep"),  # the failing service calls svc-dep
        Edge("svc-caller", "DEPENDS_ON", "svc-failing"),  # svc-caller only calls the failing one
        Edge("pr-dep", "MODIFIED", "svc-dep"),
        Edge("pr-caller", "MODIFIED", "svc-caller"),
    ]
    write_graph(db, Subgraph(nodes, edges))
    compilation = compile_question(db, "Which PR caused inc-1?", max_tokens=450)
    candidates = [p.end for p in compilation.result.candidates]
    assert candidates == ["pr-dep"]
    data = compilation.to_json()
    alias = {v: k for k, v in data["aliases"].items()}
    ok = verify(f"PR pr-dep [{alias['pr-dep']}] caused Incident inc-1 [{alias['inc-1']}].", data)
    assert ok.ok


def test_search_hits_reach_the_prompt_even_without_a_path():
    """D-060: when search found the anchors, its top hits join the prompt as nodes while they fit;
    a question that names its entity is unchanged."""
    db = relate.connect(":memory:")
    ids = ("doc-a", "doc-b", "doc-c", "lone-answer")
    nodes = [Node(i, ("Doc",), {"name": i}) for i in ids]
    edges = [Edge("doc-a", "LINKS_TO", "doc-b"), Edge("doc-b", "LINKS_TO", "doc-c")]
    write_graph(db, Subgraph(nodes, edges))
    search = FakeSearch(list(ids))  # the lone node is the 4th hit: not an anchor
    guessed = compile_question(db, "Which document says so?", max_tokens=450, search=search)
    assert "lone-answer" not in guessed.result.anchors
    assert "lone-answer" in guessed.result.citations.values()
    named = compile_question(db, "What links to doc-b?", max_tokens=450, search=search)
    assert "lone-answer" not in named.result.citations.values()
    data = guessed.to_json()
    assert verify(f"Doc doc-a [{next(iter(guessed.result.citations))}] is here.", data).findings


def test_causal_questions_see_only_facts_valid_at_the_incident():
    """P12.3: an expired dependency and a change rolled back before the incident are not causes;
    the live change is, with its value at that time; a later fix is still found."""
    db = relate.connect(":memory:")
    day = "2026-12-05T00:00:00Z"
    nodes = [
        Node("inc-1", ("Incident",), {"occurred_at": day}),
        Node("svc-a", ("Service",)),
        Node("svc-old", ("Service",)),
        Node("cfg-x", ("Config",), {"updated_at": "2026-10-01T00:00:00Z"}),
        Node("cfg-y", ("Config",), {"updated_at": "2026-11-20T00:00:00Z"}),
        Node("pr-x", ("PR",), {"merged_at": "2026-10-01T00:00:00Z"}),
        Node("pr-rolled", ("PR",), {"merged_at": "2026-11-20T00:00:00Z"}),
        Node("pr-live", ("PR",), {"merged_at": "2026-12-01T00:00:00Z"}),
        Node("pr-fix", ("PR",), {"merged_at": "2026-12-06T00:00:00Z"}),
    ]
    edges = [
        Edge("inc-1", "AFFECTED", "svc-a"),
        Edge("svc-a", "DEPENDS_ON", "svc-old", {"valid_to": "2026-11-01T00:00:00Z"}),  # expired
        Edge("svc-old", "READS", "cfg-x"),
        Edge("pr-x", "MODIFIED", "cfg-x", {"value": "1"}),
        Edge("svc-a", "READS", "cfg-y"),
        Edge("pr-rolled", "MODIFIED", "cfg-y", {"value": "5", "valid_to": "2026-11-25T00:00:00Z"}),
        Edge("pr-live", "MODIFIED", "cfg-y", {"value": "60", "valid_from": "2026-12-01T00:00:00Z"}),
        Edge("inc-1", "RESOLVED_BY", "pr-fix"),
    ]
    write_graph(db, Subgraph(nodes, edges))
    cause = compile_question(db, "Which PR caused inc-1?", max_tokens=450)
    assert [p.end for p in cause.result.candidates] == ["pr-live"]
    assert "as_of=2026-12-05T00:00:00Z" in cause.result.text and "value=60" in cause.result.text
    assert "value=5" not in cause.result.text
    data = cause.to_json()
    assert data["as_of"] == "2026-12-05T00:00:00Z"
    alias = {v: k for k, v in data["aliases"].items()}
    assert verify(
        f"PR pr-live [{alias['pr-live']}] modified Config cfg-y [{alias['cfg-y']}].", data
    ).ok
    fix = compile_question(db, "Did pr-fix fix inc-1?", max_tokens=450)
    assert fix.result.status is Status.GROUNDED and fix.result.as_of is None
    assert "pr-fix" in fix.result.citations.values()


def test_causal_compilations_carry_prevention_points(seed_db):
    """P12.4: the compilation names the links whose removal cuts every valid route from the cause
    to the incident; the prompt itself is unchanged."""
    data = compile_question(seed_db, "Which PR caused INC-88?", max_tokens=450).to_json()
    assert data["prevention"]["cause"] == "pr-412" and data["prevention"]["effect"] == "INC-88"
    assert ["pr-412", "MODIFIED", "cfg-jwt-ttl"] in data["prevention"]["links"]
    lookup = compile_question(seed_db, "Who owns checkout-api?", max_tokens=450).to_json()
    assert lookup["prevention"] is None
