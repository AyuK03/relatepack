from dataclasses import replace

import pytest

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, Query, default_profile
from relatepack.packer import Scoring, pack, score_edges

CAUSAL = Query(Intent.CAUSAL)


def test_score_follows_the_formula():
    graph = Subgraph(
        [
            Node("a", ("Service",)),
            Node("b", ("Config",), {"updated_at": "2026-12-01"}),
            Node("c", ("ADR",), {"decided_at": "2026-12-03"}),
            Node("d", ("PR",), {"merged_at": "2026-12-05"}),
            Node("far", ("Service",)),
            Node("far2", ("Service",)),
        ],
        [
            Edge("a", "READS", "b"),
            Edge("c", "GOVERNS", "b"),
            Edge("d", "MODIFIED", "c"),
            Edge("far", "R", "far2"),
        ],
    )
    ab, cb, dc, unreachable = graph.edges
    scores = score_edges(graph, ["a"], [ab], Scoring())
    assert scores[ab] == pytest.approx(3.0 + 1.5 / 1 + 0.0)
    assert scores[cb] == pytest.approx(1.5 / 2 + 0.5 + 0.75)
    assert scores[dc] == pytest.approx(1.5 / 3 + 1.0 + 0.75)
    assert unreachable not in scores


def star(n):
    nodes = [Node("a"), *(Node(f"n{i}") for i in range(n))]
    return Subgraph(nodes, [Edge("a", "R", f"n{i}") for i in range(n)])


def test_equal_scores_are_packed_in_edge_order():
    result = pack(star(6), ["a"], max_tokens=450)
    assert [e.dst_id for e in result.fill_edges] == [f"n{i}" for i in range(6)]


def test_fill_stops_at_the_budget():
    full = pack(star(40), ["a"], max_tokens=5000)
    small = pack(star(40), ["a"], max_tokens=200)
    assert len(full.fill_edges) == 40
    assert 0 < len(small.fill_edges) < 40
    assert small.used <= 200


def test_edge_that_does_not_fit_is_skipped_and_smaller_ones_still_pack():
    big = Node("b-big", (), {f"k{i}": "long value " * 15 for i in range(10)})
    graph = Subgraph([Node("a"), big, Node("c")], [Edge("a", "R", "b-big"), Edge("a", "R", "c")])
    result = pack(graph, ["a"], max_tokens=150)
    assert [e.dst_id for e in result.fill_edges] == ["c"]


def test_redundant_bridge_edge_is_filled_first():
    graph = Subgraph(
        [Node(i) for i in ("a", "b", "c", "0")],
        [Edge("a", "R", "b"), Edge("b", "R", "c"), Edge("a", "R", "c"), Edge("a", "R", "0")],
    )
    result = pack(graph, ["a", "b", "c"], max_tokens=450)
    assert len(result.proof_edges) == 2
    assert result.fill_edges[0].key == ("a", "R", "b")


def test_fill_never_adds_a_change_later_than_a_packed_effect():
    graph = Subgraph(
        [
            Node("inc", ("Incident",), {"occurred_at": "2026-12-03"}),
            Node("svc", ("Service",)),
            Node("early", ("PR",), {"merged_at": "2026-12-02"}),
            Node("late", ("PR",), {"merged_at": "2026-12-04"}),
        ],
        [
            Edge("inc", "AFFECTED", "svc"),
            Edge("early", "MODIFIED", "svc"),
            Edge("late", "MODIFIED", "svc"),
        ],
    )
    packed = {n.id for n in pack(graph, ["inc"], max_tokens=450, query=CAUSAL).graph.nodes}
    assert packed == {"inc", "svc", "early"}


def test_fill_still_works_when_two_bridges_hold_unrelated_times():
    # "late" is on the only valid x-i2 bridge, and i1 happened before it. Each bridge is valid, but
    # the core holds both times, so checking the whole pack would reject every further edge.
    def service(node_id):
        return Node(node_id, ("Service",))

    graph = Subgraph(
        [
            Node("i1", ("Incident",), {"occurred_at": "2026-12-01"}),
            Node("i2", ("Incident",), {"occurred_at": "2026-12-05"}),
            Node("late", ("PR",), {"merged_at": "2026-12-04"}),
            Node("later", ("PR",), {"merged_at": "2026-12-06"}),
            *map(service, ["s1", "s2", "s3", "x"]),
            Node("team", ("Team",)),
        ],
        [
            Edge("i1", "AFFECTED", "x"),
            Edge("late", "MODIFIED", "x"),
            Edge("i2", "CAUSED_BY", "late"),
            Edge("i1", "AFFECTED", "s1"),
            Edge("s1", "DEPENDS_ON", "s2"),
            Edge("s2", "DEPENDS_ON", "s3"),
            Edge("i2", "AFFECTED", "s3"),
            Edge("team", "OWNS", "x"),
            Edge("later", "MODIFIED", "x"),
        ],
    )
    # This test is about times, not direction: the x-i2 bridge reads against the causal direction
    # (P12.1), so the direction lists are switched off here.
    base = default_profile()
    causal = replace(base.intents[Intent.CAUSAL], follow=frozenset(), against=frozenset())
    profile = replace(base, intents={**base.intents, Intent.CAUSAL: causal})
    result = pack(graph, ["i1", "i2", "x"], max_tokens=450, query=CAUSAL, profile=profile)
    assert {"i1", "late"} <= {i for e in result.proof_edges for i in (e.src_id, e.dst_id)}
    assert [e.key for e in result.fill_edges] == [("team", "OWNS", "x")]


def test_over_budget_core_is_returned_whole_without_fill():
    result = pack(star(3), ["n0", "n1"], max_tokens=10)
    assert len(result.proof_edges) == 2
    assert result.fill_edges == ()
    assert result.used > 10
    assert "returned whole" in result.warnings[0]
