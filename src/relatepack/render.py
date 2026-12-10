"""Render packed facts as a prompt: the text IR, or compact TOON tables for agents."""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import LOOKUP, Query
from relatepack.tokens import count_tokens

if TYPE_CHECKING:
    from relatepack.packer import GapsReport

HASH_CHARS = 12  # shown in the prompt; the full SHA-256 is in Rendered and PackResult
ALIAS_DIGITS = 3
_CITATION = re.compile(r"\[(N\d+)\]")
_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][+-]?\d+)?")


class Form(StrEnum):
    TEXT = "text"
    TOON = "toon"


@dataclass(frozen=True)
class Display:
    """Which node properties reach the prompt."""

    titles: tuple[str, ...] = ("title", "name", "summary")  # the first one present is the title
    hidden: frozenset[str] = frozenset({"id", "type", "labels", "body", "embedding"})
    shared_labels: frozenset[str] = frozenset({"Entity"})
    max_chars: int = 200  # longer values end in "..."

    def label(self, node: Node) -> str:
        return next((x for x in node.labels if x not in self.shared_labels), "Node")

    def title(self, node: Node) -> str | None:
        for key in self.titles:
            value = node.props.get(key)
            if value not in (None, "", node.id):
                return self.text(value)
        return None

    def details(self, node: Node) -> dict[str, Any]:
        """Return the visible properties other than the title, in key order."""
        title_key = next(
            (k for k in self.titles if node.props.get(k) not in (None, "", node.id)), None
        )
        return {
            k: self.value(v)
            for k, v in node.props.items()
            if k not in self.hidden and k != title_key and v not in (None, "", [], {}, node.id)
        }

    def edge_details(self, edge: Edge) -> dict[str, Any]:
        return {k: self.value(v) for k, v in edge.props.items() if v not in (None, "", [])}

    def value(self, value: Any) -> Any:
        """Keep numbers and booleans as they are; turn everything else into one line of text."""
        return value if isinstance(value, int | float) else self.text(value)

    def text(self, value: Any) -> str:
        """Return a value on one line. Data cannot imitate a citation such as [N123]."""
        if isinstance(value, list) and all(isinstance(x, str) for x in value):
            value = ", ".join(value)
        elif not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False, sort_keys=True)
        value = _CITATION.sub(r"(\1)", " ".join(value.split()))
        return value if len(value) <= self.max_chars else value[: self.max_chars - 3] + "..."


DEFAULT_DISPLAY = Display()


def make_aliases(node_ids: Iterable[str]) -> dict[str, str]:
    """Map node ids to short citation aliases such as N412, derived from a hash of the id.

    Pass every id in the store, so that an alias is unique across it and means the same node in
    every prompt. The order of the ids does not matter. Where ids share their last digits, all of
    them get more digits until they differ.
    """
    digits = {i: f"{int(hashlib.sha256(i.encode()).hexdigest(), 16):078d}" for i in set(node_ids)}
    aliases: dict[str, str] = {}
    waiting, length = sorted(digits), ALIAS_DIGITS
    while waiting:
        groups: dict[str, list[str]] = {}
        for node_id in waiting:
            groups.setdefault(digits[node_id][-length:], []).append(node_id)
        aliases.update({ids[0]: f"N{code}" for code, ids in groups.items() if len(ids) == 1})
        waiting = [i for ids in groups.values() if len(ids) > 1 for i in ids]
        length += 1
    return aliases


@dataclass(frozen=True)
class Rendered:
    text: str
    sha256: str
    tokens: int
    node_ids: tuple[str, ...]  # nodes the text can cite, sorted


@dataclass(frozen=True)
class Renderer:
    """Renders packs that share one alias table, budget and form."""

    aliases: Mapping[str, str]  # node id -> alias
    budget: int
    form: Form = Form.TEXT
    display: Display = field(default=DEFAULT_DISPLAY)
    query: Query = LOOKUP
    as_of: str | None = None  # P12.3: shown and hashed only when the question has a moment

    def pack(
        self,
        graph: Subgraph,
        proof: Sequence[Edge],
        fill: Sequence[Edge] = (),
        status: str = "GROUNDED",
    ) -> Rendered:
        """Render proof edges first, then fill edges in pack order."""
        if self.form is Form.TOON:
            body = self._toon_pack(graph, proof, fill)
        else:
            body = self._text_pack(graph, (*proof, *fill))
        shown = [n.id for n in graph.nodes]
        return self._finish(status, body, shown, len(proof), len(fill))

    def gaps(self, graph: Subgraph, anchors: Sequence[str], report: "GapsReport") -> Rendered:
        """Render a NO_GROUNDED_PATH notice.

        The reasons are always kept. Hints about nearby nodes are added only while they fit.
        The rejected path is left out, so that the model is not shown an invalid causal chain.
        """
        blocks = self._gap_blocks(graph, anchors, report)
        hints = [
            (anchor, node_id, hops) for anchor, near in report.nearest for node_id, hops in near
        ]
        hints.sort(key=lambda h: (h[2], h[0], h[1]))
        result = self._finish("NO_GROUNDED_PATH", blocks, anchors)
        for n in range(1, len(hints) + 1):
            lines = [*blocks, *self._hint_lines(graph, hints[:n])]
            shown = [*anchors, *(node_id for _, node_id, _ in hints[:n])]
            trial = self._finish("NO_GROUNDED_PATH", lines, shown)
            if trial.tokens > self.budget:
                break
            result = trial
        return result

    def _finish(
        self, status: str, body: Sequence[str], shown: Iterable[str], proof: int = 0, fill: int = 0
    ) -> Rendered:
        """Add the header.

        The hash covers everything except itself and `used`: `used` counts the tokens of the whole
        text, including the hash, so hashing it too would be circular.
        """
        intent, target = self.query.intent, self.query.target
        fixed = f"{self.form} {status} {intent} {target or 'none'} {self.budget} {proof} {fill}"
        if self.as_of:
            fixed += f" as_of={self.as_of}"
        content = "\n".join([fixed, *body])
        sha256 = hashlib.sha256(content.encode()).hexdigest()
        used = 0
        while True:  # a longer `used` can add a token, so repeat until the number is true
            if self.form is Form.TOON:
                row = [sha256[:HASH_CHARS], status, intent, target]
                counts = [self.budget, used, proof, fill]
                header = [
                    "pack[1]{hash,status,intent,target,budget,used,proof_edges,fill_edges}:",
                    "  " + ",".join(map(_toon, [*row, *counts])),
                ]
            else:
                header = [
                    (
                        f"# RelatePack IR  hash={sha256[:HASH_CHARS]}  intent={intent}"
                        f"  target={target or 'none'}  budget={self.budget}  used={used}  proof_edges={proof}  fill_edges={fill}"
                        + (f"  as_of={self.as_of}" if self.as_of else "")
                    )
                ]
            text = "\n".join([*header, *body]) + "\n"
            tokens = count_tokens(text)
            if tokens == used:
                return Rendered(text, sha256, tokens, tuple(sorted(set(shown))))
            used = tokens

    def _name(self, node: Node) -> str:
        label, node_id = self.display.label(node), self.display.text(node.id)
        return f"[{self.aliases[node.id]}] {label}:{node_id}"

    def _full(self, node: Node) -> str:
        parts = [self._name(node)]
        title = self.display.title(node)
        if title:
            parts.append('"' + title.replace('"', "'") + '"')
        details = self.display.details(node)
        if details:
            parts.append(_pairs(details))
        return " ".join(parts)

    def _text_pack(self, graph: Subgraph, edges: Sequence[Edge]) -> list[str]:
        shown: set[str] = set()

        def mention(node_id: str) -> str:
            node = graph.node(node_id)
            if node_id in shown:
                return self._name(node)
            shown.add(node_id)
            return self._full(node)

        lines = [mention(n.id) for n in graph.nodes if not graph.edges_at(n.id)]
        for edge in edges:
            details = self.display.edge_details(edge)
            rel = f"{edge.rel_type} {_pairs(details)}" if details else edge.rel_type
            lines.append(f"{mention(edge.src_id)} --{rel}--> {mention(edge.dst_id)}")
        return lines

    def _toon_pack(self, graph: Subgraph, proof: Sequence[Edge], fill: Sequence[Edge]) -> list[str]:
        by_label: dict[str, list[Node]] = {}
        for node in graph.nodes:
            by_label.setdefault(self.display.label(node), []).append(node)
        lines = []
        for label, nodes in sorted(by_label.items()):
            details = [self.display.details(n) for n in nodes]
            titles = [self.display.title(n) for n in nodes]
            keys = sorted({k for d in details for k in d})
            columns = ["ref", "id", *(["title"] if any(titles) else [])]
            columns += _columns(keys, {"ref", "id", "title"})
            rows = [
                [
                    self.aliases[n.id],
                    self.display.text(n.id),
                    *([title] if any(titles) else []),
                    *(d.get(k) for k in keys),
                ]
                for n, title, d in zip(nodes, titles, details, strict=True)
            ]
            lines += _table(label, columns, rows)
        edges = [(e, "proof") for e in proof] + [(e, "fill") for e in fill]
        if edges:
            # One column for all edge properties: most types have none, and a column for each
            # property would fill the table with nulls.
            details = [self.display.edge_details(e) for e, _ in edges]
            rows = [
                [self.aliases[e.src_id], e.rel_type, self.aliases[e.dst_id], part]
                + ([_plain_pairs(d)] if any(details) else [])
                for (e, part), d in zip(edges, details, strict=True)
            ]
            columns = ["src", "rel", "dst", "part", *(["props"] if any(details) else [])]
            lines += _table("edges", columns, rows)
        return lines

    def _gap_blocks(
        self, graph: Subgraph, anchors: Sequence[str], report: "GapsReport"
    ) -> list[str]:
        def links(gap: Any) -> str:
            return "; ".join(
                f"{x.src_label}-{x.rel_type}->{x.dst_label}" for x in gap.missing_links
            )

        if self.form is Form.TOON:
            lines = []
            if anchors:
                rows = [
                    [self.aliases[i], self.display.label(graph.node(i)), self.display.text(i)]
                    for i in anchors
                ]
                lines += _table("anchors", ["ref", "label", "id"], rows)
            if report.gaps:
                rows = [
                    [
                        self.aliases[g.start],
                        self.aliases[g.end] if g.end else f"any {g.target}",
                        g.reason,
                        links(g) or None,
                    ]
                    for g in report.gaps
                ]
                lines += _table("gaps", ["a", "b", "reason", "missing_links"], rows)
            return lines
        if not anchors:
            return ["NO_GROUNDED_PATH: no known entity was found"]
        lines = ["NO_GROUNDED_PATH: the graph does not connect these entities"]
        for gap in report.gaps:
            end = self._name(graph.node(gap.end)) if gap.end else f"any {gap.target}"
            names = f"{self._name(graph.node(gap.start))} and {end}"
            extra = f"; missing link: {links(gap)}" if gap.missing_links else ""
            lines.append(f"gap: {names} ({gap.reason}{extra})")
        return lines

    def _hint_lines(self, graph: Subgraph, hints: Sequence[tuple[str, str, int]]) -> list[str]:
        if self.form is Form.TOON:
            rows = [
                [
                    self.aliases[anchor],
                    self.aliases[i],
                    self.display.label(graph.node(i)),
                    self.display.text(i),
                    hops,
                ]
                for anchor, i, hops in hints
            ]
            return _table("near", ["anchor", "ref", "label", "id", "hops"], rows)
        return [
            f"near [{self.aliases[anchor]}]: {self._name(graph.node(i))} (hops={hops})"
            for anchor, i, hops in hints
        ]


def _plain_pairs(values: Mapping[str, Any]) -> str:
    return ", ".join(f"{k}={v if isinstance(v, str) else json.dumps(v)}" for k, v in values.items())


def _pairs(values: Mapping[str, Any]) -> str:
    return f"({_plain_pairs(values)})"


def _columns(keys: Iterable[str], reserved: set[str]) -> list[str]:
    """Name property columns, so that a property called "ref" does not repeat the ref column."""
    return [f"{k}_" if k in reserved else k for k in keys]


def _toon(value: str | float | bool | None) -> str:
    """Encode one TOON value, quoting text that would otherwise be read as something else."""
    if not isinstance(value, str):
        return json.dumps(value)
    plain = (
        value
        and value == value.strip()
        and value not in {"true", "false", "null"}
        and not value.startswith("-")
        and not _NUMBER.fullmatch(value)
        and not any(c in value for c in ',:"\\[]{}')
    )
    return value if plain else json.dumps(value, ensure_ascii=False)


def _table(name: str, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    def key(text: str) -> str:
        return text if re.fullmatch(r"[A-Za-z_][\w.]*", text) else json.dumps(text)

    header = f"{key(name)}[{len(rows)}]{{{','.join(map(key, columns))}}}:"
    return [header, *("  " + ",".join(map(_toon, row)) for row in rows)]
