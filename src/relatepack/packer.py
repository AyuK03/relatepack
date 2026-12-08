"""Pack a candidate subgraph into a small, connected, deterministic context."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from relatepack.graph import Edge, Node, Subgraph
from relatepack.time_order import Span, TimeOrder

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
