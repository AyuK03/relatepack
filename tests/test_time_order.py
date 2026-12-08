import pytest

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import TimeRule
from relatepack.packer import shortest_bridge
from relatepack.time_order import PathRule, reference_time

CAUSAL = TimeRule.CAUSE_NOT_AFTER_INCIDENT
FIX = TimeRule.FIX_NOT_BEFORE_INCIDENT


def pr(merged_at, node_id="pr"):
    return Node(node_id, ("Entity", "PR"), {"merged_at": merged_at})


def incident(occurred_at, node_id="inc"):
    return Node(node_id, ("Entity", "Incident"), {"occurred_at": occurred_at})


def config(updated_at, node_id="cfg"):
    return Node(node_id, ("Entity", "Config"), {"updated_at": updated_at})


def joined(nodes, edges, time, a="inc", b="pr", anchors=None):
    graph = Subgraph(nodes, [Edge(*e) for e in edges])
    rule = PathRule.build(graph, anchors or [a, b], time)
    return shortest_bridge(graph, a, b, rule=rule) is not None


@pytest.mark.parametrize(
    ("change", "effect", "cause_ok", "fix_ok"),
    [
        ("2026-12-01T09:00:00Z", "2026-12-01T10:00:00Z", True, False),
        ("2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z", True, True),
        ("2026-12-01T10:00:01Z", "2026-12-01T10:00:00Z", False, True),
        # 11:00 in India is 05:30 UTC, so comparing the text would give the wrong answer.
        ("2026-12-01T11:00:00+05:30", "2026-12-01T10:00:00Z", True, False),
        ("2026-12-01T10:00:01", "2026-12-01T10:00:00Z", False, True),
        # A date covers its whole day.
        ("2026-12-01T10:00:00Z", "2026-12-01", True, True),
        ("2026-12-01", "2026-12-01T10:00:00Z", True, True),
        ("2026-12-02", "2026-12-01", False, True),
        (None, "2026-12-01", True, True),
        ("2026-12-02", None, True, True),
    ],
)
def test_order_of_a_change_and_an_incident(change, effect, cause_ok, fix_ok):
    nodes = [pr(change), incident(effect), Node("svc", ("Service",))]
    chain = [("inc", "AFFECTED", "svc"), ("pr", "MODIFIED", "svc")]
    assert joined(nodes, chain, CAUSAL) is cause_ok
    assert joined(nodes, [("inc", "CAUSED_BY", "pr")], CAUSAL) is cause_ok
    assert joined(nodes, chain, FIX) is fix_ok
    assert joined(nodes, [("inc", "RESOLVED_BY", "pr")], FIX) is fix_ok
    assert joined(nodes, chain, TimeRule.NONE)


def test_only_the_incident_asked_about_counts():
    # The path passes an older incident, which says nothing about what caused "inc".
    nodes = [incident("2026-12-05"), incident("2026-12-01", "old"), pr("2026-12-03"), Node("svc")]
    edges = [("inc", "AFFECTED", "svc"), ("old", "AFFECTED", "svc"), ("old", "LINKED", "pr")]
    assert joined(nodes, edges, CAUSAL)
    # Without an incident anchor, the incidents on the path are all there is to compare with.
    assert not joined(nodes, edges, CAUSAL, a="svc")
    # An incident anchor counts even when it is not on this path.
    assert not joined([*nodes[1:], incident("2026-12-02")], edges, CAUSAL, "pr", "svc", ["inc"])


def test_two_incident_anchors():
    nodes = [
        incident("2026-12-01", "i1"),
        incident("2026-12-05", "i2"),
        pr("2026-12-03"),
        Node("s"),
    ]
    edges = [("i1", "R", "pr"), ("i2", "R", "pr"), ("pr", "R", "s")]
    anchors = ["i1", "i2", "pr", "s"]
    assert not joined(nodes, edges, CAUSAL, "i1", "pr", anchors)
    assert joined(nodes, edges, CAUSAL, "i2", "pr", anchors)
    assert not joined(nodes, edges, CAUSAL, "i1", "i2", anchors)  # a shared cause precedes both
    assert joined(nodes, edges, CAUSAL, "pr", "s", anchors)  # it can be the cause of one of them


def test_config_counts_from_its_earliest_known_change():
    nodes = [incident("2026-12-03"), config("2026-12-05"), Node("svc")]
    edges = [("inc", "AFFECTED", "svc"), ("svc", "READS", "cfg")]
    assert not joined(nodes, edges, CAUSAL, b="cfg")
    assert not joined(nodes, [("inc", "CAUSED_BY", "cfg")], CAUSAL, b="cfg")
    assert joined([nodes[0], config("2026-12-02"), nodes[2]], edges, CAUSAL, b="cfg")
    # The later update may be the fix; the config had already been changed before the incident.
    for merged_at, ok in (("2026-12-02", True), ("2026-12-04", False), (None, True)):
        changed = [*edges, ("pr", "MODIFIED", "cfg")]
        assert joined([*nodes, pr(merged_at)], changed, CAUSAL, b="cfg") is ok


def test_a_known_cause_is_not_judged_as_the_fix():
    nodes = [incident("2026-12-03"), pr("2026-12-01"), Node("svc")]
    chain = [("inc", "AFFECTED", "svc"), ("pr", "MODIFIED", "svc")]
    assert not joined(nodes, chain, FIX)
    assert joined(nodes, [*chain, ("inc", "CAUSED_BY", "pr")], FIX)


def test_undated_nodes_are_listed_only_when_a_rule_needs_them():
    graph = Subgraph([incident(None), pr(None), config(None), pr("2026-12-01", "dated")])
    assert PathRule.build(graph, [], CAUSAL).undated == {"inc", "pr", "cfg"}
    assert PathRule.build(graph, [], FIX).undated == {"inc", "pr"}
    assert PathRule.build(graph, [], TimeRule.NONE).undated == frozenset()


@pytest.mark.parametrize("bad", ["yesterday", "", 20261201])
def test_malformed_time_names_the_node_and_property(bad):
    with pytest.raises(ValueError, match=r"pr\.merged_at is not an ISO 8601 time"):
        PathRule.build(Subgraph([pr(bad)]), [], CAUSAL)


def test_reference_is_the_latest_anchor_time_or_the_latest_in_the_graph():
    graph = Subgraph([incident("2026-12-03"), pr("2026-12-01"), pr("2026-12-09", "new"), Node("s")])

    def day(*anchors):
        return reference_time(graph, anchors).day

    assert (day("inc"), day("inc", "pr"), day("s"), day()) == (3, 3, 9, 9)
    assert reference_time(Subgraph([Node("s")]), ["s"]) is None
