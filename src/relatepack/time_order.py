"""The time-order rule: a cause is never later than its effect.

The rule has two parts, because one edge is not enough to judge a chain:

- Edge: on a causal edge such as (Incident)-[:CAUSED_BY]->(PR), the cause is not later than the
  effect.
- Path: no change on a path (a PR) is later than any effect on it (an Incident). This catches
  Incident - Service - PR chains, where no single edge holds both times.

A config's `updated_at` counts only on a direct causal edge. Elsewhere it is the latest update, so
a later fix would otherwise hide the earlier PR that caused the incident.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time

from relatepack.graph import Edge, Node, Subgraph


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


def _times(node: Node, props: Mapping[str, str]) -> list[tuple[datetime, datetime]]:
    return [
        parse_time(node.props[props[label]], node.id, props[label])
        for label in node.labels
        if label in props and node.props.get(props[label]) is not None
    ]


@dataclass(frozen=True)
class TimeOrder:
    """Which labels carry times, and which relationships state a cause. Defaults fit D1.

    Labels and types that are absent from a graph have no effect, so other datasets are unaffected.
    """

    changes: Mapping[str, str] = field(default_factory=lambda: {"PR": "merged_at"})
    effects: Mapping[str, str] = field(default_factory=lambda: {"Incident": "occurred_at"})
    causes: Mapping[str, str] = field(
        default_factory=lambda: {"PR": "merged_at", "Config": "updated_at"}
    )
    causal_types: frozenset[str] = frozenset({"CAUSED_BY"})  # effect -> cause

    def edge_ok(self, graph: Subgraph, edge: Edge) -> bool:
        """Return False if a causal edge puts the cause after the effect."""
        if edge.rel_type not in self.causal_types:
            return True
        effects = _times(graph.node(edge.src_id), self.effects)
        causes = _times(graph.node(edge.dst_id), self.causes)
        return all(cause[0] <= effect[1] for cause in causes for effect in effects)

    def span(self, nodes: Iterable[Node]) -> "Span":
        """Return the span covering all the nodes."""
        result = Span()
        for node in nodes:
            result = self.extend(result, node)
        return result

    def extend(self, span: "Span", node: Node) -> "Span":
        """Return the span after adding a node."""
        for start, _ in _times(node, self.changes):
            if span.last_change is None or start > span.last_change:
                span = replace(span, last_change=start)
        for _, end in _times(node, self.effects):
            if span.first_effect is None or end < span.first_effect:
                span = replace(span, first_effect=end)
        return span


@dataclass(frozen=True)
class Span:
    """The latest change and the earliest effect among a set of nodes."""

    last_change: datetime | None = None
    first_effect: datetime | None = None

    @property
    def ok(self) -> bool:
        """Return False if some change is later than some effect. Unknown times never violate."""
        if self.last_change is None or self.first_effect is None:
            return True
        return self.last_change <= self.first_effect

    def conflicts(self, other: "Span") -> bool:
        """Return True if a change in one span is later than an effect in the other."""
        return not (
            Span(self.last_change, other.first_effect).ok
            and Span(other.last_change, self.first_effect).ok
        )
