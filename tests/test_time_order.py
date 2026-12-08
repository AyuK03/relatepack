import pytest

from relatepack.graph import Edge, Node, Subgraph
from relatepack.time_order import TimeOrder

RULE = TimeOrder()


def pr(merged_at, node_id="pr"):
    return Node(node_id, ("Entity", "PR"), {"merged_at": merged_at})


def incident(occurred_at, node_id="inc"):
    return Node(node_id, ("Entity", "Incident"), {"occurred_at": occurred_at})


@pytest.mark.parametrize(
    ("change", "effect", "ok"),
    [
        ("2026-12-01T09:00:00Z", "2026-12-01T10:00:00Z", True),
        ("2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z", True),
        ("2026-12-01T10:00:01Z", "2026-12-01T10:00:00Z", False),
        # 11:00 in India is 05:30 UTC, so comparing the text would give the wrong answer.
        ("2026-12-01T11:00:00+05:30", "2026-12-01T10:00:00Z", True),
        ("2026-12-01T10:00:01", "2026-12-01T10:00:00Z", False),
        # A date covers its whole day.
        ("2026-12-01T10:00:00Z", "2026-12-01", True),
        ("2026-12-01", "2026-12-01T10:00:00Z", True),
        ("2026-12-02", "2026-12-01", False),
        (None, "2026-12-01", True),
        ("2026-12-02", None, True),
    ],
)
def test_change_must_not_be_later_than_effect(change, effect, ok):
    nodes = [pr(change), incident(effect)]
    assert RULE.span(nodes).ok is ok
    assert RULE.span(reversed(nodes)).ok is ok
    graph = Subgraph(nodes)
    assert RULE.edge_ok(graph, Edge("inc", "CAUSED_BY", "pr")) is ok


def test_every_change_is_compared_with_every_effect():
    early, late = incident("2026-12-01", "i1"), incident("2026-12-05", "i2")
    assert not RULE.span([early, pr("2026-12-03"), late]).ok
    assert RULE.span([late, pr("2026-12-03")]).ok


def test_config_time_counts_only_on_a_causal_edge():
    config = Node("cfg", ("Config",), {"updated_at": "2026-12-05"})
    graph = Subgraph([incident("2026-12-01"), config])
    assert not RULE.edge_ok(graph, Edge("inc", "CAUSED_BY", "cfg"))
    assert RULE.edge_ok(graph, Edge("inc", "MENTIONS", "cfg"))
    assert RULE.span(graph.nodes).ok


@pytest.mark.parametrize("bad", ["yesterday", "", 20261201])
def test_malformed_time_names_the_node_and_property(bad):
    with pytest.raises(ValueError, match=r"pr\.merged_at is not an ISO 8601 time"):
        RULE.span([pr(bad)])


def test_other_schemas_are_unaffected_or_configurable():
    old = Node("old", ("Cause",), {"at": "2026-12-05"})
    new = Node("new", ("Effect",), {"at": "2026-12-01"})
    assert RULE.span([old, new]).ok
    assert not TimeOrder(changes={"Cause": "at"}, effects={"Effect": "at"}).span([old, new]).ok
