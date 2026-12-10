"""Check each sentence of an answer against the facts in its prompt, with no model.

The packed facts are loaded into their own in-memory Relate store, so compilations cannot affect
each other. Seven checks apply where they fit the sentence (see Check); the first that fails decides
the verdict. A sentence is SUPPORTED only if a path, or a stated value or date, was found for it.

The time check uses the same times and the same rule as the packer. What the packer proves, a
correctly worded claim can therefore state (tests/test_verifier_invariant.py).

Only relationships, values and dates are checked. Other words in a SUPPORTED sentence are not.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cache
from importlib.resources import files
from typing import Any, Literal, Self

import relate
import yaml

from relatepack.cypher import ALIAS, write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, Query, TimeRule, default_profile
from relatepack.packer import MAX_HOPS, Status
from relatepack.quantities import Quantity, blank, find_days, find_quantities, property_quantities
from relatepack.render import Renderer
from relatepack.time_order import (
    ALL_TIMES,
    CHANGED_BY,
    CLAIM,
    CONFIGS,
    INCIDENTS,
    OPPOSITE,
    PRS,
    node_time,
    parse_time,
)

ABSTENTION = "Not enough information"
_CITATION = re.compile(r"\[(N\d+(?:\s*[,;]\s*N\d+)*)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?!\[N\d)|\n+")  # "... INC-88. [N695]" is one sentence
_NEGATION = re.compile(r"\b(?:not|never|no|neither|nor|without|cannot)\b|n['’]t\b", re.IGNORECASE)
_ABSTAINS = re.compile(
    r"not enough information|insufficient information|cannot be determined|no grounded path",
    re.IGNORECASE,
)
_OPEN_QUESTION = re.compile(r"\b(?:whether|if|what|which|who|why|how)\b", re.IGNORECASE)
_PASSIVE = re.compile(r"\b(?:was|were|is|are|been|being|got)\s+(?:\w+ly\s+)?$", re.IGNORECASE)
_TENTATIVE = re.compile(
    r"\?[\s\0]*$|\b(?:may|might|could|would|if|unless|whether|possibly|perhaps|maybe|"
    r"likely|unlikely|probably|presumably|seems?|appears?|suspected)\b",
    re.IGNORECASE,
)
_NEW_CLAUSE = re.compile(r"\b(?:and|but|while|whereas|so|then)\b|;", re.IGNORECASE)
_RELATIVE_CLAUSE = re.compile(r"\b(?:which|that|who)\b", re.IGNORECASE)
_COPULA = re.compile(r"\b(?:is|was|are|were)\b", re.IGNORECASE)

# How a superseded node is described
_HISTORY = re.compile(
    r"\b(?:supersed\w+|previous(?:ly)?|former(?:ly)?|old|older|earlier|used to|outdated|replaced?s?|"
    r"historical(?:ly)?|once|until|retired|deprecated|governed(?!\s+by))\b",
    re.IGNORECASE,
)
_CURRENT = re.compile(r"\b(?:current(?:ly)?|still|in force|latest|active|today)\b", re.IGNORECASE)
_OBLIGES = re.compile(r"\b(?:must|shall|requires?|ha(?:s|ve) to)\b", re.IGNORECASE)

# What stands right before or after a number
_NEW = re.compile(r"\bto\s+(?:just\s+|only\s+)?$", re.IGNORECASE)
_OLD = re.compile(r"\bfrom\s+$", re.IGNORECASE)
_NOW = re.compile(r"(?:\b(?:is|equals)(?:\s+(?:now|currently|set\s+to))*|=)\s+$", re.IGNORECASE)
_STATES = re.compile(r"(?:\b(?:to|from|is|was|at|of|equals)|=)\s+$", re.IGNORECASE)
_INEXACT = re.compile(
    r"(?:\b(?:lasted|for|after|within|about|around|roughly|approximately|nearly|almost|over)|~)\s*$",
    re.IGNORECASE,
)
_RELATIVE = re.compile(r"^\s*(?:later|earlier|before|after|ago)\b", re.IGNORECASE)
_CLOCK = re.compile(r"(?<![\w:])(\d{1,2}:\d{2})(?::\d{2})?(?![\w:])")
_STATUS_CODE = re.compile(r"(?<![\w.])([45]\d\d)s(?!\w)")  # "504s" are errors, not seconds
_DIFF = re.compile(r"\s*(?:->|→|=>)\s*")
# Words that add nothing to a statement of one value or date
_FILLER = frozenset(
    [
        "a",
        "an",
        "and",
        "at",
        "by",
        "currently",
        "equals",
        "in",
        "is",
        "it",
        "its",
        "now",
        "of",
        "on",
        "s",
        "service",
        "set",
        "the",
        "to",
        "value",
        "was",
        "with",
    ]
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


FAILING = frozenset({Verdict.UNSUPPORTED, Verdict.CONTRADICTED})


class Check(StrEnum):
    ID_EXISTS = "id_exists"  # every citation is in the prompt, and belongs to the entity named
    RELATION = "relation"  # a path with the stated types and direction joins the cited nodes
    TIME_ORDER = "time_order"  # the cited change is not after its effect, or before what it fixed
    VALUES = "values"  # numbers, units and dates match the cited facts
    SUPERSESSION = "supersession"  # a superseded node is not described as current
    COVERAGE = "coverage"  # what is claimed is cited
    ABSTENTION = "abstention"  # nothing is asserted from a NO_GROUNDED_PATH prompt


@dataclass(frozen=True)
class Relation:
    """One way to state a relationship, and the walk that proves it."""

    name: str
    follow: tuple[str, ...]
    against: tuple[str, ...] = ()
    last: tuple[str, ...] = ()
    max_hops: int = 1
    time: TimeRule = TimeRule.NONE


@dataclass(frozen=True)
class Claim:
    """A verb in a sentence, with the cited nodes on either side of it."""

    verb: str
    at: int
    relation: Relation
    reverse: bool  # the subject is the end of the walk
    subjects: tuple[str, ...]
    objects: tuple[str, ...]
    other_subjects: tuple[str, ...] = ()  # what "which" may refer to instead

    @property
    def pairs(self) -> list[tuple[str, str]]:
        """Return (start, end) of every walk the claim needs."""
        pairs = [(s, o) for s in self.subjects for o in self.objects]
        return [(o, s) for s, o in pairs] if self.reverse else pairs


@dataclass(frozen=True)
class Finding:
    sentence: str
    verdict: Verdict
    reason: str
    check: Check | None = None  # the check that decided a verdict other than SUPPORTED
    passed: tuple[Check, ...] = ()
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
    def checks(self) -> dict[str, dict[str, int]]:
        """Return how many sentences passed each check, and how many it stopped."""
        passed = Counter(c for f in self.findings for c in f.passed)
        stopped = Counter(f.check for f in self.findings if f.check)
        return {str(c): {"passed": passed[c], "stopped": stopped[c]} for c in Check}

    @property
    def grounding_score(self) -> float:
        """Return the share of sentences that are SUPPORTED; 0 for an empty answer."""
        good = sum(f.verdict is Verdict.SUPPORTED for f in self.findings)
        return good / len(self.findings) if self.findings else 0.0

    @property
    def ok(self) -> bool:
        """False if a sentence is unsupported or contradicted."""
        return not any(f.verdict in FAILING for f in self.findings)

    def gate(self, mode: Literal["drop", "flag"]) -> str:
        """Return the answer as the user should see it, one sentence per line.

        "drop" removes unsupported and contradicted sentences, and abstains if nothing is left.
        "flag" keeps every sentence and marks those that are not SUPPORTED.
        """
        if mode == "flag":
            lines = [
                f.sentence
                + ("" if f.verdict is Verdict.SUPPORTED else f" ({f.verdict}: {f.reason})")
                for f in self.findings
            ]
        elif mode == "drop":
            lines = [f.sentence for f in self.findings if f.verdict not in FAILING]
        else:
            raise ValueError(f"unknown gate mode: {mode!r}")
        return "\n".join(lines or [f"{ABSTENTION}."]) + "\n"


@dataclass(frozen=True)
class Verbs:
    """The contents of profiles/verbs.yaml."""

    phrases: Mapping[str, tuple[Relation, bool]]  # phrase -> relation, and whether it is reversed
    up: frozenset[str]
    down: frozenset[str]
    events: Mapping[str, str]


@cache
def load_verbs() -> Verbs:
    """Read the bundled phrases. Raises ValueError for an unknown key or a repeated phrase."""
    text = files("relatepack").joinpath("profiles", "verbs.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    phrases: dict[str, tuple[Relation, bool]] = {}
    known = {"forward", "reverse", "follow", "against", "direction", "last", "max_hops", "time"}
    intents = default_profile().intents
    for name, rules in data["relations"].items():
        if set(rules) - known:
            raise ValueError(f"{name}: unknown keys {sorted(set(rules) - known)}")
        follow, against = tuple(rules.get("follow", ())), tuple(rules.get("against", ()))
        if "direction" in rules:  # the packer's own lists, from intent.yaml
            source = intents[Intent(rules["direction"])]
            follow, against = tuple(sorted(source.follow)), tuple(sorted(source.against))
        hops = rules.get("max_hops", 1)
        relation = Relation(
            name,
            follow,
            against,
            tuple(rules.get("last", (*follow, *against))),
            MAX_HOPS if hops == "proof" else int(hops),
            TimeRule(rules.get("time", "none")),
        )
        for key, reverse in (("forward", False), ("reverse", True)):
            for phrase in rules.get(key, ()):
                if phrase in phrases:
                    raise ValueError(f"{name}: {phrase!r} is already used")
                phrases[phrase] = (relation, reverse)
    return Verbs(phrases, frozenset(data["up"]), frozenset(data["down"]), dict(data["events"]))


def packed_graph(compilation: Mapping[str, Any]) -> Subgraph:
    """Rebuild the packed facts and check that they are the ones in the prompt.

    Rendering them again must give the same prompt and hash, otherwise ValueError is raised.
    """
    nodes = [Node(n["id"], tuple(n["labels"]), n["props"]) for n in compilation["nodes"]]
    parts: dict[str, list[Edge]] = {"proof": [], "fill": []}
    for e in compilation["edges"]:
        parts[e["part"]].append(Edge(e["src"], e["rel"], e["dst"], e["props"]))
    graph = Subgraph(nodes, (*parts["proof"], *parts["fill"]))
    if compilation["status"] in (Status.GROUNDED, Status.UNCONNECTED):
        aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
        query = Query(Intent(compilation["intent"]), compilation["target"])
        missing = {n.id for n in graph.nodes} - aliases.keys()
        if missing:
            raise ValueError(f"the compilation has no alias for {', '.join(sorted(missing))}")
        as_of = compilation.get("as_of")
        rendered = Renderer(aliases, compilation["budget"], query=query, as_of=as_of).pack(
            graph, parts["proof"], parts["fill"], compilation["status"]
        )
        if (rendered.sha256, rendered.text) != (compilation["sha256"], compilation["ir"]):
            raise ValueError("the facts in the compilation do not match its prompt and hash")
    return graph


def split_sentences(answer: str) -> list[str]:
    """Split on sentence ends and lines, without list markers."""
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", answer, flags=re.MULTILINE)
    return [part.strip() for part in _SENTENCE_END.split(text) if re.search(r"\w", part)]


@dataclass
class _Values:
    """The result of comparing the numbers and dates in a sentence with the cited facts."""

    wrong: str | None = None
    unknown: str | None = None
    matched: int = 0
    stated: bool = False  # a value or date is said to be the node's own
    rest: str = ""  # the sentence without its names, numbers and dates


@dataclass(frozen=True)
class _Names:
    """Where a sentence names entities."""

    places: tuple[tuple[int, str], ...]  # position and id of each cited node
    spans: tuple[tuple[int, int], ...]  # everything that is a name, and so not a value
    foreign: tuple[tuple[int, str, str | None], ...]  # position, text and label; not cited
    unnamed: frozenset[str] = field(default_factory=frozenset)  # cited, but never named


class Verifier:
    """Checks answers against one compilation. Use as a context manager, or call close()."""

    def __init__(self, compilation: Mapping[str, Any]) -> None:
        graph = packed_graph(compilation)
        self.sha256 = compilation["sha256"]
        self.grounded = compilation["status"] == Status.GROUNDED
        self.causal = compilation["intent"] == Intent.CAUSAL
        aliases = {node_id: alias for alias, node_id in compilation["aliases"].items()}
        # A NO_GROUNDED_PATH prompt names nodes but states no facts about them.
        known = {n.id for n in graph.nodes}
        self.graph = Subgraph(
            (*graph.nodes, *(Node(i) for i in aliases if i not in known)), graph.edges
        )
        self.verbs = load_verbs()
        self._types = {e.rel_type for e in graph.edges}
        self.phrases = dict(self.verbs.phrases)
        for rel_type in sorted(self._types):
            self.phrases[rel_type] = (Relation(rel_type, (rel_type,), last=(rel_type,)), False)
        # Longest first, so that "caused by" is not read as "caused". Types are matched as written,
        # ordinary phrases in any case.
        words = [
            re.escape(p)
            if p in self._types
            else "(?i:" + r"\s+".join(map(re.escape, p.split())) + ")"
            for p in sorted(self.phrases, key=lambda p: (-len(p), p))
        ]
        self._verb = re.compile(rf"(?<![\w-])(?:{'|'.join(words)})(?![\w-])")
        self._names = {n.id: self._name_pattern(n) for n in self.graph.nodes}
        self._id_labels = {
            m[1].lower(): self._label(n)
            for n in self.graph.nodes
            if (m := re.fullmatch(r"([A-Za-z]+)-\d+", n.id))
        }
        self.db = relate.connect(":memory:")
        write_graph(self.db, self.graph, aliases)
        rows = self.db.execute(
            "MATCH (n:Entity) WHERE toLower(n.status) = 'superseded' "
            "OR EXISTS { MATCH (:Entity)-[:SUPERSEDES]->(n) } RETURN n.id AS id ORDER BY id"
        ).fetchall()
        self.superseded = frozenset(row["id"] for row in rows)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self.db.close()

    def verify(self, answer: str) -> Report:
        return Report(self.sha256, tuple(self.check(s) for s in split_sentences(answer)))

    def check(self, sentence: str) -> Finding:
        groups = [re.findall(r"N\d+", g[1]) for g in _CITATION.finditer(sentence)]
        cited = tuple(dict.fromkeys(alias for group in groups for alias in group))
        passed: list[Check] = []
        paths: list[tuple[str, ...]] = []

        def finding(verdict: Verdict, reason: str, check: Check | None = None) -> Finding:
            return Finding(sentence, verdict, reason, check, tuple(passed), cited, tuple(paths))

        nodes = self._cited_nodes(cited)
        names = self._read_names(sentence, nodes)
        # Words inside a name or a date are not verbs or negations: "no-cache", "May 5".
        days = [(day.start, day.end) for day in find_days(sentence)]
        text = blank(sentence, [*names.spans, *days])
        verbs = list(self._verb.finditer(text))
        negated = bool(_NEGATION.search(text))
        if not cited:
            if self._abstains(text, verbs):
                if self.grounded:
                    reason = "abstains, but the prompt has a path"
                    return finding(Verdict.UNDETERMINED, reason, Check.ABSTENTION)
                passed.append(Check.ABSTENTION)
                return finding(Verdict.SUPPORTED, "abstains, and the prompt has no grounded path")
            if verbs and not negated and not self.grounded:
                reason = "the prompt has no grounded path"
                return finding(Verdict.UNSUPPORTED, reason, Check.ABSTENTION)
            return finding(Verdict.UNDETERMINED, "no citation", Check.COVERAGE)

        unknown = [alias for alias in cited if alias not in nodes]
        if unknown:
            reason = f"not in the prompt: {', '.join(unknown)}"
            return finding(Verdict.CONTRADICTED, reason, Check.ID_EXISTS)
        wrong = self._miscited(names)
        if wrong:
            return finding(Verdict.CONTRADICTED, wrong, Check.ID_EXISTS)
        passed.append(Check.ID_EXISTS)
        if negated:
            reason = "negated statements are not checked"
            return finding(Verdict.UNDETERMINED, reason, Check.RELATION)

        claims = []
        for claim in self._claims(text, verbs, names.places):
            chosen, found = claim, self._prove(claim)
            if None in found.values() and claim.other_subjects:
                other = replace(claim, subjects=claim.other_subjects)
                if None not in (proved := self._prove(other)).values():
                    chosen, found = other, proved
            claims.append(chosen)
            paths += [path for path in found.values() if path]
            missing = [pair for pair, path in found.items() if path is None]
            if not missing:
                continue
            said = f"{' and '.join(claim.subjects)} {claim.verb} {' and '.join(claim.objects)}"
            if not self.grounded:
                reason = f"{said}: the prompt has no grounded path"
                return finding(Verdict.UNSUPPORTED, reason, Check.ABSTENTION)
            proven = {i for pair, path in found.items() if path for i in pair}
            several = len(claim.subjects) > 1 and len(claim.objects) > 1
            if several and proven == {*claim.subjects, *claim.objects}:
                reason = f"{said}: it is not clear which goes with which"
                return finding(Verdict.UNDETERMINED, reason, Check.RELATION)
            start, end = missing[0]
            back = self._path(claim.relation, end, start)
            why = "the direction is wrong" if back else f"no such path, {start} to {end}"
            return finding(Verdict.UNSUPPORTED, f"{said}: {why}", Check.RELATION)
        joined = {i for claim in claims for pair in claim.pairs for i in pair}
        related = bool(claims) and joined == set(nodes.values()) and all(c.pairs for c in claims)
        if related:
            passed.append(Check.RELATION)

        timed = [
            self._time_order(claim.relation, start, end, set(nodes.values()))
            for claim in claims
            if claim.relation.time is not TimeRule.NONE
            for start, end in claim.pairs
        ]
        problems = [t for t in timed if t]
        for verdict, reason in sorted(problems, key=lambda p: p[0] is Verdict.UNDETERMINED):
            return finding(verdict, reason, Check.TIME_ORDER)
        if timed:
            passed.append(Check.TIME_ORDER)

        values = self._values(sentence, claims, names, set(nodes.values()), paths)
        if values.wrong:
            return finding(Verdict.CONTRADICTED, values.wrong, Check.VALUES)
        stale = self._stale(text, claims, set(nodes.values()))
        if stale:
            return finding(Verdict.CONTRADICTED, stale, Check.SUPERSESSION)
        if self.superseded.intersection(nodes.values()):
            passed.append(Check.SUPERSESSION)
        if values.unknown:
            return finding(Verdict.UNDETERMINED, values.unknown, Check.VALUES)
        if values.matched:
            passed.append(Check.VALUES)

        if names.foreign:
            reason = f"named but not cited: {', '.join(text for _, text, _ in names.foreign)}"
            return finding(Verdict.UNDETERMINED, reason, Check.COVERAGE)
        passed.append(Check.COVERAGE)
        if _TENTATIVE.search(text):
            return finding(Verdict.UNDETERMINED, "asked or supposed, not stated", Check.RELATION)
        if related:
            return finding(Verdict.SUPPORTED, "; ".join(" - ".join(p) for p in paths))
        if (
            not verbs
            and len(nodes) == 1
            and values.stated
            and self._only_states(values.rest, nodes)
        ):
            return finding(Verdict.SUPPORTED, "the value is in the prompt")
        reason = (
            "a relationship has only one cited side" if claims else "states no known relationship"
        )
        return finding(Verdict.UNDETERMINED, reason, Check.RELATION)

    @staticmethod
    def _abstains(sentence: str, verbs: Sequence[re.Match[str]]) -> bool:
        """Return True for "not enough information", also "... to say whether A caused B"."""
        found = _ABSTAINS.search(sentence)
        if not found:
            return False
        opened = _OPEN_QUESTION.search(sentence, found.end())
        return all(opened and opened.end() <= verb.start() for verb in verbs)

    def _cited_nodes(self, aliases: Iterable[str]) -> dict[str, str]:
        rows = self.db.execute(
            f"MATCH (n:Entity) WHERE n.{ALIAS} IN $aliases "
            f"RETURN n.{ALIAS} AS alias, n.id AS id ORDER BY alias",
            {"aliases": list(aliases)},
        ).fetchall()
        return {row["alias"]: row["id"] for row in rows}

    # Names

    @staticmethod
    def _label(node: Node) -> str | None:
        return next((x for x in node.labels if x != "Entity"), None)

    @staticmethod
    def _name_pattern(node: Node) -> re.Pattern[str]:
        """Match the node's id, name or key in any case; pr-412 is also "PR 412" or "PR #412"."""
        names = [str(node.props[k]) for k in ("name", "key") if node.props.get(k)]
        patterns = [re.escape(x).replace(r"\-", r"[\s-]") for x in (node.id, *names)]
        if m := re.fullmatch(r"([A-Za-z]+)-(\d+)", node.id):
            prefix = "(?:pr|pull request)" if m[1].lower() == "pr" else m[1]
            patterns.append(rf"{prefix}[\s-]*#?{m[2]}")
        return re.compile(rf"(?<![\w-])(?:{'|'.join(patterns)})(?![\w-])", re.IGNORECASE)

    def _read_names(self, sentence: str, nodes: Mapping[str, str]) -> _Names:
        """Find every entity in the sentence.

        A cited node is where it is named, else at its citation: models often put every citation at
        the end, where it does not show who did what.
        """
        cited, places, foreign = set(nodes.values()), set(), []
        spans = [m.span() for m in _CITATION.finditer(sentence)]
        unnamed = set()
        for node in self.graph.nodes:
            found = [m.span() for m in self._names[node.id].finditer(sentence)]
            spans += found
            if node.id in cited:
                places.update((start, node.id) for start, _ in found)
                if not found:
                    unnamed.add(node.id)
            else:
                foreign += [(a, sentence[a:b], self._label(node)) for a, b in found]
            # "session-cache-v2" is another entity than session-cache.
            for name in (node.props.get("name"), node.props.get("key")):
                if name:
                    longer = rf"(?<![\w-]){re.escape(str(name))}-v?\d+(?![\w-])"
                    for m in re.finditer(longer, sentence, re.IGNORECASE):
                        if not any(p.fullmatch(m[0]) for p in self._names.values()):
                            foreign.append((m.start(), m[0], self._label(node)))
                            spans.append(m.span())
        for prefix, label in self._id_labels.items():
            words = "(?:pr|pull request)" if prefix == "pr" else prefix
            for m in re.finditer(
                rf"(?<![\w-]){words}[\s-]*#?\d+(?![\w-])", sentence, re.IGNORECASE
            ):
                if not any(a <= m.start() and m.end() <= b for a, b in spans):
                    foreign.append((m.start(), m[0], label))
                    spans.append(m.span())
        for alias, node_id in nodes.items():
            if node_id in unnamed:
                places.update((m.start(), node_id) for m in re.finditer(rf"\b{alias}\b", sentence))
        return _Names(
            tuple(sorted(places)), tuple(spans), tuple(sorted(foreign)), frozenset(unnamed)
        )

    def _miscited(self, names: _Names) -> str | None:
        """Report "PR 415 [N570]" when N570 is pr-412: one entity named, another of its kind cited."""
        for at, node_id in names.places:
            label = self._label(self.graph.node(node_id))
            if node_id not in names.unnamed or label is None:
                continue
            for where, text, other in names.foreign:
                if other == label and where < at:
                    return f"names {text}, but cites {node_id}"
        return None

    # Relationships

    def _claims(
        self,
        sentence: str,
        verbs: Sequence[re.Match[str]],
        places: Sequence[tuple[int, str]],
    ) -> list[Claim]:
        """Return a claim per verb: the nodes between it and the verbs on either side.

        - In "A affected B and was caused by C", the second verb has no subject of its own after
          "and", so it takes the first one's.
        - In "A set B and C set D", C starts a new clause, so it is not an object of the first verb. In
          "A affected B and C, which depend on D" it is.
        - In "A raised B, which resolved C", "which" is B or the change that A made.
        - In "A resolved B by raising C", A did both.
        - In "the root cause of A is B", both nodes follow the phrase, and B is the subject.
        - In "A was set to 60s by B", the verb is passive, so B is the one that changed A.
        """

        def unique(found: Iterable[tuple[int, str]]) -> tuple[str, ...]:
            return tuple(dict.fromkeys(node for _, node in found))

        claims: list[Claim] = []
        for i, verb in enumerate(verbs):
            phrase = verb[0] if verb[0] in self._types else " ".join(verb[0].lower().split())
            relation, reverse = self.phrases[phrase]
            left = verbs[i - 1].end() if i else 0
            right = verbs[i + 1].start() if i + 1 < len(verbs) else len(sentence)
            before = [(at, node) for at, node in places if left <= at < verb.start()]
            after = [(at, node) for at, node in places if verb.end() <= at < right]
            if i:
                before = before[self._clause_start(sentence, before, verb.start(), left) :]
            if i + 1 < len(verbs):
                after = after[
                    : self._clause_start(sentence, after, right, verb.end()) or len(after)
                ]
            subjects, objects, other = unique(before), unique(after), ()
            since = sentence[before[-1][0] if before else left : verb.start()]
            if claims and re.search(r"\b(?:and|but)\b", since):
                subjects = claims[-1].subjects
            elif claims and phrase.startswith("by "):
                subjects = tuple(
                    i for i in (*claims[-1].subjects, *claims[-1].objects) if self._has(i, PRS)
                )
            elif claims and claims[-1].relation.name == "change" and _RELATIVE_CLAUSE.search(since):
                other = tuple(dict.fromkeys(start for start, _ in claims[-1].pairs))
            elif not before and after and phrase.endswith((" of", " for")):
                copula = _COPULA.search(sentence, after[0][0], right)
                if copula:
                    subjects = unique(x for x in after if x[0] > copula.start())
                    objects = unique(x for x in after if x[0] < copula.start())
            if relation.name == "change" and not reverse:
                reverse = bool(_PASSIVE.search(sentence[: verb.start()]))
            claims.append(Claim(phrase, verb.start(), relation, reverse, subjects, objects, other))
        return claims

    @staticmethod
    def _clause_start(
        sentence: str, between: Sequence[tuple[int, str]], verb: int, left: int
    ) -> int:
        """Return the index of the first node of a new clause before a verb; 0 if there is none."""
        if not between or _RELATIVE_CLAUSE.search(sentence, between[-1][0], verb):
            return 0
        starts = [m.start() for m in _NEW_CLAUSE.finditer(sentence, left, between[-1][0])]
        return sum(at < starts[-1] for at, _ in between) if starts else 0

    def _prove(self, claim: Claim) -> dict[tuple[str, str], tuple[str, ...] | None]:
        return {(a, b): self._path(claim.relation, a, b) for a, b in claim.pairs}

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

    # Time order

    def _has(self, node_id: str, props: Mapping[str, str]) -> bool:
        return any(label in props for label in self.graph.node(node_id).labels)

    def _linked(self, src: str, rel_type: str, dst: str) -> bool:
        return any(e.key == (src, rel_type, dst) for e in self.graph.edges_at(src))

    def _changes(self, config: str) -> list[str]:
        """Return the PRs in the prompt that modified a config."""
        edges = self.graph.edges_at(config)
        ids = {e.src_id for e in edges if e.rel_type == CHANGED_BY and e.dst_id == config}
        return sorted(i for i in ids if self._has(i, PRS))

    def _time_order(
        self, relation: Relation, effect: str, change: str, cited: set[str]
    ) -> tuple[Verdict, str] | None:
        """Compare the change that the sentence cites with the incident.

        For a config, the change is a PR that the sentence also cites; its updated_at is only the
        latest update. A missing time never counts against a claim, as in the packer.
        """
        causal = relation.time is TimeRule.CAUSE_NOT_AFTER_INCIDENT
        events = (
            [change] if self._has(change, PRS) else [i for i in self._changes(change) if i in cited]
        )

        def fits(event: str, incident: str, props: Mapping[str, str] = PRS) -> bool:
            a = node_time(self.graph.node(event), props)
            b = node_time(self.graph.node(incident), INCIDENTS)
            if a is None or b is None:
                return True
            return a[0] <= b[1] if causal else a[1] >= b[0]

        if self._has(effect, INCIDENTS):
            if events and not any(fits(event, effect) for event in events):
                order = "after" if causal else "before"
                return Verdict.CONTRADICTED, f"{' and '.join(events)} was merged {order} {effect}"
            states = self._linked(effect, CLAIM[relation.time], change)
            if self._linked(effect, OPPOSITE[relation.time], change) and not states:
                return Verdict.UNSUPPORTED, f"the prompt links {effect} to {change} as the opposite"
            incidents = [effect]
        else:
            states = False
            edges = self.graph.edges_at(effect)
            incidents = [
                e.src_id for e in edges if self._has(e.src_id, INCIDENTS) and e.src_id != effect
            ]
        # The packer applied the rule to a causal prompt, with the times of the whole store. In any
        # other prompt, something has to show that a change came first.
        if causal and not self.causal and not states and incidents:
            known = [(i, PRS) for i in events or self._changes(change)]
            if not events and self._has(change, CONFIGS):
                known.append((change, CONFIGS))
            if known and not any(fits(i, inc, props) for i, props in known for inc in incidents):
                return (
                    Verdict.UNDETERMINED,
                    f"no change in the prompt is before {', '.join(incidents)}",
                )
        return None

    # Values and dates

    def _values(
        self,
        sentence: str,
        claims: Sequence[Claim],
        names: _Names,
        cited: set[str],
        paths: Iterable[tuple[str, ...]],
    ) -> _Values:
        result = _Values()
        text = blank(sentence, names.spans)
        text = self._check_days(text, cited, result)
        if result.wrong:
            return result
        for m in _STATUS_CODE.finditer(text):
            if _STATES.search(text[: m.start()]):
                continue
            everything = [
                q
                for n in self.graph.nodes
                for k, v in n.props.items()
                for q in property_quantities(k, v)
            ]
            if not any(q.kind is None and q.number == int(m[1]) for q in everything):
                result.unknown = f"{m[0]} is not in the prompt"
            text = blank(text, [m.span()])

        on_path = {i for path in paths for i in path} | cited
        edges = [e for e in self.graph.edges if {e.src_id, e.dst_id} <= on_path]
        facts = [
            q
            for props in [
                *(self.graph.node(i).props for i in sorted(cited)),
                *(e.props for e in edges),
            ]
            for k, v in props.items()
            if k != "id"
            for q in property_quantities(k, v)
        ]
        for claim in claims:
            result.wrong = result.wrong or self._wrong_way(claim)
        quantities = find_quantities(text)
        for q in quantities:
            if result.wrong:
                break
            self._check_quantity(q, text, claims, cited, facts, result)
        result.rest = blank(text, [(q.start, q.end) for q in quantities])
        return result

    def _check_days(self, text: str, cited: set[str], result: _Values) -> str:
        """Compare dates and clock times with the cited nodes. Return the text without them."""
        times = {
            (i, key): parse_time(node.props[key], i, key)
            for i in sorted(cited)
            for node in [self.graph.node(i)]
            for key in sorted(set(ALL_TIMES.values()))
            if node.props.get(key) is not None
        }
        for day in find_days(text):
            words = re.findall(r"\w+", text[: day.start].lower())
            event = next(
                (self.verbs.events[w] for w in reversed(words) if w in self.verbs.events), None
            )
            against = [t for (_, key), t in times.items() if event in (None, key)]
            if any(day.same(t) for t in against):
                result.matched += 1
                result.stated = result.stated or event is not None
            elif against:
                result.wrong = f"{day.text} does not match the cited {event or 'times'}"
            else:
                result.unknown = f"no cited time to compare with {day.text}"
            text = blank(text, [(day.start, day.end)])
        for m in _CLOCK.finditer(text):
            if not any(t[0].strftime("%H:%M") == m[1].zfill(5) for t in times.values()):
                result.unknown = f"{m[0]} is not a cited time"
            text = blank(text, [m.span()])
        return text

    def _diffs(self, claim: Claim) -> list[tuple[Quantity, Quantity]]:
        """Return (old, new) for the changes that a claim states, read from "3600s -> 60s"."""
        found = []
        if claim.relation.name != "change":
            return found
        for start, end in claim.pairs:
            for edge in self.graph.edges_at(start):
                if edge.key == (start, CHANGED_BY, end):
                    sides = [
                        find_quantities(x) for x in _DIFF.split(str(edge.props.get("diff", "")))
                    ]
                    if len(sides) == 2 and all(len(side) == 1 for side in sides):
                        found.append((sides[0][0], sides[1][0]))
        return found

    def _wrong_way(self, claim: Claim) -> str | None:
        """Report "raised" for a value that went down, or the reverse."""
        diffs = [(a, b) for a, b in self._diffs(claim) if a.kind == b.kind]
        for verbs, agrees in (
            (self.verbs.up, lambda a, b: b.size > a.size),
            (self.verbs.down, lambda a, b: b.size < a.size),
        ):
            if claim.verb in verbs and diffs and not any(agrees(a, b) for a, b in diffs):
                return f"{claim.verb}, but the change was {diffs[0][0].text} to {diffs[0][1].text}"
        return None

    def _check_quantity(
        self,
        q: Quantity,
        text: str,
        claims: Sequence[Claim],
        cited: set[str],
        facts: Sequence[Quantity],
        result: _Values,
    ) -> None:
        before, after = text[: q.start], text[q.end :]

        def compare(known: Sequence[Quantity], what: str) -> None:
            if any(q.same(k) for k in known):
                result.matched += 1
            else:
                result.wrong = f"{q.text} is not {what} ({', '.join(k.text for k in known)})"

        # "from V" and "to V" are the two sides of the change that the last verb states.
        claim = next((c for c in reversed(claims) if c.at < q.start), None)
        diffs = self._diffs(claim) if claim else []
        if diffs and _OLD.search(before):
            return compare([old for old, _ in diffs], "the old value")
        if diffs and _NEW.search(before):
            return compare([new for _, new in diffs], "the new value")
        # "X is V" is about the value now, not an earlier one.
        current = [
            k
            for i in sorted(cited)
            for k in property_quantities("value", self.graph.node(i).props.get("value"))
        ]
        if current and _NOW.search(before):
            result.stated = True
            return compare(current, "the current value")
        # "tier 2" names the property.
        key = re.search(r"(\w+)\s+(?:is\s+|of\s+|=\s+)?$", before)
        named = (
            [
                k
                for i in sorted(cited)
                for k in property_quantities(key[1], self.graph.node(i).props.get(key[1].lower()))
            ]
            if key
            else []
        )
        if named:
            result.stated = True
            return compare(named, f"the {key[1]}")
        if _INEXACT.search(before) or _RELATIVE.search(after):
            result.unknown = f"{q.text} cannot be compared"
        elif any(q.same(k) for k in facts):
            result.matched += 1
        elif (q.kind and any(k.kind == q.kind for k in facts)) or (
            not q.kind and _STATES.search(before) and any(k.kind for k in facts)
        ):
            result.wrong = f"{q.text} does not match the cited facts"
        else:
            result.unknown = f"{q.text} is not in the cited facts"
        return None

    def _only_states(self, rest: str, nodes: Mapping[str, str]) -> bool:
        """Return True if a sentence says nothing besides one node's value or date."""
        (node_id,) = nodes.values()
        node = self.graph.node(node_id)
        own = {*node.props, *self.verbs.events, *(x.lower() for x in node.labels)}
        return set(re.findall(r"\w+", rest.lower())) <= own | _FILLER

    # Supersession

    def _stale(self, sentence: str, claims: Sequence[Claim], cited: set[str]) -> str | None:
        """Report a superseded node that the sentence presents as current."""
        replaced = {end for c in claims if c.relation.name == "supersession" for _, end in c.pairs}
        rules = {start for c in claims if c.relation.name == "policy" for start, _ in c.pairs}
        for node_id in sorted((self.superseded & cited) - replaced):
            implied = _OBLIGES.search(sentence) or node_id in rules
            if _CURRENT.search(sentence) or (implied and not _HISTORY.search(sentence)):
                return f"{node_id} is superseded"
        return None


def verify(answer: str, compilation: Mapping[str, Any]) -> Report:
    """Check an answer against a compilation (see Compilation.to_json)."""
    with Verifier(compilation) as verifier:
        return verifier.verify(answer)
