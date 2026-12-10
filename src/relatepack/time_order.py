"""Which paths may answer a question: the allowed relationships, and time order by intent.

- Causal: no PR or config on the path changed after the incident asked about.
- Remediation: a PR at the end of the path, which is the claimed fix, is not merged before it.
- Policy, ownership and lookup: times are ignored.

The incident asked about is the incident anchor at an end of the path. If there is none there, it
is any incident anchor of the question; if the question has none, every incident on the path.

A config's `updated_at` is only its latest update, so a later fix would hide the change that caused
the incident. A config therefore counts from its earliest known change: `updated_at`, or the merge
of a PR that modified it. A missing time never rules a path out; it is reported as unknown.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import TimeRule

INCIDENTS = {"Incident": "occurred_at"}
PRS = {"PR": "merged_at"}
CONFIGS = {"Config": "updated_at"}
ALL_TIMES = {**INCIDENTS, **PRS, **CONFIGS, "ADR": "decided_at"}

CHANGED_BY = "MODIFIED"  # (PR)-[:MODIFIED]->(Config)
# Relationships from an incident that state the rule's own claim, and those that state the opposite.
CLAIM = {
    TimeRule.CAUSE_NOT_AFTER_INCIDENT: "CAUSED_BY",
    TimeRule.FIX_NOT_BEFORE_INCIDENT: "RESOLVED_BY",
}
OPPOSITE = {
    TimeRule.CAUSE_NOT_AFTER_INCIDENT: "RESOLVED_BY",
    TimeRule.FIX_NOT_BEFORE_INCIDENT: "CAUSED_BY",
}


def parse_time(value: object, node_id: str, prop: str) -> tuple[datetime, datetime]:
    """Return the first and last instant an ISO 8601 value can mean.

    A date without a time covers the whole day. A time without a zone is read as UTC.
    """
    try:
        try:
            day = date.fromisoformat(value)
        except ValueError:
            moment = datetime.fromisoformat(value)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            return moment, moment
        return datetime.combine(day, time.min, UTC), datetime.combine(day, time.max, UTC)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{node_id}.{prop} is not an ISO 8601 time: {value!r}") from error


def valid_at(edge: Edge, moment: datetime | None) -> bool:
    """True if the edge holds at the moment: valid_from (included) to valid_to (excluded), a
    missing end open (P12.3). Without a moment every edge holds."""
    if moment is None:
        return True
    start, end = edge.props.get("valid_from"), edge.props.get("valid_to")
    if start is not None and parse_time(start, edge.src_id, "valid_from")[0] > moment:
        return False
    return end is None or moment < parse_time(end, edge.src_id, "valid_to")[0]


def node_time(node: Node, props: Mapping[str, str]) -> tuple[datetime, datetime] | None:
    """Return the node's time, read from the property of its first label that has one."""
    for label in node.labels:
        prop = props.get(label)
        if prop and node.props.get(prop) is not None:
            return parse_time(node.props[prop], node.id, prop)
    return None


def reference_time(
    graph: Subgraph, anchors: Iterable[str], props: Mapping[str, str] = ALL_TIMES
) -> datetime | None:
    """Return the time that "recent" is measured from: never the clock, so prompts do not age.

    It is the latest anchor time, or the latest time in the graph when no anchor has one.
    """
    for nodes in ([graph.node(i) for i in anchors], graph.nodes):
        times = [t[0] for t in (node_time(n, props) for n in nodes) if t]
        if times:
            return max(times)
    return None


@dataclass(frozen=True)
class PathState:
    """What a partial path has fixed so far. Two ways to reach a node differ if their states do."""

    bound: datetime | None = None  # the incident time that changes are compared with
    on_path: bool = False  # True if the bound comes from the incidents on the path
    change: datetime | None = None  # the latest cause so far; kept only while the bound can move
    # With a direction (P12.1): which readings are still possible. "effect_first" reads the path
    # from its start as the effect; "cause_first" from its start as the cause.
    readings: frozenset[str] = frozenset({"effect_first", "cause_first"})


@dataclass(frozen=True)
class PathRule:
    """The path rule for one question. The default allows every path.

    Times are read once, from the whole candidate graph, so the rule gives the same answer when the
    proof core is reduced and the PR that dates a config is no longer there.
    """

    time: TimeRule = TimeRule.NONE
    edge_types: frozenset[str] | None = None  # None allows every type
    bounds: Mapping[str, datetime | None] = field(default_factory=dict)  # incident id -> time
    changes: Mapping[str, datetime | None] = field(default_factory=dict)  # cause or fix id -> time
    incident_anchors: frozenset[str] = frozenset()
    excused: frozenset[str] = frozenset()  # anchors that are not claimed as the fix
    barred: frozenset[str] = frozenset()  # nodes an anchor incident links as the opposite
    undated: frozenset[str] = frozenset()  # nodes the rule covers that have no time
    follow: frozenset[str] = frozenset()  # direction (P12.1): along the arrow, effect to cause
    against: frozenset[str] = frozenset()
    as_of: datetime | None = None  # P12.3: a causal question sees only edges valid then

    @classmethod
    def build(
        cls,
        graph: Subgraph,
        anchors: Iterable[str],
        time: TimeRule,
        *,
        edge_types: frozenset[str] | None = None,
        target: str | None = None,
        follow: frozenset[str] = frozenset(),
        against: frozenset[str] = frozenset(),
    ) -> "PathRule":
        """Read the times a rule needs from the candidate graph."""
        if time is TimeRule.NONE:
            return cls(edge_types=edge_types, follow=follow, against=against)
        ids = set(anchors)
        causal = time is TimeRule.CAUSE_NOT_AFTER_INCIDENT
        undated = set()

        def read(props: Mapping[str, str], last: bool) -> dict[str, datetime | None]:
            """Read times in the way that gives a date without a time the benefit of the doubt."""
            times = {}
            for node in graph.nodes:
                if not any(label in props for label in node.labels):
                    continue
                span = node_time(node, props)
                times[node.id] = span[last] if span else None
                if span is None:
                    undated.add(node.id)
            return times

        bounds = read(INCIDENTS, last=causal)
        changes = read(PRS, last=not causal)
        if causal:
            merges = dict(changes)
            for config, updated in read(CONFIGS, last=False).items():
                times = [updated] + [
                    merges[e.src_id]
                    for e in graph.edges_at(config)
                    if e.rel_type == CHANGED_BY and e.dst_id == config and e.src_id in merges
                ]
                # An undated change may be the early one, so the earliest change is then unknown.
                changes[config] = None if None in times else min(times)

        incident_anchors = frozenset(ids & bounds.keys())
        opposite = {
            (e.src_id, e.dst_id)
            for e in graph.edges
            if e.rel_type == OPPOSITE[time] and e.src_id in bounds
        }
        excused = frozenset()
        if not causal:
            # With a PR as the target, the candidate is the fix, so no anchor is.
            excused = frozenset(ids if target in PRS else ids & {dst for _, dst in opposite})
        # P12.3: a causal question about an incident is compiled as of that incident.
        moments = [bounds[i] for i in sorted(incident_anchors) if bounds[i] is not None]
        as_of = min(moments) if causal and moments else None
        return cls(
            time,
            edge_types,
            bounds,
            changes,
            incident_anchors,
            excused,
            frozenset(dst for src, dst in opposite if src in incident_anchors) - ids,
            frozenset(undated),
            follow,
            against,
            as_of,
        )

    @property
    def _causal(self) -> bool:
        return self.time is TimeRule.CAUSE_NOT_AFTER_INCIDENT

    def _in_order(self, change: datetime | None, bound: datetime | None) -> bool:
        if change is None or bound is None:
            return True
        return change <= bound if self._causal else change >= bound

    def edge_ok(self, edge: Edge) -> bool:
        """Return True if a path may use the edge."""
        allowed = self.edge_types is None or edge.rel_type in self.edge_types
        return allowed and self._claim_ok(edge) and valid_at(edge, self.as_of)

    def _claim_ok(self, edge: Edge) -> bool:
        """Check a CAUSED_BY or RESOLVED_BY edge against the incident it starts from."""
        if edge.rel_type != CLAIM.get(self.time):
            return True
        return self._in_order(self.changes.get(edge.dst_id), self.bounds.get(edge.src_id))

    def begin(self, *ends: str) -> PathState:
        """Return the state of an empty path between the ends that are known."""
        own = self.incident_anchors.intersection(ends)
        ids = own or self.incident_anchors
        if not ids:
            return PathState(on_path=self.time is not TimeRule.NONE)
        times = [self.bounds[i] for i in ids]
        known = [t for t in times if t is not None]
        # Every incident at an end must fit. Away from them, fitting one of the anchors is enough,
        # so an undated one leaves the question open.
        if not known or (not own and len(known) < len(times)):
            return PathState()
        return PathState(min(known) if self._causal == bool(own) else max(known))

    def _readings(self, state: PathState, node_id: str, edge: Edge | None) -> frozenset[str]:
        """The readings of the path that still hold after walking the edge to node_id."""
        if edge is None or not (self.follow or self.against):
            return state.readings
        came_from = edge.other(node_id)

        def walks(start: str) -> bool:  # walking the edge away from start, effect to cause
            along = edge.src_id == start
            return (edge.rel_type in self.follow and along) or (
                edge.rel_type in self.against and not along
            )

        ok = {"effect_first": walks(came_from), "cause_first": walks(node_id)}
        return frozenset(r for r in state.readings if ok[r])

    def extend(self, state: PathState, node_id: str, edge: Edge | None = None) -> PathState | None:
        """Return the state after adding a node, reached by edge, or None if no path may continue
        this way."""
        readings = self._readings(state, node_id, edge)
        if not readings:
            return None
        bound, change = state.bound, state.change
        if self._causal:
            change = max(filter(None, (change, self.changes.get(node_id))), default=None)
        if state.on_path:
            times = filter(None, (bound, self.bounds.get(node_id)))
            bound = (min if self._causal else max)(times, default=None)
        if self._causal and not self._in_order(change, bound):
            return None
        return PathState(bound, state.on_path, change if state.on_path else None, readings)

    def ends_ok(self, start: str, end: str, state: PathState) -> bool:
        """Return True if a path in this state may stop at end."""
        if end in self.barred:
            return False
        return self._causal or all(
            i in self.excused or self._in_order(self.changes.get(i), state.bound)
            for i in (start, end)
        )

    def allows(self, start: str, end: str, edges: Iterable[Edge]) -> bool:
        """Return True if a whole path between two known ends is valid."""
        node_id, state = start, self.extend(self.begin(start, end), start)
        for edge in edges:
            if state is None or not self.edge_ok(edge):
                return False
            node_id = edge.other(node_id)
            state = self.extend(state, node_id, edge)
        return state is not None and node_id == end and self.ends_ok(start, end, state)

    def fill_ok(self, edge: Edge, new: Iterable[str], packed: Iterable[str]) -> bool:
        """Return True if an edge and its new nodes may join a pack.

        Edge types do not limit the fill: an owner or a policy is useful context next to a proof.
        """
        if not self._claim_ok(edge) or not valid_at(edge, self.as_of):
            return False
        if not self._causal and edge.rel_type == OPPOSITE.get(self.time):
            return True  # the prompt itself says that this PR is the cause, not the fix
        state, new, packed = self.begin(), tuple(new), tuple(packed)

        def fits(change_ids: Iterable[str], bounds: Iterable[datetime | None]) -> bool:
            changes = [self.changes.get(i) for i in change_ids if i not in self.excused]
            return all(self._in_order(c, b) for b in bounds for c in changes)

        if not state.on_path:
            return fits(new, [state.bound])
        # Only new pairs are compared: two separate bridges may already hold unrelated times.
        return fits(new, [self.bounds.get(i) for i in (*new, *packed)]) and fits(
            packed, [self.bounds.get(i) for i in new]
        )
