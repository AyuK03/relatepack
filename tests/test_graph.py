import random
from dataclasses import FrozenInstanceError

import pytest

from relatepack.graph import Edge, Node, Subgraph

NODES = [Node("svc-b", ("Service", "Entity")), Node("cfg-a", ("Config",)), Node("pr-1", ("PR",))]
EDGES = [
    Edge("svc-b", "READS", "cfg-a"),
    Edge("pr-1", "MODIFIED", "svc-b"),
    Edge("pr-1", "MODIFIED", "cfg-a", {"diff": "2 -> 3"}),
    Edge("pr-1", "MODIFIED", "cfg-a", {"diff": "1 -> 2"}),
]


PROPERTIES_ARE_COMPARED_COPIED_AND_READ_ONLY = [
    lambda p: Node("n", (), p),
    lambda p: Edge("a", "R", "b", p),
]
VALUES_WITHOUT_A_STABLE_FORM_ARE_REJECTED = [(object(), TypeError), (float("nan"), ValueError)]


def test_node_and_properties(subtests):
    # Nodes normalize label order and ignore property insertion order.
    with subtests.test("node ignores label and property order"):
        a = Node("n", ("Service", "Entity", "Service"), {"x": 1, "y": [1, 2]})
        b = Node("n", ("Entity", "Service"), {"y": [1, 2], "x": 1})
        assert a == b
        assert hash(a) == hash(b)
        assert a.labels == ("Entity", "Service")
        assert list(b.props) == ["x", "y"]

    with (
        subtests.test("single string labels rejected"),
        pytest.raises(TypeError, match="collection of strings"),
    ):
        Node("n", "Service")

    # Properties on nodes and edges are copied on construction and read-only.
    for make in PROPERTIES_ARE_COMPARED_COPIED_AND_READ_ONLY:
        with subtests.test("properties copied and read-only", make=make):
            source = {"tags": ["x"]}
            value = make(source)
            source["tags"].append("y")
            assert value.props == {"tags": ["x"]}
            assert value == make({"tags": ["x"]})
            assert value != make(source)
            assert make({"v": 1}) != make({"v": True})
            with pytest.raises(TypeError):
                value.props["tags"] = []
            with pytest.raises(FrozenInstanceError):
                value.props = {}

    for bad, error in VALUES_WITHOUT_A_STABLE_FORM_ARE_REJECTED:
        with subtests.test("unstable value rejected", bad=bad), pytest.raises(error):
            Node("n", (), {"bad": bad})


def test_edge_and_subgraph_ordering(subtests):
    with subtests.test("edge direction and other"):
        edge = Edge("a", "R", "b")
        assert edge != Edge("b", "R", "a")
        assert (edge.other("a"), edge.other("b")) == ("b", "a")
        assert Edge("a", "R", "a").other("a") == "a"
        with pytest.raises(ValueError, match="not an endpoint"):
            edge.other("c")

    with subtests.test("subgraph order is fixed"):
        graph = Subgraph(NODES, EDGES)
        assert [n.id for n in graph.nodes] == ["cfg-a", "pr-1", "svc-b"]
        assert [(e.key, dict(e.props)) for e in graph.edges] == [
            (("pr-1", "MODIFIED", "cfg-a"), {"diff": "1 -> 2"}),
            (("pr-1", "MODIFIED", "cfg-a"), {"diff": "2 -> 3"}),
            (("pr-1", "MODIFIED", "svc-b"), {}),
            (("svc-b", "READS", "cfg-a"), {}),
        ]

    with subtests.test("shuffled and repeated input gives same subgraph"):
        expected = Subgraph(NODES, EDGES)
        rng = random.Random(0)
        for _ in range(50):
            nodes, edges = NODES * 2, EDGES * 2
            rng.shuffle(nodes)
            rng.shuffle(edges)
            graph = Subgraph(iter(nodes), iter(edges))
            assert graph == expected
            assert hash(graph) == hash(expected)
            assert repr(graph) == repr(expected)
            for node in expected.nodes:
                assert graph.edges_at(node.id) == expected.edges_at(node.id)

    with subtests.test("empty subgraph"):
        assert Subgraph().nodes == Subgraph().edges == ()


def test_subgraph_lookup_and_validation(subtests):
    with subtests.test("lookup and incident edges"):
        loop = Edge("cfg-a", "LINKS_TO", "cfg-a")
        graph = Subgraph([*NODES, Node("alone")], [*EDGES, loop])
        assert graph.node("pr-1") == NODES[2]
        assert graph.edges_at("svc-b") == (EDGES[1], EDGES[0])
        assert graph.edges_at("cfg-a").count(loop) == 1
        assert graph.edges_at("alone") == ()
        with pytest.raises(KeyError):
            graph.node("missing")
        with pytest.raises(KeyError):
            graph.edges_at("missing")

    with (
        subtests.test("conflicting nodes rejected"),
        pytest.raises(ValueError, match="conflicting definitions of node 'n'"),
    ):
        Subgraph([Node("n", (), {"v": 1}), Node("n", (), {"v": 2})])

    with (
        subtests.test("missing endpoint rejected"),
        pytest.raises(ValueError, match="missing node 'b'"),
    ):
        Subgraph([Node("a")], [Edge("a", "R", "b")])
