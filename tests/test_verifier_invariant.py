"""What the packer proves, the verifier accepts.

The two once disagreed on the longest path (L-016 in docs/LESSONS.md), so a correct answer was
rejected. Here random graphs that follow the D1 schema are compiled, and every proof path is put
into words: each relationship on its own, and a whole causal path as "X caused Y".
"""

import random
from collections import Counter
from itertools import pairwise

import relate

from relatepack.answer import SAYS
from relatepack.compiler import compile_question
from relatepack.cypher import write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.packer import MAX_HOPS
from relatepack.verifier import Verdict, Verifier

QUESTIONS = {
    "causal": ["Did {a} cause {b}?", "Which PR caused {inc}?", "Which config caused {inc}?"],
    "remediation": ["Did {a} fix {b}?", "Which PR fixed {inc}?"],
    "policy": ["Which ADR governs {a}?", "Does {a} violate {b}?"],
    "ownership": ["Who owns {a}?"],
    "lookup": ["How are {a} and {b} linked?"],
}


def random_store(rng):
    """Return a graph with every label, random times (some missing) and only the schema's edges."""

    def when(chance=0.85):
        return f"2026-11-{rng.randint(10, 20)}" if rng.random() < chance else None

    def make(prefix, label, count, prop=None):
        nodes = []
        for i in range(count):
            time = when() if prop else None
            nodes.append(Node(f"{prefix}-{i + 1}", (label,), {prop: time} if time else {}))
        return nodes

    services = make("svc", "Service", 5)
    configs = make("cfg", "Config", 3, "updated_at")
    prs = make("pr", "PR", 5, "merged_at")
    incidents = make("INC", "Incident", 3, "occurred_at")
    adrs, teams = make("ADR", "ADR", 2), make("team", "Team", 2)
    edges = set()

    def link(sources, rel, targets, count):
        for _ in range(count):
            a, b = rng.choice(sources), rng.choice(targets)
            if a != b:
                edges.add(Edge(a.id, rel, b.id))

    link(services, "DEPENDS_ON", services, 6)
    link(services, "READS", configs, 4)
    link(prs, "MODIFIED", [*configs, *configs, *services], 7)
    link(incidents, "AFFECTED", services, 4)
    link(adrs, "GOVERNS", [*services, *configs], 3)
    link(teams, "OWNS", services, 4)
    # As the schema requires: a cause is not later than its incident, and a fix is not earlier.
    for incident in incidents:
        pr = rng.choice(prs)
        a, b = pr.props.get("merged_at"), incident.props.get("occurred_at")
        if a and b and a != b and rng.random() < 0.6:
            edges.add(Edge(incident.id, "CAUSED_BY" if a < b else "RESOLVED_BY", pr.id))
    return Subgraph([*services, *configs, *prs, *incidents, *adrs, *teams], edges)


def causal_ends(edges):
    """Return (effect, cause) if the path runs from an effect to a change or a config, else None."""
    for path in (edges, edges[::-1]):
        steps = [(d, s) if rel == "MODIFIED" else (s, d) for s, rel, d in path]
        joined = all(x[1] == y[0] for x, y in pairwise(steps))
        if joined and path[-1][1] not in ("AFFECTED", "DEPENDS_ON"):
            return steps[0][0], steps[-1][1]
    return None


def proof_paths(data):
    """Return the pinned candidate paths, or the bridges between the anchors in the proof core."""
    if data["candidates"]:
        return [[tuple(e) for e in c["path"]] for c in data["candidates"]]
    edges = [(e["src"], e["rel"], e["dst"]) for e in data["edges"] if e["part"] == "proof"]
    if len(data["anchors"]) != 2 or not edges:
        return [[e] for e in edges]
    at, left, path = data["anchors"][0], list(edges), []
    while left:  # with two anchors the minimal core is one path
        edge = next(e for e in left if at in (e[0], e[2]))
        left.remove(edge)
        path.append(edge)
        at = edge[2] if at == edge[0] else edge[0]
    assert at == data["anchors"][1]
    return [path]


EVERY_PROOF_PATH_CAN_BE_STATED = QUESTIONS


def test_every_proof_path_can_be_stated(subtests):
    for intent in EVERY_PROOF_PATH_CAN_BE_STATED:
        with subtests.test(intent=intent):
            rng = random.Random(11)
            claims, lengths = 0, Counter()
            for _ in range(150 if intent == "causal" else 40):
                graph = random_store(rng)
                db = relate.connect(":memory:")
                write_graph(db, graph)
                try:
                    for template in QUESTIONS[intent]:
                        a, b = rng.sample([n.id for n in graph.nodes if n.labels != ("Team",)], 2)
                        question = template.format(a=a, b=b, inc=f"INC-{rng.randint(1, 3)}")
                        data = compile_question(
                            db, question, max_tokens=rng.choice([150, 450])
                        ).to_json()
                        assert data["intent"] == intent
                        if data["status"] != "GROUNDED":
                            continue
                        names = {
                            node_id: f"{node_id} [{alias}]"
                            for alias, node_id in data["aliases"].items()
                        }
                        with Verifier(data) as verifier:
                            for path in proof_paths(data):
                                texts = [
                                    f"{names[s]} {SAYS[rel]} {names[d]}." for s, rel, d in path
                                ]
                                ends = causal_ends(path) if intent == "causal" else None
                                if ends:
                                    effect, cause = names[ends[0]], names[ends[1]]
                                    texts.append(f"{cause} caused {effect}.")
                                    texts.append(f"{effect} was caused by {cause}.")
                                    texts.append(f"The root cause of {effect} is {cause}.")
                                    lengths[len(path)] += 1
                                for text in texts:
                                    finding = verifier.check(text)
                                    assert finding.verdict is Verdict.SUPPORTED, (
                                        question,
                                        text,
                                        finding.reason,
                                    )
                                    claims += 1
                finally:
                    db.close()
            assert claims > 20
            if intent == "causal":
                assert set(lengths) == set(
                    range(1, MAX_HOPS + 1)
                )  # the longest paths are in the sample
