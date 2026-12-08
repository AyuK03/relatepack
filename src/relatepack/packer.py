"""Pack a candidate subgraph into a small, connected, deterministic context."""

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

from relatepack.graph import Edge, Subgraph
from relatepack.time_order import TimeOrder

MAX_HOPS = 4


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


def shortest_bridge(
    graph: Subgraph, a: str, b: str, *, max_hops: int = MAX_HOPS, rule: TimeOrder | None = None
) -> Path | None:
    """Return the shortest path between two nodes that respects time order, or None.

    The rule is applied during the search, so a longer valid path is found when the shortest one
    is invalid. Among equally short paths, the one whose edges sort first wins, read from the
    smaller id, so the result does not depend on argument order.
    """
    rule = rule or TimeOrder()
    start, end = sorted((a, b))
    graph.node(end)  # KeyError for an unknown anchor, as for start below
    first = rule.extend(rule.span(()), graph.node(start))
    if start == end:
        return Path(start, end, ())

    # A node can be reached with different times, and a later arrival may be the only one that
    # can still reach the end, so the visited set holds (node, span), not just the node.
    # Each level stays sorted by path, so the first arrival at the end is the tie-break winner.
    seen = {(start, first)}
    level = [(start, first, ())]
    for _ in range(max_hops):
        next_level = []
        for node_id, span, edges in level:
            for edge in graph.edges_at(node_id):
                other = edge.other(node_id)
                reached = rule.extend(span, graph.node(other))
                if (other, reached) in seen or not reached.ok or not rule.edge_ok(graph, edge):
                    continue
                if other == end:
                    return Path(start, end, (*edges, edge))
                seen.add((other, reached))
                next_level.append((other, reached, (*edges, edge)))
        level = next_level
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
