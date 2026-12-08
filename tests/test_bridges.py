import random

import pytest
import relate

from relatepack.graph import Edge, Node, Subgraph
from relatepack.packer import find_bridges, shortest_bridge
from relatepack.time_order import TimeOrder

RULE = TimeOrder()


def plain(*pairs, rel="R"):
    ids = sorted({i for pair in pairs for i in pair})
    return Subgraph([Node(i) for i in ids], [Edge(a, rel, b) for a, b in pairs])


def brute_force(graph, a, b, max_hops, rule):
    """Every simple valid path, so the search can be checked against an independent answer."""
    start, end = sorted((a, b))
    found = []

    def walk(node_id, visited, edges):
        if node_id == end:
            nodes = [graph.node(i) for i in visited]
            if rule.span(nodes).ok and all(rule.edge_ok(graph, e) for e in edges):
                found.append(edges)
            return
        if len(edges) == max_hops:
            return
        for edge in graph.edges_at(node_id):
            other = edge.other(node_id)
            if other not in visited:
                walk(other, (*visited, other), (*edges, edge))

    walk(start, (start,), ())
    return min(found, key=lambda es: (len(es), [e.sort_key for e in es]), default=None)


def random_graph(rng):
    nodes = []
    for i in range(8):
        label, prop = rng.choice(
            [("PR", "merged_at"), ("Incident", "occurred_at"), ("Config", "updated_at"), ("S", "x")]
        )
        nodes.append(Node(f"n{i}", (label,), {prop: f"2026-12-0{rng.randint(1, 5)}"}))
    edges = []
    for _ in range(rng.randint(6, 14)):
        src, dst = rng.sample(nodes, 2)
        edges.append(Edge(src.id, rng.choice(["CAUSED_BY", "MODIFIED", "READS"]), dst.id))
    return nodes, edges


def test_longer_valid_path_replaces_shorter_invalid_one():
    graph = Subgraph(
        [
            Node("inc", ("Incident",), {"occurred_at": "2026-12-03"}),
            Node("pr-late", ("PR",), {"merged_at": "2026-12-04"}),
            Node("pr-early", ("PR",), {"merged_at": "2026-12-02"}),
            Node("svc", ("Service",)),
            Node("cfg", ("Config",), {"updated_at": "2026-12-04"}),
        ],
        [
            Edge("inc", "AFFECTED", "svc"),
            Edge("pr-late", "MODIFIED", "svc"),
            Edge("pr-late", "MODIFIED", "cfg"),
            Edge("svc", "READS", "cfg"),
            Edge("pr-early", "MODIFIED", "cfg"),
        ],
    )
    assert shortest_bridge(graph, "inc", "pr-early").node_ids == ("inc", "svc", "cfg", "pr-early")
    assert shortest_bridge(graph, "inc", "pr-late") is None
    assert shortest_bridge(graph, "svc", "pr-late").node_ids == ("pr-late", "svc")


def test_a_node_can_be_reached_again_with_better_times():
    # The short way to "hub" passes a late PR, which rules out the incident beyond it.
    graph = Subgraph(
        [
            Node("a"),
            Node("b-pr", ("PR",), {"merged_at": "2026-12-05"}),
            Node("c"),
            Node("d"),
            Node("hub"),
            Node("z-inc", ("Incident",), {"occurred_at": "2026-12-01"}),
        ],
        [
            Edge("a", "R", "b-pr"),
            Edge("b-pr", "R", "hub"),
            Edge("a", "R", "c"),
            Edge("c", "R", "d"),
            Edge("d", "R", "hub"),
            Edge("hub", "R", "z-inc"),
        ],
    )
    assert shortest_bridge(graph, "a", "z-inc").node_ids == ("a", "c", "d", "hub", "z-inc")


def test_hop_limit():
    graph = plain(("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"), ("e", "f"))
    assert len(shortest_bridge(graph, "a", "e").edges) == 4
    assert shortest_bridge(graph, "a", "f") is None
    assert len(shortest_bridge(graph, "a", "f", max_hops=5).edges) == 5


def test_ties_break_on_edge_order_and_ignore_argument_order():
    graph = plain(("a", "y"), ("y", "z"), ("a", "x"), ("x", "z"))
    path = shortest_bridge(graph, "a", "z")
    assert path.node_ids == ("a", "x", "z")
    assert shortest_bridge(graph, "z", "a") == path


def test_find_bridges_reports_paths_and_missing_pairs():
    graph = plain(("a", "b"), ("b", "c"), ("x", "y"))
    result = find_bridges(graph, ["x", "c", "a", "c"])
    assert [(p.start, p.end) for p in result.paths] == [("a", "c")]
    assert result.missing == (("a", "x"), ("c", "x"))
    assert [e.key for e in result.edges] == [("a", "R", "b"), ("b", "R", "c")]


def test_single_anchor_needs_no_bridge_and_unknown_anchor_fails():
    graph = plain(("a", "b"))
    assert find_bridges(graph, ["a"]) == find_bridges(graph, [])
    assert shortest_bridge(graph, "a", "a").edges == ()
    for anchors in (["nope"], ["a", "nope"]):
        with pytest.raises(KeyError):
            find_bridges(graph, anchors)


def test_matches_brute_force_and_ignores_input_order():
    rng = random.Random(0)
    rerouted = 0
    for _ in range(300):
        nodes, edges = random_graph(rng)
        graph = Subgraph(nodes, edges)
        path = shortest_bridge(graph, "n0", "n7", rule=RULE)
        expected = brute_force(graph, "n0", "n7", 4, RULE)
        assert (path.edges if path else None) == expected

        off = shortest_bridge(graph, "n0", "n7", rule=TimeOrder({}, {}, {}))
        rerouted += bool(path and off and len(path.edges) > len(off.edges))

        rng.shuffle(nodes)
        rng.shuffle(edges)
        anchors = ["n7", "n3", "n0"]
        assert find_bridges(Subgraph(nodes, edges), anchors) == find_bridges(graph, anchors[::-1])
    assert rerouted > 0  # the sample includes cases where the rule forces a longer path


def test_length_matches_relate_shortest_path_without_the_time_rule():
    query = (
        "MATCH p = SHORTEST 1 (a:Entity {id: $a})-[*1..4]-(b:Entity {id: $b}) "
        "RETURN length(p) AS hops"
    )
    rng = random.Random(1)
    for _ in range(15):
        nodes, edges = random_graph(rng)
        graph = Subgraph(nodes, edges)
        db = relate.connect(":memory:")
        try:
            for node in graph.nodes:
                db.execute("CREATE (:Entity {id: $id})", {"id": node.id})
            for edge in graph.edges:
                db.execute(
                    "MATCH (a:Entity {id: $a}), (b:Entity {id: $b}) "
                    f"CREATE (a)-[:{edge.rel_type}]->(b)",
                    {"a": edge.src_id, "b": edge.dst_id},
                )
            for target in ("n3", "n7"):
                rows = db.execute(query, {"a": "n0", "b": target}).fetchall()
                path = shortest_bridge(graph, "n0", target, rule=TimeOrder({}, {}, {}))
                assert [r["hops"] for r in rows] == ([len(path.edges)] if path else [])
        finally:
            db.close()
