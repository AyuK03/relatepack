"""Immutable property-graph values with one fixed order.

Everything the packer emits is hashed, so the same graph must always be walked in the same
order, however its nodes and edges were loaded.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

EdgeKey = tuple[str, str, str]


def _canonical(props: Mapping[str, Any]) -> str:
    """Serialise properties independently of key order. Only JSON values are accepted."""
    return json.dumps(dict(props), sort_keys=True, ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class Node:
    """A node. Labels are sorted and deduplicated; properties are copied, in key order."""

    id: str
    labels: tuple[str, ...] = ()
    props: Mapping[str, Any] = field(default_factory=dict, compare=False)
    props_key: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.labels, str):
            raise TypeError("labels must be a collection of strings, not a single string")
        canonical = _canonical(self.props)
        object.__setattr__(self, "labels", tuple(sorted(set(self.labels))))
        object.__setattr__(self, "props", MappingProxyType(json.loads(canonical)))
        object.__setattr__(self, "props_key", canonical)


@dataclass(frozen=True)
class Edge:
    """A directed relationship. Parallel edges are distinct when their properties differ."""

    src_id: str
    rel_type: str
    dst_id: str
    props: Mapping[str, Any] = field(default_factory=dict, compare=False)
    props_key: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        canonical = _canonical(self.props)
        object.__setattr__(self, "props", MappingProxyType(json.loads(canonical)))
        object.__setattr__(self, "props_key", canonical)

    @property
    def key(self) -> EdgeKey:
        return (self.src_id, self.rel_type, self.dst_id)

    @property
    def sort_key(self) -> tuple[str, str, str, str]:
        """The project tie-break, then properties, so parallel edges also have a fixed order."""
        return (*self.key, self.props_key)

    def other(self, node_id: str) -> str:
        """Return the endpoint opposite node_id (the same node for a self-loop)."""
        if node_id == self.src_id:
            return self.dst_id
        if node_id == self.dst_id:
            return self.src_id
        raise ValueError(f"{node_id!r} is not an endpoint of {self.key}")


@dataclass(frozen=True)
class Subgraph:
    """Nodes sorted by id and edges sorted by sort_key, with exact duplicates removed.

    Raises ValueError if two different nodes share an id or an edge endpoint is missing.
    """

    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
    _by_id: Mapping[str, Node] = field(init=False, repr=False, compare=False)
    _incident: Mapping[str, tuple[Edge, ...]] = field(init=False, repr=False, compare=False)

    def __init__(self, nodes: Iterable[Node] = (), edges: Iterable[Edge] = ()) -> None:
        by_id: dict[str, Node] = {}
        for node in nodes:
            if by_id.setdefault(node.id, node) != node:
                raise ValueError(f"conflicting definitions of node {node.id!r}")

        sorted_edges = tuple(sorted(set(edges), key=lambda e: e.sort_key))
        incident: dict[str, list[Edge]] = {node_id: [] for node_id in by_id}
        for edge in sorted_edges:
            for node_id in sorted({edge.src_id, edge.dst_id}):
                if node_id not in by_id:
                    raise ValueError(f"edge {edge.key} refers to missing node {node_id!r}")
                incident[node_id].append(edge)

        object.__setattr__(self, "nodes", tuple(by_id[i] for i in sorted(by_id)))
        object.__setattr__(self, "edges", sorted_edges)
        object.__setattr__(self, "_by_id", by_id)
        object.__setattr__(self, "_incident", {i: tuple(es) for i, es in incident.items()})

    def node(self, node_id: str) -> Node:
        """Return the node, or raise KeyError."""
        return self._by_id[node_id]

    def edges_at(self, node_id: str) -> tuple[Edge, ...]:
        """Return edges touching the node in either direction, sorted; KeyError if unknown."""
        return self._incident[node_id]
