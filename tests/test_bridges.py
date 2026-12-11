import random

import pytest
import relate

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import TimeRule
from relatepack.packer import find_bridges, shortest_bridge
from relatepack.time_order import PathRule


def causal(graph, *anchors):
    return PathRule.build(graph, anchors, TimeRule.CAUSE_NOT_AFTER_INCIDENT)


def plain(*pairs, rel="R"):
    ids = sorted({i for pair in pairs for i in pair})
    return Subgraph([Node(i) for i in ids], [Edge(a, rel, b) for a, b in pairs])


def day(node):
    """The day of the month in the node's only time, or None."""
    return next((int(v[-2:]) for k, v in node.props.items() if k != "x"), None)


def is_valid(graph, anchors, node_ids, edges, time):
    """The time rule written a second time, for whole days and paths between two anchors."""
    causal = time is TimeRule.CAUSE_NOT_AFTER_INCIDENT

    def has(node_id, label):
        return label in graph.node(node_id).labels

    def change(node_id):
        days = [day(graph.node(node_id))]
        if has(node_id, "Config"):
            days += [
                day(graph.node(e.src_id))
                for e in graph.edges
                if (e.rel_type, e.dst_id) == ("MODIFIED", node_id) and has(e.src_id, "PR")
            ]
        return None if None in days else min(days)

    def ordered(change_id, incident_id):
        a, b = change(change_id), day(graph.node(incident_id))
        return a is None or b is None or (a <= b if causal else a >= b)

    changes = [i for i in node_ids if has(i, "PR") or (causal and has(i, "Config"))]
    if not causal:
        named = {
            e.dst_id for e in graph.edges if e.rel_type == "CAUSED_BY" and has(e.src_id, "Incident")
        }
        changes = [i for i in changes if i in anchors and i not in named]
    incidents = [i for i in anchors if has(i, "Incident")]
    incidents = incidents or [i for i in node_ids if has(i, "Incident")]
    claim = "CAUSED_BY" if causal else "RESOLVED_BY"
    claims = [
        (e.dst_id, e.src_id)
        for e in edges
        if e.rel_type == claim
        and has(e.src_id, "Incident")
        and (has(e.dst_id, "PR") or (causal and has(e.dst_id, "Config")))
    ]
    return all(ordered(c, i) for c in changes for i in incidents) and all(
        ordered(c, i) for c, i in claims
    )


def brute_force(graph, a, b, max_hops, time):
    """Every simple valid path, so the search can be checked against an independent answer."""
    start, end = sorted((a, b))
    found = []

    def walk(node_id, visited, edges):
        if node_id == end:
            if is_valid(graph, (start, end), visited, edges, time):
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
        known = rng.random() < 0.9
        nodes.append(
            Node(f"n{i}", (label,), {prop: f"2026-12-0{rng.randint(1, 5)}"} if known else {})
        )
    edges = []
    for _ in range(rng.randint(6, 14)):
        src, dst = rng.sample(nodes, 2)
        rel = rng.choice(["CAUSED_BY", "MODIFIED", "READS", "RESOLVED_BY"])
        edges.append(Edge(src.id, rel, dst.id))
    return nodes, edges


def test_bridge_search_cases(subtests):
    # Longer valid path replaces a shorter time-invalid one.
    with subtests.test("longer valid replaces shorter invalid"):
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
        path = shortest_bridge(graph, "inc", "pr-early", rule=causal(graph, "inc", "pr-early"))
        assert path.node_ids == ("inc", "svc", "cfg", "pr-early")
        assert (
            shortest_bridge(graph, "inc", "pr-late", rule=causal(graph, "inc", "pr-late")) is None
        )
        path = shortest_bridge(graph, "svc", "pr-late", rule=causal(graph, "svc", "pr-late"))
        assert path.node_ids == ("pr-late", "svc")

    # Nodes can be revisited when reached via better time constraints.
    with subtests.test("revisit hub with better times"):
        graph = Subgraph(
            [
                Node("a"),
                Node("b-pr", ("PR",), {"merged_at": "2026-12-05"}),
                Node("c"),
                Node("d"),
                Node("hub"),
                Node("inc", ("Incident",), {"occurred_at": "2026-12-01"}),
                Node("z"),
            ],
            [
                Edge("a", "R", "b-pr"),
                Edge("b-pr", "R", "hub"),
                Edge("a", "R", "c"),
                Edge("c", "R", "hub"),
                Edge("hub", "R", "inc"),
                Edge("inc", "R", "z"),
            ],
        )
        path = shortest_bridge(graph, "a", "z", rule=causal(graph, "a", "z"))
        assert path.node_ids == ("a", "c", "hub", "inc", "z")

    with subtests.test("shorter invalid path reaches hub first"):
        graph = Subgraph(
            [
                Node("a"),
                Node("b-pr", ("PR",), {"merged_at": "2026-12-05"}),
                Node("c"),
                Node("d"),
                Node("hub"),
                Node("inc", ("Incident",), {"occurred_at": "2026-12-01"}),
                Node("z"),
            ],
            [
                Edge("a", "R", "b-pr"),
                Edge("b-pr", "R", "hub"),
                Edge("a", "R", "c"),
                Edge("c", "R", "d"),
                Edge("d", "R", "hub"),
                Edge("hub", "R", "inc"),
                Edge("inc", "R", "z"),
            ],
        )
        rule = causal(graph, "a", "z")
        path = shortest_bridge(graph, "a", "z", max_hops=5, rule=rule)
        assert path.node_ids == ("a", "c", "d", "hub", "inc", "z")
        assert shortest_bridge(graph, "a", "z", max_hops=5).node_ids == (
            "a",
            "b-pr",
            "hub",
            "inc",
            "z",
        )

    with subtests.test("hop limit"):
        graph = plain(("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"), ("e", "f"))
        assert len(shortest_bridge(graph, "a", "e").edges) == 4
        assert shortest_bridge(graph, "a", "f") is None
        assert len(shortest_bridge(graph, "a", "f", max_hops=5).edges) == 5

    with subtests.test("ties break on edge order and ignore argument order"):
        graph = plain(("a", "y"), ("y", "z"), ("a", "x"), ("x", "z"))
        path = shortest_bridge(graph, "a", "z")
        assert path.node_ids == ("a", "x", "z")
        assert shortest_bridge(graph, "z", "a") == path


def test_find_bridges_and_validation(subtests):
    with subtests.test("reports paths and missing pairs"):
        graph = plain(("a", "b"), ("b", "c"), ("x", "y"))
        result = find_bridges(graph, ["x", "c", "a", "c"])
        assert [(p.start, p.end) for p in result.paths] == [("a", "c")]
        assert result.missing == (("a", "x"), ("c", "x"))
        assert [e.key for e in result.edges] == [("a", "R", "b"), ("b", "R", "c")]

    with subtests.test("single anchor and unknown anchor"):
        graph = plain(("a", "b"))
        assert find_bridges(graph, ["a"]) == find_bridges(graph, [])
        assert shortest_bridge(graph, "a", "a").edges == ()
        for anchors in (["nope"], ["a", "nope"]):
            with pytest.raises(KeyError):
                find_bridges(graph, anchors)


MATCHES_BRUTE_FORCE_AND_IGNORES_INPUT_ORDER = [t for t in TimeRule if t is not TimeRule.NONE]


def test_brute_force_and_relate_comparisons(subtests):
    for time in MATCHES_BRUTE_FORCE_AND_IGNORES_INPUT_ORDER:
        with subtests.test("time rule brute force", time=time):
            rng = random.Random(0)
            rerouted = blocked = 0
            for _ in range(600):
                nodes, edges = random_graph(rng)
                graph = Subgraph(nodes, edges)
                rule = PathRule.build(graph, ["n0", "n7"], time)
                path = shortest_bridge(graph, "n0", "n7", rule=rule)
                expected = brute_force(graph, "n0", "n7", 4, time)
                assert (path.edges if path else None) == expected

                off = shortest_bridge(graph, "n0", "n7")
                rerouted += bool(path and len(path.edges) > len(off.edges))
                blocked += bool(off and not path)

                rng.shuffle(nodes)
                rng.shuffle(edges)
                anchors = ["n7", "n3", "n0"]
                shuffled = Subgraph(nodes, edges)
                assert find_bridges(
                    shuffled, anchors, rule=PathRule.build(shuffled, anchors, time)
                ) == find_bridges(
                    graph, anchors[::-1], rule=PathRule.build(graph, anchors[::-1], time)
                )
            assert blocked > 0
            if time is TimeRule.CAUSE_NOT_AFTER_INCIDENT:
                assert rerouted > 0

    with subtests.test("matches Relate SHORTEST without time rule"):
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
                    path = shortest_bridge(graph, "n0", target)
                    assert [r["hops"] for r in rows] == ([len(path.edges)] if path else [])
            finally:
                db.close()


FOLLOW = frozenset({"AFFECTED", "CAUSED_BY", "DEPENDS_ON", "READS"})
AGAINST = frozenset({"MODIFIED"})


def reads_one_way(start, edges):
    """Independent check of the causal direction: read from one end, every step goes effect to
    cause (FOLLOW along the arrow, AGAINST against it)."""

    def walks(node, edge):
        along = edge.src_id == node
        return (edge.rel_type in FOLLOW and along) or (edge.rel_type in AGAINST and not along)

    nodes = [start]
    for edge in edges:
        nodes.append(edge.other(nodes[-1]))
    forward = all(walks(n, e) for n, e in zip(nodes, edges, strict=False))
    backward = all(walks(n, e) for n, e in zip(nodes[1:], edges, strict=False))
    return forward or backward


def directed_brute_force(graph, start, end, time):
    """Every simple path that is valid in time order and reads one way; the shortest wins."""
    found = []

    def walk(node_id, visited, walked):
        if node_id == end:
            valid = is_valid(graph, (start, end), visited, walked, time)
            if valid and reads_one_way(start, walked):
                found.append(walked)
            return
        if len(walked) == 4:
            return
        for edge in graph.edges_at(node_id):
            other = edge.other(node_id)
            if other not in visited:
                walk(other, (*visited, other), (*walked, edge))

    walk(start, (start,), ())
    return min(found, key=lambda es: (len(es), [e.sort_key for e in es]), default=None)


def test_causal_direction_matches_brute_force(subtests):
    """P12.1: with a direction, the search finds the shortest path that is valid in time order and
    reads one way from effect to cause, as an exhaustive search does."""
    with subtests.test("causal direction brute force"):
        rng = random.Random(1)
        time = TimeRule.CAUSE_NOT_AFTER_INCIDENT
        kept = ruled_out = 0
        for _ in range(600):
            graph = Subgraph(*random_graph(rng))
            rule = PathRule.build(graph, ["n0", "n7"], time, follow=FOLLOW, against=AGAINST)
            path = shortest_bridge(graph, "n0", "n7", rule=rule)
            expected = directed_brute_force(graph, "n0", "n7", time)
            assert (path.edges if path else None) == expected
            plain = shortest_bridge(
                graph, "n0", "n7", rule=PathRule.build(graph, ["n0", "n7"], time)
            )
            kept += bool(path)
            ruled_out += bool(plain and not path)
        assert kept > 0 and ruled_out > 0  # paths both kept and ruled out by the direction


def test_prevention_points(subtests):
    """P12.4: a link is a prevention point on single routes, empty on redundant routes, None otherwise."""
    from relatepack.packer import prevention_points

    with subtests.test("matches brute force"):
        rng = random.Random(2)
        time = TimeRule.CAUSE_NOT_AFTER_INCIDENT
        some = none_single = 0
        for _ in range(400):
            nodes, edges = random_graph(rng)
            graph = Subgraph(nodes, edges)
            rule = PathRule.build(graph, ["n0", "n7"], time, follow=FOLLOW, against=AGAINST)
            found = prevention_points(graph, "n0", "n7", rule=rule)
            mechanism = Subgraph(nodes, [e for e in edges if e.rel_type != "CAUSED_BY"])
            routes = []

            def walk(node_id, visited, walked, mechanism=mechanism, routes=routes):
                if node_id == "n7":
                    if is_valid(mechanism, ("n0", "n7"), visited, walked, time) and reads_one_way(
                        "n0", walked
                    ):
                        routes.append(set(walked))
                    return
                if len(walked) == 4:
                    return
                for edge in mechanism.edges_at(node_id):
                    other = edge.other(node_id)
                    if other not in visited:
                        walk(other, (*visited, other), (*walked, edge))

            walk("n0", ("n0",), ())
            if not routes:
                assert found is None
                continue
            expected = sorted(set.intersection(*routes), key=lambda e: e.sort_key)
            assert list(found) == expected
            some += bool(found)
            none_single += not found
        assert some > 0 and none_single > 0

    with subtests.test("redundant route has no single prevention point"):
        nodes = [Node(i, ("Service",)) for i in ("a", "b", "c", "d")]
        one = Subgraph(nodes, [Edge("a", "DEPENDS_ON", "b"), Edge("b", "DEPENDS_ON", "d")])
        assert prevention_points(one, "a", "d") == tuple(one.edges)
        two = Subgraph(
            nodes, [*one.edges, Edge("a", "DEPENDS_ON", "c"), Edge("c", "DEPENDS_ON", "d")]
        )
        assert prevention_points(two, "a", "d") == ()
        assert prevention_points(Subgraph(nodes, []), "a", "d") is None
