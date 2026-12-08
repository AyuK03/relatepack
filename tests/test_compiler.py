import json
import random
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest
import relate
from test_bridges import random_graph

from relatepack.compiler import (
    BridgeSearch,
    Stats,
    compile_question,
    expand,
    read_timeline,
    resolve_anchors,
)
from relatepack.cypher import plain, read_graph, write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, TimeRule, default_profile
from relatepack.packer import Status, find_bridges, pack
from relatepack.render import make_aliases
from relatepack.time_order import PathRule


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
    assert resolve_anchors(seed_db, question) == (expected, ())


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
    assert resolve_anchors(db, "Is auth up?") == (("s1",), ())
    anchors, warnings = resolve_anchors(db, "Is the auth gateway up?")
    assert anchors == ("s2",)
    assert "s2, s3" in warnings[0]


def test_at_most_three_anchors_in_question_order(seed_db):
    anchors, warnings = resolve_anchors(seed_db, "Compare search-api, INC-91, PR 420 and INC-88")
    assert anchors == ("INC-91", "pr-420", "svc-search")
    assert "ignored INC-88" in warnings[0]


# Bridges in Relate


@pytest.mark.parametrize("k", [32, 2])
@pytest.mark.parametrize("time", list(TimeRule))
def test_relate_bridges_match_the_python_search(time, k):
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
            rule = PathRule.build(timeline, anchors, time, edge_types=edge_types)
            found = BridgeSearch(db, rule, edge_types, timeline, k).all_pairs(anchors, stats)
            whole = PathRule.build(graph, anchors, time, edge_types=edge_types)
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
    if k == 2:
        assert stats.python_fallbacks > 0  # two paths are often too few to settle a tie
    else:
        assert stats.relate_bridges > stats.python_fallbacks


def test_fallback_when_k_paths_are_all_invalid():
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
    for k, fallbacks in ((3, 1), (32, 0)):
        stats = Stats()
        (path,) = BridgeSearch(db, rule, None, timeline, k).all_pairs(["a", "z"], stats).paths
        assert path.node_ids == ("a", "c", "d", "inc", "z")
        assert stats.python_fallbacks == fallbacks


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
    db = store(Subgraph([Node("s1", ("Service",), {"name": "api"})]))
    compilation = compile_question(db, "Which PR caused api to fail?", max_tokens=450)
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
