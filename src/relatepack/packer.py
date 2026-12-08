"""Pack a candidate subgraph into a small, connected, deterministic context."""

import heapq
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from itertools import combinations
from types import MappingProxyType
from typing import Any

from relatepack.graph import Edge, Node, Subgraph
from relatepack.render import DEFAULT_DISPLAY, Display, Form, Rendered, Renderer, make_aliases
from relatepack.time_order import Span, TimeOrder, parse_time

MAX_HOPS = 4
GAP_ITEMS = 5  # nearest nodes per anchor and missing links per pair in a gaps report
ANY_TIME = TimeOrder(changes={}, effects={}, causes={})


@dataclass(frozen=True)
class Path:
    """A path from start to end. Edges may be walked against their direction."""

    start: str
    end: str
    edges: tuple[Edge, ...]

    @property
    def node_ids(self) -> tuple[str, ...]:
        ids = [self.start]
        for edge in self.edges:
            ids.append(edge.other(ids[-1]))
        return tuple(ids)


@dataclass(frozen=True)
class Bridges:
    """One path per connected anchor pair, and the pairs that have none, both in pair order."""

    paths: tuple[Path, ...]
    missing: tuple[tuple[str, str], ...]

    @property
    def edges(self) -> tuple[Edge, ...]:
        """The union of all path edges, sorted."""
        return tuple(sorted({e for p in self.paths for e in p.edges}, key=lambda e: e.sort_key))


def _search(
    graph: Subgraph, start: str, max_hops: int, rule: TimeOrder
) -> Iterator[tuple[str, tuple[Edge, ...]]]:
    """Yield (node id, edges walked) for valid paths from start, in (length, edge order).

    A node can be reached with different times, and a later arrival may be the only one that can
    still go further, so the visited set holds (node, span) and a node may be yielded repeatedly.
    """
    first = rule.span([graph.node(start)])
    seen = {(start, first)}
    level: list[tuple[str, Span, tuple[Edge, ...]]] = [(start, first, ())]
    for _ in range(max_hops):
        next_level = []
        for node_id, span, edges in level:
            for edge in graph.edges_at(node_id):
                other = edge.other(node_id)
                reached = rule.extend(span, graph.node(other))
                if (other, reached) in seen or not reached.ok or not rule.edge_ok(graph, edge):
                    continue
                seen.add((other, reached))
                next_level.append((other, reached, (*edges, edge)))
                yield other, (*edges, edge)
        if not next_level:
            return
        level = next_level


def shortest_bridge(
    graph: Subgraph, a: str, b: str, *, max_hops: int = MAX_HOPS, rule: TimeOrder | None = None
) -> Path | None:
    """Return the shortest path between two nodes that respects time order, or None.

    The rule is applied during the search, so a longer valid path is found when the shortest one
    is invalid. Among equally short paths, the one whose edges sort first wins, read from the
    smaller id, so the result does not depend on argument order.
    """
    start, end = sorted((a, b))
    graph.node(start), graph.node(end)  # KeyError for an unknown anchor
    if start == end:
        return Path(start, end, ())
    for node_id, edges in _search(graph, start, max_hops, rule or TimeOrder()):
        if node_id == end:
            return Path(start, end, edges)
    return None


def find_bridges(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: TimeOrder | None = None,
) -> Bridges:
    """Find the shortest valid path between every pair of anchors."""
    ids = sorted(set(anchors))
    for anchor in ids:
        graph.node(anchor)  # KeyError for an unknown anchor, even when it is the only one
    paths, missing = [], []
    for a, b in combinations(ids, 2):
        path = shortest_bridge(graph, a, b, max_hops=max_hops, rule=rule)
        if path is None:
            missing.append((a, b))
        else:
            paths.append(path)
    return Bridges(tuple(paths), tuple(missing))


def deletion_minimal(
    graph: Subgraph,
    edges: Iterable[Edge],
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: TimeOrder | None = None,
) -> Subgraph:
    """Drop every edge the anchors can do without, visiting edges in sort order.

    "Connected" means joined by a valid bridge: plain connectivity could leave a pair joined only
    by a path that breaks time order or the hop limit. Removing edges never creates a valid path,
    so one pass is enough: every edge that remains is needed.
    """
    ids = sorted(set(anchors))

    def build(kept: Iterable[Edge]) -> Subgraph:
        kept = tuple(kept)
        node_ids = {*ids, *(i for e in kept for i in (e.src_id, e.dst_id))}
        return Subgraph((graph.node(i) for i in node_ids), kept)

    core = build(edges)
    if find_bridges(core, ids, max_hops=max_hops, rule=rule).missing:
        raise ValueError("the edges do not connect every anchor pair")
    for edge in core.edges:
        smaller = build(e for e in core.edges if e != edge)
        if not find_bridges(smaller, ids, max_hops=max_hops, rule=rule).missing:
            core = smaller
    return core


class GapReason(StrEnum):
    TIME_ORDER = "time_order"  # a path exists within the hop limit, but breaks time order
    TOO_FAR = "too_far"  # the nodes connect only beyond the hop limit
    DISCONNECTED = "disconnected"  # no path of any length in the candidate graph


@dataclass(frozen=True, order=True)
class LinkType:
    """A relationship type with the labels it joins."""

    src_label: str
    rel_type: str
    dst_label: str


@dataclass(frozen=True)
class Gap:
    """Why one anchor pair has no grounded path."""

    start: str
    end: str
    reason: GapReason
    rejected: Path | None  # the shortest path that was not accepted, if there is one
    missing_links: tuple[LinkType, ...]  # types used in this graph that could join the two sides


@dataclass(frozen=True)
class GapsReport:
    """What is missing when the anchors do not all connect."""

    gaps: tuple[Gap, ...]
    connected: tuple[tuple[str, str], ...]
    nearest: tuple[tuple[str, tuple[tuple[str, int], ...]], ...]  # anchor -> (node id, hops)


def _reach(graph: Subgraph, start: str, max_hops: int, rule: TimeOrder) -> dict[str, int]:
    """Return hops to every validly reachable node, start first."""
    hops = {start: 0}
    for node_id, edges in _search(graph, start, max_hops, rule):
        hops.setdefault(node_id, len(edges))
    return hops


def _missing_links(
    graph: Subgraph, side_a: dict[str, int], side_b: dict[str, int]
) -> tuple[LinkType, ...]:
    """Return link types that could join the two sides, those nearest the anchors first."""
    shared = set.intersection(*(set(n.labels) for n in graph.nodes))

    def labels(node: Node) -> tuple[str, ...]:
        # A label on every node, such as Entity, says nothing about which nodes a type joins.
        return tuple(x for x in node.labels if x not in shared) or node.labels

    def label_hops(side: dict[str, int]) -> dict[str, int]:
        result: dict[str, int] = {}
        for node_id, hops in side.items():
            for label in labels(graph.node(node_id)):
                result[label] = min(hops, result.get(label, hops))
        return result

    types = {
        LinkType(src, edge.rel_type, dst)
        for edge in graph.edges
        for src in labels(graph.node(edge.src_id))
        for dst in labels(graph.node(edge.dst_id))
    }
    a, b = label_hops(side_a), label_hops(side_b)
    ranked = []
    for link in types:
        costs = [
            x[link.src_label] + y[link.dst_label]
            for x, y in ((a, b), (b, a))
            if link.src_label in x and link.dst_label in y
        ]
        if costs:
            ranked.append((min(costs), link))
    return tuple(link for _, link in sorted(ranked)[:GAP_ITEMS])


def gaps_report(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: TimeOrder | None = None,
) -> GapsReport:
    """Explain which anchor pairs do not connect, why, and what could connect them."""
    rule = rule or TimeOrder()
    ids = sorted(set(anchors))
    bridges = find_bridges(graph, ids, max_hops=max_hops, rule=rule)
    reach = {i: _reach(graph, i, max_hops, rule) for i in ids}
    gaps = []
    for a, b in bridges.missing:
        rejected = shortest_bridge(graph, a, b, max_hops=len(graph.nodes), rule=ANY_TIME)
        if rejected is None:
            reason = GapReason.DISCONNECTED
        elif len(rejected.edges) <= max_hops:
            reason = GapReason.TIME_ORDER
        else:
            reason = GapReason.TOO_FAR
        # When time order is the problem, a new link would not make the cause any earlier.
        links = () if reason is GapReason.TIME_ORDER else _missing_links(graph, reach[a], reach[b])
        gaps.append(Gap(a, b, reason, rejected, links))
    nearest = tuple(
        (i, tuple(sorted(reach[i].items(), key=lambda item: (item[1], item[0]))[1 : GAP_ITEMS + 1]))
        for i in ids
    )
    return GapsReport(tuple(gaps), tuple((p.start, p.end) for p in bridges.paths), nearest)


class Status(StrEnum):
    GROUNDED = "GROUNDED"
    NO_GROUNDED_PATH = "NO_GROUNDED_PATH"


@dataclass(frozen=True)
class Proof:
    """The proof core when the anchors connect, otherwise a gaps report."""

    status: Status
    anchors: tuple[str, ...]
    core: Subgraph | None = None
    tokens: int = 0
    gaps: GapsReport | None = None
    warnings: tuple[str, ...] = ()


def prove(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_tokens: int,
    count_tokens: Callable[[Subgraph], int],
    max_hops: int = MAX_HOPS,
    rule: TimeOrder | None = None,
) -> Proof:
    """Build the proof core, or report why there is none.

    Budget-floor rule: a core over max_tokens is returned whole with a warning, never truncated.
    No anchors means nothing is grounded. One anchor is grounded by itself, with no edges.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    ids = tuple(sorted(set(anchors)))
    bridges = find_bridges(graph, ids, max_hops=max_hops, rule=rule)
    if not ids or bridges.missing:
        report = gaps_report(graph, ids, max_hops=max_hops, rule=rule)
        return Proof(Status.NO_GROUNDED_PATH, ids, gaps=report)
    core = deletion_minimal(graph, bridges.edges, ids, max_hops=max_hops, rule=rule)
    tokens = count_tokens(core)
    warnings = ()
    if tokens > max_tokens:
        warnings = (
            f"proof core exceeds budget: {tokens} tokens, budget {max_tokens}; returned whole",
        )
    return Proof(Status.GROUNDED, ids, core=core, tokens=tokens, warnings=warnings)


@dataclass(frozen=True)
class Scoring:
    """Fill weights (v1.0 values) and the labels they use. Tune on dev questions only."""

    on_bridge: float = 3.0
    closeness: float = 1.5
    recency: float = 1.0
    policy: float = 0.75
    policy_labels: frozenset[str] = frozenset({"ADR"})
    times: Mapping[str, str] = field(
        default_factory=lambda: {
            "PR": "merged_at",
            "Config": "updated_at",
            "Incident": "occurred_at",
            "ADR": "decided_at",
        }
    )


def score_edges(
    graph: Subgraph, anchors: Iterable[str], bridge_edges: Iterable[Edge], scoring: Scoring
) -> dict[Edge, float]:
    """Score every edge connected to an anchor.

    hop_distance is 1 for an edge that touches an anchor. recency_norm places the later endpoint
    between the oldest (0) and newest (1) time in the candidate graph; an edge without times gets 0.
    """
    distance = dict.fromkeys(anchors, 0)
    queue = list(distance)
    for node_id in queue:  # grows while it is read: a breadth-first walk from all anchors
        for edge in graph.edges_at(node_id):
            other = edge.other(node_id)
            if other not in distance:
                distance[other] = distance[node_id] + 1
                queue.append(other)

    when: dict[str, datetime] = {}
    for node in graph.nodes:
        for label in node.labels:
            prop = scoring.times.get(label)
            if prop and node.props.get(prop) is not None:
                when[node.id] = parse_time(node.props[prop], node.id, prop)[0]
    oldest, newest = min(when.values(), default=None), max(when.values(), default=None)

    def recency(edge: Edge) -> float:
        times = [when[i] for i in (edge.src_id, edge.dst_id) if i in when]
        if not times or oldest == newest:
            return 0.0
        return (max(times) - oldest) / (newest - oldest)

    def is_policy(edge: Edge) -> bool:
        ends = (graph.node(edge.src_id), graph.node(edge.dst_id))
        return any(scoring.policy_labels.intersection(n.labels) for n in ends)

    bridges = set(bridge_edges)
    return {
        edge: scoring.on_bridge * (edge in bridges)
        + scoring.closeness / (min(distance[edge.src_id], distance[edge.dst_id]) + 1)
        + scoring.recency * recency(edge)
        + scoring.policy * is_policy(edge)
        for edge in graph.edges
        if edge.src_id in distance
    }


def _with_edge(graph: Subgraph, packed: Subgraph, edge: Edge) -> Subgraph:
    ends = (graph.node(edge.src_id), graph.node(edge.dst_id))
    return Subgraph((*packed.nodes, *ends), (*packed.edges, edge))


def fill(
    graph: Subgraph,
    core: Subgraph,
    scores: Mapping[Edge, float],
    *,
    fits: Callable[[Subgraph, tuple[Edge, ...]], bool],
    rule: TimeOrder,
) -> tuple[Subgraph, tuple[Edge, ...]]:
    """Grow the core with the best adjacent edges that fit. Return the pack and its fill edges.

    An edge that did not fit is tried again if its far node is packed later through another edge,
    because it then costs less.
    """
    packed, added = core, ()
    heap: list[tuple[float, tuple[str, str, str, str], Edge]] = []
    queued: set[Edge] = set()

    def push(node_id: str) -> None:
        for edge in graph.edges_at(node_id):
            if edge not in queued and edge not in packed.edges and rule.edge_ok(graph, edge):
                queued.add(edge)
                heapq.heappush(heap, (-scores[edge], edge.sort_key, edge))

    for node in core.nodes:
        push(node.id)
    while heap:
        _, _, edge = heapq.heappop(heap)
        queued.discard(edge)
        have = {n.id for n in packed.nodes}
        new = sorted({edge.src_id, edge.dst_id} - have)
        # Only a new node can break time order. Comparing it with the pack, rather than checking
        # the whole pack, still works when two separate bridges already hold unrelated times.
        if rule.span(graph.node(i) for i in new).conflicts(rule.span(packed.nodes)):
            continue
        trial = _with_edge(graph, packed, edge)
        if not fits(trial, (*added, edge)):
            continue
        packed, added = trial, (*added, edge)
        for node_id in new:
            push(node_id)
    return packed, added


@dataclass(frozen=True)
class PackResult:
    """A compiled prompt and everything needed to check an answer against it."""

    status: Status
    text: str
    sha256: str
    budget: int
    used: int
    anchors: tuple[str, ...]
    graph: Subgraph  # the facts in the prompt; empty when nothing is grounded
    proof_edges: tuple[Edge, ...] = ()
    fill_edges: tuple[Edge, ...] = ()
    citations: Mapping[str, str] = field(default_factory=dict)  # alias in the text -> node id
    gaps: GapsReport | None = None
    warnings: tuple[str, ...] = ()


def pack(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_tokens: int,
    form: Form = Form.TEXT,
    max_hops: int = MAX_HOPS,
    rule: TimeOrder | None = None,
    scoring: Scoring | None = None,
    display: Display = DEFAULT_DISPLAY,
) -> PackResult:
    """Compile a candidate graph into a prompt of at most max_tokens.

    The budget covers the whole text, header included. It is exceeded only by the budget-floor rule,
    or by the reasons in a NO_GROUNDED_PATH notice; both add a warning.
    """
    rule, scoring = rule or TimeOrder(), scoring or Scoring()
    anchors = tuple(anchors)
    aliases = make_aliases(n.id for n in graph.nodes)
    renderer = Renderer(aliases, max_tokens, form, display)

    def result(rendered: Rendered, **kwargs: Any) -> PackResult:
        return PackResult(
            text=rendered.text,
            sha256=rendered.sha256,
            budget=max_tokens,
            used=rendered.tokens,
            citations=MappingProxyType({aliases[i]: i for i in rendered.node_ids}),
            **kwargs,
        )

    proof = prove(
        graph,
        anchors,
        max_tokens=max_tokens,
        count_tokens=lambda core: renderer.pack(core, core.edges).tokens,
        max_hops=max_hops,
        rule=rule,
    )
    if proof.core is None:
        rendered = renderer.gaps(graph, proof.anchors, proof.gaps)
        warnings = proof.warnings
        if rendered.tokens > max_tokens:
            warnings += (
                f"gaps report exceeds budget: {rendered.tokens} tokens, budget {max_tokens}",
            )
        return result(
            rendered,
            status=proof.status,
            anchors=proof.anchors,
            graph=Subgraph(),
            gaps=proof.gaps,
            warnings=warnings,
        )

    core, packed, added = proof.core, proof.core, ()
    if proof.tokens <= max_tokens:
        bridges = find_bridges(graph, proof.anchors, max_hops=max_hops, rule=rule)
        packed, added = fill(
            graph,
            core,
            score_edges(graph, proof.anchors, bridges.edges, scoring),
            fits=lambda g, extra: renderer.pack(g, core.edges, extra).tokens <= max_tokens,
            rule=rule,
        )
    return result(
        renderer.pack(packed, core.edges, added),
        status=proof.status,
        anchors=proof.anchors,
        graph=packed,
        proof_edges=core.edges,
        fill_edges=added,
        warnings=proof.warnings,
    )
