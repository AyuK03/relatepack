"""Pack a candidate subgraph into a small, connected, deterministic context."""

import heapq
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from itertools import combinations
from types import MappingProxyType
from typing import Any

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import LOOKUP, Profile, Query, default_profile
from relatepack.render import DEFAULT_DISPLAY, Display, Form, Rendered, Renderer, make_aliases
from relatepack.time_order import ALL_TIMES, PathRule, PathState, node_time, reference_time

MAX_HOPS = 4
CANDIDATES = 3  # best answers to a single-anchor question that are pinned as its proof core
GAP_ITEMS = 5  # nearest nodes per anchor and missing links per pair in a gaps report
ANY_PATH = PathRule()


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
    graph: Subgraph, start: str, max_hops: int, rule: PathRule, end: str | None = None
) -> Iterator[tuple[str, tuple[Edge, ...]]]:
    """Yield (node id, edges walked) for valid paths from start, in (length, edge order).

    A node can be reached in different states, and a later arrival may be the only one that can
    still go further, so the visited set holds (node, path state) and a node may be yielded
    repeatedly. A node where no path may stop can still be passed through.
    """
    first = rule.extend(rule.begin(start, *([end] if end else [])), start)
    if first is None:
        return
    seen = {(start, first)}
    level: list[tuple[str, PathState, tuple[Edge, ...]]] = [(start, first, ())]
    for _ in range(max_hops):
        next_level = []
        for node_id, state, edges in level:
            for edge in graph.edges_at(node_id):
                if not rule.edge_ok(edge):
                    continue
                other = edge.other(node_id)
                reached = rule.extend(state, other, edge)
                if reached is None or (other, reached) in seen:
                    continue
                seen.add((other, reached))
                next_level.append((other, reached, (*edges, edge)))
                if rule.ends_ok(start, other, reached):
                    yield other, (*edges, edge)
        if not next_level:
            return
        level = next_level


def _first_path(
    graph: Subgraph, start: str, ends: set[str], max_hops: int, rule: PathRule
) -> Path | None:
    end = next(iter(ends)) if len(ends) == 1 else None
    for node_id, edges in _search(graph, start, max_hops, rule, end):
        if node_id in ends:
            return Path(start, node_id, edges)
    return None


def shortest_bridge(
    graph: Subgraph, a: str, b: str, *, max_hops: int = MAX_HOPS, rule: PathRule = ANY_PATH
) -> Path | None:
    """Return the shortest path between two nodes that the rule allows, or None.

    The rule is applied during the search, so a longer valid path is found when the shortest one
    is invalid. Among equally short paths, the one whose edges sort first wins, read from the
    smaller id, so the result does not depend on argument order.
    """
    start, end = sorted((a, b))
    graph.node(start), graph.node(end)  # KeyError for an unknown anchor
    if start == end:
        return Path(start, end, ())
    return _first_path(graph, start, {end}, max_hops, rule)


def find_bridges(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: PathRule = ANY_PATH,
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


def prevention_points(
    graph: Subgraph,
    cause: str,
    effect: str,
    *,
    max_hops: int = MAX_HOPS,
    rule: PathRule = ANY_PATH,
) -> tuple[Edge, ...] | None:
    """The links whose removal leaves no valid route of at most max_hops from cause to effect
    (P12.4), on the graph as given, which should be the time-valid candidate graph.

    CAUSED_BY is left out: it records the conclusion, not a mechanism. Such a link lies on every
    valid route, so only the shortest route's links are tested. Returns None when there is no route
    at all, and () when another route remains whichever link is removed ("no single prevention
    point"). The claim holds for this graph and this hop limit only.
    """
    mechanism = Subgraph(graph.nodes, [e for e in graph.edges if e.rel_type != "CAUSED_BY"])
    route = shortest_bridge(mechanism, cause, effect, max_hops=max_hops, rule=rule)
    if route is None:
        return None
    points = []
    for edge in route.edges:
        without = Subgraph(mechanism.nodes, [e for e in mechanism.edges if e != edge])
        if shortest_bridge(without, cause, effect, max_hops=max_hops, rule=rule) is None:
            points.append(edge)
    return tuple(sorted(points, key=lambda e: e.sort_key))


def find_candidates(
    graph: Subgraph,
    anchor: str,
    target: str,
    *,
    max_hops: int = MAX_HOPS,
    rule: PathRule = ANY_PATH,
    times: Mapping[str, str] = ALL_TIMES,
) -> tuple[Path, ...]:
    """Return the shortest valid path from the anchor to every node with the target label.

    The best come first: the shortest, then the nearest in time to the graph reference (see
    reference_time), then by id. A node without a time ranks after those of the same length.
    """
    graph.node(anchor)  # KeyError for an unknown anchor
    paths: dict[str, Path] = {}
    for node_id, edges in _search(graph, anchor, max_hops, rule):
        if node_id != anchor and target in graph.node(node_id).labels:
            paths.setdefault(node_id, Path(anchor, node_id, edges))
    reference = reference_time(graph, [anchor], times)

    def rank(path: Path) -> tuple[int, bool, timedelta, str]:
        when = node_time(graph.node(path.end), times)
        distance = abs(when[0] - reference) if when else timedelta()
        return len(path.edges), when is None, distance, path.end

    return tuple(sorted(paths.values(), key=rank))


def _subgraph(graph: Subgraph, node_ids: Iterable[str], edges: Iterable[Edge]) -> Subgraph:
    """Return the edges with their endpoints, and the given nodes even if they have no edge."""
    edges = tuple(edges)
    ids = {*node_ids, *(i for e in edges for i in (e.src_id, e.dst_id))}
    return Subgraph((graph.node(i) for i in ids), edges)


def deletion_minimal(
    graph: Subgraph,
    edges: Iterable[Edge],
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: PathRule = ANY_PATH,
) -> Subgraph:
    """Drop every edge the anchors can do without, visiting edges in sort order.

    "Connected" means joined by a valid bridge: plain connectivity could leave a pair joined only
    by a path that breaks time order or the hop limit. Removing edges never creates a valid path,
    so one pass is enough: every edge that remains is needed.
    """
    ids = sorted(set(anchors))
    core = _subgraph(graph, ids, edges)
    if find_bridges(core, ids, max_hops=max_hops, rule=rule).missing:
        raise ValueError("the edges do not connect every anchor pair")
    for edge in core.edges:
        smaller = _subgraph(graph, ids, (e for e in core.edges if e != edge))
        if not find_bridges(smaller, ids, max_hops=max_hops, rule=rule).missing:
            core = smaller
    return core


class GapReason(StrEnum):
    TIME_ORDER = "time_order"  # a path exists within the hop limit, but breaks time order
    TOO_FAR = "too_far"  # the nodes connect only beyond the hop limit
    EDGE_TYPES = "edge_types"  # every path uses a relationship that proves nothing for this intent
    DISCONNECTED = "disconnected"  # no path of any length in the candidate graph


@dataclass(frozen=True, order=True)
class LinkType:
    """A relationship type with the labels it joins."""

    src_label: str
    rel_type: str
    dst_label: str


@dataclass(frozen=True)
class Gap:
    """Why one anchor pair, or an anchor and every node with the target label, do not connect."""

    start: str
    end: str | None  # None if the gap is to a target label
    reason: GapReason
    rejected: Path | None  # the shortest path that was not accepted, if there is one
    missing_links: tuple[LinkType, ...]  # types used in this graph that could join the two sides
    target: str | None = None


@dataclass(frozen=True)
class GapsReport:
    """What is missing when the anchors do not all connect."""

    gaps: tuple[Gap, ...]
    connected: tuple[tuple[str, str], ...]
    nearest: tuple[tuple[str, tuple[tuple[str, int], ...]], ...]  # anchor -> (node id, hops)


def _reach(graph: Subgraph, start: str, max_hops: int, rule: PathRule) -> dict[str, int]:
    """Return hops to every validly reachable node, start first."""
    hops = {start: 0}
    for node_id, edges in _search(graph, start, max_hops, rule):
        hops.setdefault(node_id, len(edges))
    return hops


def _missing_links(
    graph: Subgraph, side_a: dict[str, int], side_b: dict[str, int] | str, rule: PathRule
) -> tuple[LinkType, ...]:
    """Return link types that could join the two sides, those nearest the anchors first.

    A side is the nodes an anchor reaches, with their hops, or a target label.
    """
    shared = set.intersection(*(set(n.labels) for n in graph.nodes))

    def labels(node: Node) -> tuple[str, ...]:
        # A label on every node, such as Entity, says nothing about which nodes a type joins.
        return tuple(x for x in node.labels if x not in shared) or node.labels

    def label_hops(side: dict[str, int] | str) -> dict[str, int]:
        if isinstance(side, str):
            return {side: 0}
        result: dict[str, int] = {}
        for node_id, hops in side.items():
            for label in labels(graph.node(node_id)):
                result[label] = min(hops, result.get(label, hops))
        return result

    types = {
        LinkType(src, edge.rel_type, dst)
        for edge in graph.edges
        if rule.edge_types is None or edge.rel_type in rule.edge_types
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


def _why(
    graph: Subgraph, start: str, ends: set[str], max_hops: int, rule: PathRule
) -> tuple[GapReason, Path | None]:
    """Return why no valid path joins start to any of the ends, and the shortest one rejected."""
    any_time = PathRule(edge_types=rule.edge_types)
    path = _first_path(graph, start, ends, len(graph.nodes), any_time)
    if path:
        near = len(path.edges) <= max_hops
        return (GapReason.TIME_ORDER if near else GapReason.TOO_FAR), path
    path = _first_path(graph, start, ends, len(graph.nodes), ANY_PATH)
    return (GapReason.EDGE_TYPES if path else GapReason.DISCONNECTED), path


def gaps_report(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_hops: int = MAX_HOPS,
    rule: PathRule = ANY_PATH,
    target: str | None = None,
) -> GapsReport:
    """Explain what does not connect, why, and what could connect it.

    The gaps are the anchor pairs without a valid path. With a target, which needs a single anchor,
    the gap is between that anchor and every node with the target label.
    """
    ids = sorted(set(anchors))
    bridges = find_bridges(graph, ids, max_hops=max_hops, rule=rule)
    reach = {i: _reach(graph, i, max_hops, rule) for i in ids}

    def gap(start: str, end: str | None, ends: set[str]) -> Gap:
        reason, rejected = _why(graph, start, ends, max_hops, rule)
        links = ()
        # When time order is the problem, a new link would not make the cause any earlier.
        if reason is not GapReason.TIME_ORDER:
            links = _missing_links(graph, reach[start], reach[end] if end else target, rule)
        return Gap(start, end, reason, rejected, links, None if end else target)

    if target:
        (anchor,) = ids
        gaps = [gap(anchor, None, {n.id for n in graph.nodes if target in n.labels} - {anchor})]
    else:
        gaps = [gap(a, b, {b}) for a, b in bridges.missing]
    nearest = tuple(
        (i, tuple(sorted(reach[i].items(), key=lambda item: (item[1], item[0]))[1 : GAP_ITEMS + 1]))
        for i in ids
    )
    return GapsReport(tuple(gaps), tuple((p.start, p.end) for p in bridges.paths), nearest)


class Status(StrEnum):
    GROUNDED = "GROUNDED"
    NO_GROUNDED_PATH = "NO_GROUNDED_PATH"
    # The anchors do not connect, so the prompt holds the facts nearest each one, and the model
    # decides (D-052). Only where no time rule applies.
    UNCONNECTED = "UNCONNECTED"


@dataclass(frozen=True)
class Proof:
    """The proof core when the question is grounded, otherwise a gaps report."""

    status: Status
    anchors: tuple[str, ...]
    core: Subgraph | None = None
    bridge_edges: tuple[Edge, ...] = ()  # every edge on a bridge, including those the core dropped
    candidates: tuple[Path, ...] = ()  # pinned answers to a single-anchor question, best first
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
    rule: PathRule = ANY_PATH,
    target: str | None = None,
    times: Mapping[str, str] = ALL_TIMES,
    bridges: Bridges | None = None,
    fallback: bool = False,
) -> Proof:
    """Build the proof core, or report why there is none.

    Bridges that were already found, for example by Relate, can be passed in; their edges must be in
    the graph.

    With one anchor and a target label, the core is the paths to the best CANDIDATES target nodes.
    Each is a shortest path, so it has no edge that its candidate can do without. With several
    anchors the target is ignored, because the bridges between them already shape the proof.

    Budget-floor rule: a core over max_tokens is returned whole with a warning, never truncated.
    No anchors means nothing is grounded. One anchor without a target is grounded by itself, with no
    edges.
    """
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    ids = tuple(sorted(set(anchors)))
    if len(ids) != 1:
        target = None
    if bridges is None:
        bridges = find_bridges(graph, ids, max_hops=max_hops, rule=rule)
    edges, candidates = bridges.edges, ()
    if target:
        ranked = find_candidates(graph, *ids, target, max_hops=max_hops, rule=rule, times=times)
        candidates = ranked[:CANDIDATES]
        edges = Bridges(candidates, ()).edges
    if ids and fallback and (bridges.missing or (target and not candidates)):
        # D-052: no early abstention; the facts nearest each anchor fill the budget instead.
        core = _subgraph(graph, ids, ())
        return Proof(Status.UNCONNECTED, ids, core, (), (), count_tokens(core))
    if not ids or bridges.missing or (target and not candidates):
        report = gaps_report(graph, ids, max_hops=max_hops, rule=rule, target=target)
        return Proof(Status.NO_GROUNDED_PATH, ids, gaps=report)
    if target:
        core = _subgraph(graph, ids, edges)
    else:
        core = deletion_minimal(graph, edges, ids, max_hops=max_hops, rule=rule)
    tokens = count_tokens(core)
    warnings = ()
    if tokens > max_tokens:
        warnings = (
            f"proof core exceeds budget: {tokens} tokens, budget {max_tokens}; returned whole",
        )
    return Proof(Status.GROUNDED, ids, core, edges, candidates, tokens, warnings=warnings)


@dataclass(frozen=True)
class Scoring:
    """Fill weights (v1.0 values) and the labels they use. Tune on dev questions only."""

    on_bridge: float = 3.0
    closeness: float = 1.5
    recency: float = 1.0
    policy: float = 0.75
    policy_labels: frozenset[str] = frozenset({"ADR"})
    times: Mapping[str, str] = field(default_factory=lambda: dict(ALL_TIMES))


def score_edges(
    graph: Subgraph, anchors: Iterable[str], bridge_edges: Iterable[Edge], scoring: Scoring
) -> dict[Edge, float]:
    """Score every edge connected to an anchor.

    hop_distance is 1 for an edge that touches an anchor. recency_norm falls from 1 at the graph
    reference (see reference_time) to 0 at the time furthest from it. An edge uses its endpoint
    nearest to the reference, other than an anchor, whose time is not news; without one it gets 0.
    """
    anchors = set(anchors)
    distance = dict.fromkeys(sorted(anchors), 0)
    queue = list(distance)
    for node_id in queue:  # grows while it is read: a breadth-first walk from all anchors
        for edge in graph.edges_at(node_id):
            other = edge.other(node_id)
            if other not in distance:
                distance[other] = distance[node_id] + 1
                queue.append(other)

    reference = reference_time(graph, anchors, scoring.times)
    times = {n.id: node_time(n, scoring.times) for n in graph.nodes}
    age = {i: abs(t[0] - reference) for i, t in times.items() if t}
    oldest = max(age.values(), default=None)

    def recency(edge: Edge) -> float:
        ages = [age[i] for i in (edge.src_id, edge.dst_id) if i in age and i not in anchors]
        if not ages:
            return 0.0
        return 1 - min(ages) / oldest if oldest else 1.0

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
    rule: PathRule,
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
            if edge not in queued and edge not in packed.edges:
                queued.add(edge)
                heapq.heappush(heap, (-scores[edge], edge.sort_key, edge))

    for node in core.nodes:
        push(node.id)
    while heap:
        _, _, edge = heapq.heappop(heap)
        queued.discard(edge)
        have = {n.id for n in packed.nodes}
        new = sorted({edge.src_id, edge.dst_id} - have)
        if not rule.fill_ok(edge, new, have):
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
    query: Query
    graph: Subgraph  # the facts in the prompt; empty when nothing is grounded
    proof_edges: tuple[Edge, ...] = ()
    fill_edges: tuple[Edge, ...] = ()
    citations: Mapping[str, str] = field(default_factory=dict)  # alias in the text -> node id
    candidates: tuple[Path, ...] = ()  # pinned answers to a single-anchor question, best first
    time_unknown: tuple[str, ...] = ()  # proof nodes the time rule covers that have no time
    gaps: GapsReport | None = None
    warnings: tuple[str, ...] = ()
    as_of: str | None = None  # P12.3: the moment a causal question was compiled for


def pack(
    graph: Subgraph,
    anchors: Iterable[str],
    *,
    max_tokens: int,
    query: Query = LOOKUP,
    profile: Profile | None = None,
    aliases: Mapping[str, str] | None = None,
    form: Form = Form.TEXT,
    max_hops: int = MAX_HOPS,
    scoring: Scoring | None = None,
    display: Display = DEFAULT_DISPLAY,
    rule: PathRule | None = None,
    bridges: Bridges | None = None,
    fallback: bool = False,
    include: Sequence[str] = (),
) -> PackResult:
    """Compile a candidate graph into a prompt of at most max_tokens.

    The budget covers the whole text, header included. It is exceeded only by the budget-floor rule,
    or by the reasons in a NO_GROUNDED_PATH notice; both add a warning.

    The query comes from intent.classify. Pass aliases made by make_aliases over every id in the
    store, so that a citation means the same node in every prompt; the default covers only this
    graph. The compiler also passes the rule, with times read from the whole store, and the bridges
    that Relate found with it; by default both come from this graph.
    """
    scoring, anchors = scoring or Scoring(), tuple(anchors)
    intent = (profile or default_profile()).intents[query.intent]
    target = query.target if len(set(anchors)) == 1 else None
    if rule is None:
        rule = PathRule.build(
            graph,
            anchors,
            intent.time_rule,
            edge_types=intent.edge_types,
            target=target,
            follow=intent.follow,
            against=intent.against,
        )
    if aliases is None:
        aliases = make_aliases(n.id for n in graph.nodes)
    as_of = rule.as_of.isoformat().replace("+00:00", "Z") if rule.as_of else None
    renderer = Renderer(aliases, max_tokens, form, display, query, as_of)

    def result(rendered: Rendered, **kwargs: Any) -> PackResult:
        return PackResult(
            text=rendered.text,
            sha256=rendered.sha256,
            budget=max_tokens,
            used=rendered.tokens,
            query=query,
            citations=MappingProxyType({aliases[i]: i for i in rendered.node_ids}),
            as_of=as_of,
            **kwargs,
        )

    proof = prove(
        graph,
        anchors,
        max_tokens=max_tokens,
        count_tokens=lambda core: renderer.pack(core, core.edges).tokens,
        max_hops=max_hops,
        rule=rule,
        target=target,
        times=scoring.times,
        bridges=bridges,
        fallback=fallback,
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
    # D-060: search hits named in `include` join the core as nodes, in rank order, while they fit,
    # so a hit that is itself the answer reaches the prompt even when no path leads to it.
    for node_id in include:
        if proof.tokens > max_tokens or node_id in {n.id for n in core.nodes}:
            continue
        trial = Subgraph((*core.nodes, graph.node(node_id)), core.edges)
        if renderer.pack(trial, core.edges).tokens <= max_tokens:
            core = packed = trial
    if proof.tokens <= max_tokens:
        packed, added = fill(
            graph,
            core,
            score_edges(graph, proof.anchors, proof.bridge_edges, scoring),
            fits=lambda g, extra: renderer.pack(g, core.edges, extra).tokens <= max_tokens,
            rule=rule,
        )
    return result(
        renderer.pack(packed, core.edges, added, str(proof.status)),
        status=proof.status,
        anchors=proof.anchors,
        graph=packed,
        proof_edges=core.edges,
        fill_edges=added,
        candidates=proof.candidates,
        time_unknown=tuple(n.id for n in core.nodes if n.id in rule.undated),
        warnings=proof.warnings,
    )
