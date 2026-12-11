"""The packer's guarantees, checked together on random graphs with the D1 schema."""

import ast
import os
import random
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import relatepack
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, Query, TimeRule, default_profile
from relatepack.packer import CANDIDATES, MAX_HOPS, Status, find_bridges, pack
from relatepack.render import Form
from relatepack.time_order import PathRule
from relatepack.tokens import count_tokens

TIMES = {"PR": "merged_at", "Config": "updated_at", "Incident": "occurred_at", "ADR": "decided_at"}
SCHEMA = [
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
]
COUNTS = {"Service": 6, "PR": 6, "Config": 4, "Incident": 4, "ADR": 3, "Team": 2}
TARGETS = [None, "PR", "Config", "ADR", "Team", "Service", "Incident"]


def random_vault(rng, days=0):
    nodes = []
    for label, count in COUNTS.items():
        for i in range(count):
            props = {"title": f"{label} number {i}"}
            if label in TIMES and rng.random() < 0.85:
                when = date(2026, 11, 1) + timedelta(rng.randint(0, 20) + days)
                props[TIMES[label]] = when.isoformat()
            nodes.append(Node(f"{label.lower()}-{i}", ("Entity", label), props))
    by_label = {x: [n.id for n in nodes if x in n.labels] for x in COUNTS}
    edges = []
    for _ in range(rng.randint(25, 45)):
        src, rel, dst = rng.choice(SCHEMA)
        a, b = rng.choice(by_label[src]), rng.choice(by_label[dst])
        if a != b:
            edges.append(Edge(a, rel, b))
    return nodes, edges


def cases(count, seed=0):
    """Yield (nodes, edges, anchors, query) with every intent, target and number of anchors."""
    rng = random.Random(seed)
    for i in range(count):
        nodes, edges = random_vault(rng)
        anchors = [n.id for n in rng.sample(nodes, 1 + i % 3)]
        yield nodes, edges, anchors, Query(list(Intent)[i % 5], rng.choice(TARGETS))


def rule_for(graph, anchors, query):
    rules = default_profile().intents[query.intent]
    target = query.target if len(anchors) == 1 else None
    return PathRule.build(
        graph, anchors, rules.time_rule, edge_types=rules.edge_types, target=target
    )


def is_connected_to(graph, start):
    reached, queue = {start}, [start]
    for node_id in queue:
        for edge in graph.edges_at(node_id):
            other = edge.other(node_id)
            if other not in reached:
                reached.add(other)
                queue.append(other)
    return reached == {n.id for n in graph.nodes}


def test_packs_are_connected_minimal_and_within_budget():
    seen = {status: 0 for status in (Status.GROUNDED, Status.NO_GROUNDED_PATH)}  # no fallback
    filled = pinned = 0
    for nodes, edges, anchors, query in cases(400):
        graph = Subgraph(nodes, edges)
        result = pack(graph, anchors, max_tokens=450, query=query)
        seen[result.status] += 1
        assert result.used == count_tokens(result.text)
        assert result.used <= 450 or result.warnings
        if result.status is Status.NO_GROUNDED_PATH:
            assert result.gaps.gaps
            assert result.graph == Subgraph()
            continue

        assert is_connected_to(result.graph, result.anchors[0])
        assert set(anchors) <= {n.id for n in result.graph.nodes}
        assert set(result.graph.edges) == {*result.proof_edges, *result.fill_edges}
        assert not set(result.proof_edges) & set(result.fill_edges)
        assert set(result.citations.values()) == {n.id for n in result.graph.nodes}
        filled += bool(result.fill_edges)

        rule = rule_for(graph, anchors, query)
        proof = Subgraph(graph.nodes, result.proof_edges)
        assert all(rule.edge_ok(e) for e in result.proof_edges)
        if result.candidates:
            pinned += 1
            assert len(result.candidates) <= CANDIDATES
            assert {e for p in result.candidates for e in p.edges} == set(result.proof_edges)
            for path in result.candidates:
                assert query.target in graph.node(path.end).labels
                assert 1 <= len(path.edges) <= MAX_HOPS
                assert len(set(path.node_ids)) == len(path.edges) + 1  # so every edge is needed
            continue
        assert not find_bridges(proof, anchors, rule=rule).missing
        for edge in result.proof_edges:
            smaller = Subgraph(graph.nodes, set(result.proof_edges) - {edge})
            assert find_bridges(smaller, anchors, rule=rule).missing
    assert min(*seen.values(), filled, pinned) > 20


def test_time_order_and_intent_rules(subtests):
    with subtests.test("time order holds for asked incident"):
        checked = {rule: 0 for rule in TimeRule}
        for nodes, edges, _, query in cases(500, seed=1):
            graph = Subgraph(nodes, edges)
            for incident in (n for n in graph.nodes if "Incident" in n.labels):
                query = Query(query.intent, "PR")
                time_rule = default_profile().intents[query.intent].time_rule
                occurred = incident.props.get("occurred_at")
                if occurred is None:
                    continue
                result = pack(graph, [incident.id], max_tokens=450, query=query)
                causes = {e.dst_id for e in result.graph.edges if e.rel_type == "CAUSED_BY"}
                ends = {p.end for p in result.candidates}
                for node in result.graph.nodes:
                    merged = node.props.get("merged_at")
                    if merged is None:
                        continue
                    checked[time_rule] += 1
                    if time_rule is TimeRule.CAUSE_NOT_AFTER_INCIDENT:
                        assert merged <= occurred
                    elif time_rule is TimeRule.FIX_NOT_BEFORE_INCIDENT and node.id in ends - causes:
                        assert merged >= occurred
        assert min(checked.values()) > 20

    with subtests.test("policy, ownership, and lookup ignore time"):
        graph = Subgraph(
            [
                Node("inc", ("Incident",), {"occurred_at": "2026-11-01"}),
                Node("svc", ("Service",)),
                Node("late", ("PR",), {"merged_at": "2026-11-02"}),
            ],
            [Edge("inc", "AFFECTED", "svc"), Edge("late", "MODIFIED", "svc")],
        )
        status = {
            i: pack(graph, ["inc", "late"], max_tokens=450, query=Query(i)).status for i in Intent
        }
        assert status.pop(Intent.CAUSAL) is Status.NO_GROUNDED_PATH
        assert set(status.values()) == {Status.GROUNDED}


SAME_INPUT_GIVES_THE_SAME_PROMPT = Form


def prompts():
    return [
        pack(Subgraph(nodes, edges), anchors, max_tokens=450, query=query).sha256
        for nodes, edges, anchors, query in cases(60, seed=3)
    ]


def test_determinism_and_no_clock(subtests):
    for form in SAME_INPUT_GIVES_THE_SAME_PROMPT:
        with subtests.test("same input gives same prompt", form=form):
            rng = random.Random(2)
            for nodes, edges, anchors, query in cases(100, seed=2):
                first = pack(
                    Subgraph(nodes, edges), anchors, max_tokens=450, query=query, form=form
                )
                again = pack(
                    Subgraph(nodes, edges), anchors, max_tokens=450, query=query, form=form
                )
                rng.shuffle(nodes)
                rng.shuffle(edges)
                shuffled = Subgraph(nodes, edges + edges[:3])
                other = pack(shuffled, anchors[::-1], max_tokens=450, query=query, form=form)
                assert first == again == other
                assert first.text == other.text

    with subtests.test("independent of PYTHONHASHSEED"):
        code = "import test_packer; print(*test_packer.prompts())"
        outputs = []
        for seed in ("1", "2"):
            env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(Path(__file__).parent)}
            run = subprocess.run(
                [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
            )
            outputs.append(run.stdout.split())
        assert outputs == [prompts()] * 2

    with subtests.test("relative time shift changes nothing"):
        for seed in range(60):
            packs = []
            for days in (0, -3650):
                rng = random.Random(seed)
                nodes, edges = random_vault(rng, days)
                anchor = rng.choice(nodes).id
                query = Query(list(Intent)[seed % 5], TARGETS[seed % 7])
                result = pack(Subgraph(nodes, edges), [anchor], max_tokens=5000, query=query)
                packs.append(
                    (result.status, [e.key for e in result.proof_edges + result.fill_edges])
                )
            assert packs[0] == packs[1]

    with subtests.test("package never reads clock"):
        clocks = {"now", "utcnow", "today", "time_ns", "localtime", "gmtime"}
        for name in ("graph", "intent", "packer", "render", "time_order", "tokens"):
            source = (Path(relatepack.__file__).parent / f"{name}.py").read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                assert not (isinstance(node, ast.Attribute) and node.attr in clocks), name
                assert not (isinstance(node, ast.Import) and "time" in {a.name for a in node.names})


def test_budget_invariants(subtests):
    with subtests.test("budget floor keeps whole proof"):
        floors = 0
        for nodes, edges, anchors, query in cases(100, seed=4):
            graph = Subgraph(nodes, edges)
            full = pack(graph, anchors, max_tokens=5000, query=query)
            tiny = pack(graph, anchors, max_tokens=30, query=query)
            assert tiny.status is full.status
            assert tiny.proof_edges == full.proof_edges
            assert tiny.used > 30
            assert tiny.warnings
            assert tiny.fill_edges == ()
            floors += bool(tiny.proof_edges)
        assert floors > 20

    with subtests.test("larger budget never exceeds itself"):
        for nodes, edges, anchors, query in cases(40, seed=5):
            graph = Subgraph(nodes, edges)
            packs = [pack(graph, anchors, max_tokens=b, query=query) for b in (150, 300, 600, 1200)]
            assert len({p.proof_edges for p in packs}) == 1
            for result in packs:
                assert result.used <= result.budget or result.warnings
