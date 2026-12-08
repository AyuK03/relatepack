"""Verifier v0: check each sentence of an answer against the facts in its prompt, with no model.

The packed facts are loaded into their own in-memory Relate store, so compilations cannot affect
each other, and two checks run there as Cypher:

1. Every cited alias is in the prompt.
2. A path with the relationship types and the direction that the sentence states joins the nodes it
   cites.

A sentence is SUPPORTED only if a path was found. Time order, values and supersession are not
checked yet (P6.1 in docs/PLAN.md), so a sentence can be SUPPORTED and still give a wrong number.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from importlib.resources import files
from typing import Any, Self

import relate
import yaml

from relatepack.cypher import ALIAS, write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, Query
from relatepack.packer import Status
from relatepack.render import Renderer

ABSTENTION = "Not enough information"
_CITATION = re.compile(r"\[(N\d+(?:\s*[,;]\s*N\d+)*)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?!\[N\d)|\n+")  # "... INC-88. [N695]" is one sentence
_NEGATION = re.compile(r"\b(?:not|never|no|neither|nor|without|cannot)\b|n['’]t\b", re.IGNORECASE)
_ABSTAINS = re.compile(
    r"not enough information|insufficient information|cannot be determined|no grounded path",
    re.IGNORECASE,
)
_PATH = """
MATCH p = (a:Entity {id: $start})((x)-[r]-(y)
  WHERE (type(r) IN $follow AND startNode(r).id = x.id)
     OR (type(r) IN $against AND endNode(r).id = x.id)){1,%d}(b:Entity {id: $end})
WHERE type(last(relationships(p))) IN $last
RETURN [n IN nodes(p) | n.id] AS ids, length(p) AS hops ORDER BY hops, ids LIMIT 1
"""


class Verdict(StrEnum):
    SUPPORTED = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    UNDETERMINED = "UNDETERMINED"


@dataclass(frozen=True)
class Relation:
    """One way to state a relationship, and the walk that proves it."""

    name: str
    follow: tuple[str, ...]
    against: tuple[str, ...] = ()
    last: tuple[str, ...] = ()
    max_hops: int = 1


@dataclass(frozen=True)
class Finding:
    sentence: str
    verdict: Verdict
    reason: str
    cited: tuple[str, ...] = ()  # aliases, in the order written
    paths: tuple[tuple[str, ...], ...] = ()  # node ids of the paths found


@dataclass(frozen=True)
class Report:
    sha256: str
    findings: tuple[Finding, ...]

    @property
    def counts(self) -> dict[str, int]:
        found = Counter(f.verdict for f in self.findings)
        return {str(v): found[v] for v in Verdict}

    @property
    def ok(self) -> bool:
        """False if a sentence is unsupported or contradicted."""
        bad = {Verdict.UNSUPPORTED, Verdict.CONTRADICTED}
        return not any(f.verdict in bad for f in self.findings)


Phrases = Mapping[str, tuple[Relation, bool]]  # phrase -> relation, and whether it is reversed


@cache
def verb_phrases() -> Phrases:
    """Read the bundled phrases. Raises ValueError for an unknown key or a repeated phrase."""
    text = files("relatepack").joinpath("profiles", "verbs.yaml").read_text(encoding="utf-8")
    phrases: dict[str, tuple[Relation, bool]] = {}
    for name, rules in yaml.safe_load(text)["relations"].items():
        unknown = set(rules) - {"forward", "reverse", "follow", "against", "last", "max_hops"}
        if unknown:
            raise ValueError(f"{name}: unknown keys {sorted(unknown)}")
        follow, against = tuple(rules.get("follow", ())), tuple(rules.get("against", ()))
        last = tuple(rules.get("last", (*follow, *against)))
        relation = Relation(name, follow, against, last, int(rules.get("max_hops", 1)))
        for key, reverse in (("forward", False), ("reverse", True)):
            for phrase in rules.get(key, ()):
                if phrase in phrases:
                    raise ValueError(f"{name}: {phrase!r} is already used")
                phrases[phrase] = (relation, reverse)
    return phrases


def packed_graph(compilation: Mapping[str, Any]) -> Subgraph:
    """Rebuild the packed facts and check that they are the ones in the prompt.

    Rendering them again must give the same prompt and hash, otherwise ValueError is raised.
    """
    nodes = [Node(n["id"], tuple(n["labels"]), n["props"]) for n in compilation["nodes"]]
    parts: dict[str, list[Edge]] = {"proof": [], "fill": []}
    for e in compilation["edges"]:
        parts[e["part"]].append(Edge(e["src"], e["rel"], e["dst"], e["props"]))
    graph = Subgraph(nodes, (*parts["proof"], *parts["fill"]))
    if compilation["status"] == Status.GROUNDED:
        aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
        query = Query(Intent(compilation["intent"]), compilation["target"])
        missing = {n.id for n in graph.nodes} - aliases.keys()
        if missing:
            raise ValueError(f"the compilation has no alias for {', '.join(sorted(missing))}")
        rendered = Renderer(aliases, compilation["budget"], query=query).pack(
            graph, parts["proof"], parts["fill"]
        )
        if (rendered.sha256, rendered.text) != (compilation["sha256"], compilation["ir"]):
            raise ValueError("the facts in the compilation do not match its prompt and hash")
    return graph


def split_sentences(answer: str) -> list[str]:
    """Split on sentence ends and lines, without list markers."""
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", answer, flags=re.MULTILINE)
    return [part.strip() for part in _SENTENCE_END.split(text) if re.search(r"\w", part)]


class Verifier:
    """Checks answers against one compilation. Use as a context manager, or call close()."""

    def __init__(self, compilation: Mapping[str, Any]) -> None:
        graph = packed_graph(compilation)
        self.sha256 = compilation["sha256"]
        self.grounded = compilation["status"] == Status.GROUNDED
        aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
        # A NO_GROUNDED_PATH prompt names nodes but states no facts about them.
        known = {n.id for n in graph.nodes}
        named = [Node(i) for i in aliases if i not in known]
        self.phrases = dict(verb_phrases())
        for rel_type in sorted({e.rel_type for e in graph.edges}):
            self.phrases[rel_type] = (Relation(rel_type, (rel_type,), last=(rel_type,)), False)
        self._types = {e.rel_type for e in graph.edges}
        # Longest first, so that "caused by" is not read as "caused". Types are matched as written,
        # ordinary phrases in any case.
        words = [
            re.escape(p)
            if p in self._types
            else "(?i:" + r"\s+".join(map(re.escape, p.split())) + ")"
            for p in sorted(self.phrases, key=lambda p: (-len(p), p))
        ]
        self._verb = re.compile(rf"(?<![\w-])(?:{'|'.join(words)})(?![\w-])")
        self.db = relate.connect(":memory:")
        write_graph(self.db, Subgraph((*graph.nodes, *named), graph.edges), aliases)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    def verify(self, answer: str) -> Report:
        return Report(self.sha256, tuple(self.check(s) for s in split_sentences(answer)))

    def check(self, sentence: str) -> Finding:
        groups = list(_CITATION.finditer(sentence))
        cited = tuple(dict.fromkeys(a for g in groups for a in re.findall(r"N\d+", g[1])))

        def finding(
            verdict: Verdict, reason: str, paths: Iterable[tuple[str, ...]] = ()
        ) -> Finding:
            return Finding(sentence, verdict, reason, cited, tuple(paths))

        verbs = list(self._verb.finditer(sentence))
        if not cited:
            if _ABSTAINS.search(sentence) and not verbs:
                if self.grounded:
                    return finding(Verdict.UNDETERMINED, "abstains, but the prompt has a path")
                return finding(Verdict.SUPPORTED, "abstains, and the prompt has no grounded path")
            return finding(Verdict.UNDETERMINED, "no citation")
        nodes = self._cited_nodes(cited)
        unknown = [alias for alias in cited if alias not in nodes]
        if unknown:
            return finding(Verdict.CONTRADICTED, f"not in the prompt: {', '.join(unknown)}")
        if _NEGATION.search(sentence):
            return finding(Verdict.UNDETERMINED, "negated statements are not checked")
        if not verbs:
            return finding(Verdict.UNDETERMINED, "states no known relationship")

        claims = self._claims(sentence, verbs, self._positions(sentence, nodes))
        paths, unclear = [], {nodes[a]["id"] for a in cited}
        for verb, subjects, objects in claims:
            relation, reverse = self._relation(verb)
            for subject in subjects:
                for obj in objects:
                    start, end = (obj, subject) if reverse else (subject, obj)
                    path = self._path(relation, start, end)
                    if path is None:
                        wrong_way = self._path(relation, end, start) is not None
                        why = "the direction is wrong" if wrong_way else "no such path"
                        return finding(Verdict.UNSUPPORTED, f"{subject} {verb} {obj}: {why}", paths)
                    paths.append(path)
                    unclear -= {subject, obj}
        if unclear or any(not s or not o for _, s, o in claims):
            return finding(Verdict.UNDETERMINED, "a relationship has only one cited side", paths)
        return finding(Verdict.SUPPORTED, "; ".join(" - ".join(p) for p in paths), paths)

    def _relation(self, verb: str) -> tuple[Relation, bool]:
        return (
            self.phrases[verb]
            if verb in self._types
            else self.phrases[" ".join(verb.lower().split())]
        )

    def _cited_nodes(self, aliases: Iterable[str]) -> dict[str, dict[str, Any]]:
        rows = self.db.execute(
            f"MATCH (n:Entity) WHERE n.{ALIAS} IN $aliases "
            f"RETURN n.{ALIAS} AS alias, n.id AS id, n.name AS name, n.key AS key ORDER BY alias",
            {"aliases": list(aliases)},
        ).fetchall()
        return {row["alias"]: dict(row) for row in rows}

    def _positions(
        self, sentence: str, nodes: Mapping[str, Mapping[str, Any]]
    ) -> list[tuple[int, str]]:
        """Return where each cited node is mentioned: by id, name or key, else at its citation.

        Models often put every citation at the end, where it does not show who did what.
        """
        places = set()
        for alias, node in nodes.items():
            names = [re.escape(str(node[k])) for k in ("id", "name", "key") if node[k]]
            names += [name.replace(r"\-", r"[\s-]") for name in names]  # "PR 412" is pr-412
            pattern = rf"(?<![\w-])(?:{'|'.join(names)})(?![\w-])"
            found = [m.start() for m in re.finditer(pattern, sentence, re.IGNORECASE)]
            if not found:
                found = [m.start() for m in re.finditer(rf"\b{alias}\b", sentence)]
            places.update((at, node["id"]) for at in found)
        return sorted(places)

    @staticmethod
    def _claims(
        sentence: str, verbs: list[re.Match[str]], places: list[tuple[int, str]]
    ) -> list[tuple[str, list[str], list[str]]]:
        """Return (verb, subjects, objects): the nodes between it and the verbs on either side.

        In "A affected B and was caused by C", the second verb has no subject of its own after
        "and", so it takes the first one's.
        """
        claims: list[tuple[str, list[str], list[str]]] = []
        for i, verb in enumerate(verbs):
            left = verbs[i - 1].end() if i else 0
            right = verbs[i + 1].start() if i + 1 < len(verbs) else len(sentence)
            before = [(at, node) for at, node in places if left <= at < verb.start()]
            subjects = [node for _, node in before]
            since = sentence[before[-1][0] if before else left : verb.start()]
            if claims and re.search(r"\b(?:and|but)\b", since):
                subjects = claims[-1][1]
            objects = [node for at, node in places if verb.end() <= at < right]
            claims.append((verb[0], list(dict.fromkeys(subjects)), list(dict.fromkeys(objects))))
        return claims

    def _path(self, relation: Relation, start: str, end: str) -> tuple[str, ...] | None:
        rows = self.db.execute(
            _PATH % relation.max_hops,
            {
                "start": start,
                "end": end,
                "follow": list(relation.follow),
                "against": list(relation.against),
                "last": list(relation.last),
            },
        ).fetchall()
        return tuple(rows[0]["ids"]) if rows else None


def verify(answer: str, compilation: Mapping[str, Any]) -> Report:
    """Check an answer against a compilation (see Compilation.to_json)."""
    with Verifier(compilation) as verifier:
        return verifier.verify(answer)
