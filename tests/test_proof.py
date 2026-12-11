import random

import pytest

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import TimeRule
from relatepack.packer import (
    GAP_ITEMS,
    GapReason,
    LinkType,
    Status,
    deletion_minimal,
    find_bridges,
    gaps_report,
    prove,
)
from relatepack.time_order import PathRule


def count_edges(graph):
    return 10 * len(graph.edges)


def run(graph, anchors, max_tokens=1000, **kwargs):
    return prove(graph, anchors, max_tokens=max_tokens, count_tokens=count_edges, **kwargs)


def causal(graph, anchors):
    return PathRule.build(graph, anchors, TimeRule.CAUSE_NOT_AFTER_INCIDENT)


def plain(*pairs, extra=()):
    ids = {i for pair in pairs for i in pair} | set(extra)
    return Subgraph([Node(i) for i in ids], [Edge(a, "R", b) for a, b in pairs])


def without(graph, edge):
    return Subgraph(graph.nodes, [e for e in graph.edges if e != edge])


def random_graph(rng):
    kinds = [("PR", "merged_at"), ("Incident", "occurred_at"), ("Service", "since")]
    nodes = []
    for i in range(9):
        label, prop = rng.choice(kinds)
        nodes.append(Node(f"n{i}", ("Entity", label), {prop: f"2026-12-0{rng.randint(1, 4)}"}))
    edges = []
    for _ in range(rng.randint(9, 18)):
        src, dst = rng.sample(nodes, 2)
        edges.append(Edge(src.id, rng.choice(["CAUSED_BY", "MODIFIED", "READS"]), dst.id))
    return nodes, edges


def test_proof_core_minimal_and_brute_force(subtests):
    with subtests.test("redundant cycle edge is dropped"):
        graph = plain(("a", "b"), ("b", "c"), ("a", "c"))
        core = run(graph, ["a", "b", "c"]).core
        assert [e.key for e in core.edges] == [("a", "R", "c"), ("b", "R", "c")]

    with subtests.test("core is valid, minimal, and order independent"):
        rng = random.Random(0)
        anchors = ["n0", "n4", "n8"]
        grounded = plain_rule_breaks = 0
        for _ in range(400):
            nodes, edges = random_graph(rng)
            graph = Subgraph(nodes, edges)
            rule = causal(graph, anchors)
            proof = run(graph, anchors, rule=rule)
            rng.shuffle(nodes)
            rng.shuffle(edges)
            shuffled = Subgraph(nodes, edges)
            assert run(shuffled, anchors[::-1], rule=causal(shuffled, anchors)) == proof

            bridges = find_bridges(graph, anchors, rule=rule)
            assert (proof.status is Status.GROUNDED) is (not bridges.missing)
            if proof.core is None:
                assert proof.gaps.gaps
                continue
            grounded += 1
            assert set(proof.core.edges) <= set(bridges.edges)
            assert not find_bridges(proof.core, anchors, rule=rule).missing
            for edge in proof.core.edges:
                assert find_bridges(without(proof.core, edge), anchors, rule=rule).missing
            touched = {i for e in proof.core.edges for i in (e.src_id, e.dst_id)}
            assert {n.id for n in proof.core.nodes} == touched | set(anchors)

            loose = deletion_minimal(graph, bridges.edges, anchors)
            plain_rule_breaks += bool(find_bridges(loose, anchors, rule=rule).missing)
        assert grounded > 0
        assert plain_rule_breaks > 0

    with (
        subtests.test("deletion_minimal rejects edges that do not connect"),
        pytest.raises(ValueError, match="do not connect"),
    ):
        deletion_minimal(plain(("a", "b")), [], ["a", "b"])


def test_anchor_edge_cases(subtests):
    with subtests.test("single anchor grounded without edges"):
        proof = run(plain(("a", "b")), ["a", "a"])
        assert proof.status is Status.GROUNDED
        assert [n.id for n in proof.core.nodes] == ["a"]
        assert proof.core.edges == ()

    for label, graph in (("empty", Subgraph()), ("non-empty", plain(("a", "b")))):
        with subtests.test("no anchors not grounded", graph=label):
            proof = run(graph, [])
            assert (proof.status, proof.core) == (Status.NO_GROUNDED_PATH, None)
            assert (proof.gaps.gaps, proof.gaps.connected, proof.gaps.nearest) == ((), (), ())

    with subtests.test("unknown anchor fails"), pytest.raises(KeyError):
        run(plain(("a", "b")), ["a", "nope"])


def test_gaps_report(subtests):
    with subtests.test("gap because of time order shows rejected path"):
        graph = Subgraph(
            [
                Node("inc", ("Incident",), {"occurred_at": "2026-12-01"}),
                Node("svc", ("Service",)),
                Node("pr", ("PR",), {"merged_at": "2026-12-02"}),
            ],
            [Edge("inc", "AFFECTED", "svc"), Edge("pr", "MODIFIED", "svc")],
        )
        proof = run(graph, ["pr", "inc"], rule=causal(graph, ["pr", "inc"]))
        assert proof.status is Status.NO_GROUNDED_PATH
        assert proof.core is None
        (gap,) = proof.gaps.gaps
        assert gap.reason is GapReason.TIME_ORDER
        assert gap.rejected.node_ids == ("inc", "svc", "pr")
        assert gap.missing_links == ()
        assert proof.gaps.nearest == (("inc", (("svc", 1),)), ("pr", ()))

    with subtests.test("gap because nodes too far apart"):
        graph = plain(("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"), ("e", "f"))
        (gap,) = gaps_report(graph, ["a", "f"]).gaps
        assert gap.reason is GapReason.TOO_FAR
        assert len(gap.rejected.edges) == 5
        assert run(graph, ["a", "f"], max_hops=5).status is Status.GROUNDED

    with subtests.test("disconnected gap lists link types"):

        def node(node_id, label):
            return Node(node_id, ("Entity", label))

        graph = Subgraph(
            [
                node("inc", "Incident"),
                node("svc-a", "Service"),
                node("svc-b", "Service"),
                node("cfg", "Config"),
                node("team", "Team"),
            ],
            [
                Edge("inc", "AFFECTED", "svc-a"),
                Edge("svc-b", "READS", "cfg"),
                Edge("team", "OWNS", "svc-b"),
            ],
        )
        report = gaps_report(graph, ["cfg", "inc", "svc-b"])
        assert report.connected == (("cfg", "svc-b"),)
        assert [(g.start, g.end, g.reason) for g in report.gaps] == [
            ("cfg", "inc", GapReason.DISCONNECTED),
            ("inc", "svc-b", GapReason.DISCONNECTED),
        ]
        assert report.gaps[0].rejected is None
        assert report.gaps[0].missing_links == (
            LinkType("Incident", "AFFECTED", "Service"),
            LinkType("Service", "READS", "Config"),
            LinkType("Team", "OWNS", "Service"),
        )
        assert dict(report.nearest)["cfg"] == (("svc-b", 1), ("team", 2))

    with subtests.test("nearest nodes limited and sorted"):
        graph = plain(*[("a", f"n{i}") for i in range(9)], extra=["z"])
        nearest = dict(gaps_report(graph, ["a", "z"]).nearest)
        assert nearest["a"] == tuple((f"n{i}", 1) for i in range(GAP_ITEMS))
        assert nearest["z"] == ()


BUDGET_MUST_BE_POSITIVE = [0, -1]


def test_budget_floor_and_validation(subtests):
    with subtests.test("budget floor returns whole core with warning"):
        graph = plain(("a", "b"), ("b", "c"))
        fits = run(graph, ["a", "c"], max_tokens=20)
        over = run(graph, ["a", "c"], max_tokens=19)
        assert (fits.tokens, fits.warnings) == (20, ())
        assert over.status is Status.GROUNDED
        assert over.core == fits.core
        assert over.warnings == ("proof core exceeds budget: 20 tokens, budget 19; returned whole",)

    for budget in BUDGET_MUST_BE_POSITIVE:
        with (
            subtests.test("budget must be positive", budget=budget),
            pytest.raises(ValueError, match="max_tokens must be positive"),
        ):
            run(plain(("a", "b")), ["a"], max_tokens=budget)
