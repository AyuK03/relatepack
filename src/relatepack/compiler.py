"""Compile a question into a cited prompt from a Relate store.

Classify the question, resolve its anchors, find the bridges between them, read the graph around
them, and pack it. Relate does every lookup and path search; Python applies the part of the time
rule that one Cypher pattern cannot express, and packs the result.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from itertools import combinations
from typing import Any, Protocol

import relate

from relatepack.cypher import read_graph, to_edge, type_filter
from relatepack.graph import Edge, Subgraph
from relatepack.intent import (
    Intent,
    IntentRules,
    Profile,
    Query,
    TimeRule,
    classify,
    default_profile,
)
from relatepack.packer import (
    MAX_HOPS,
    Bridges,
    PackResult,
    Path,
    Status,
    pack,
    prevention_points,
    shortest_bridge,
)
from relatepack.render import make_aliases
from relatepack.time_order import CHANGED_BY, CLAIM, CONFIGS, INCIDENTS, PRS, PathRule

FORMAT = 1  # version of the compilation JSON
MAX_ANCHORS = 3
TOP_HITS = 5  # search hits shown in the prompt when search found the anchors (D-060)
NEAR_HOPS = 2  # candidate graph around each anchor
CANDIDATE_LIMIT = 200  # nodes per expansion, nearest first
NO_LIMIT = 2**53
PHRASE_WORDS = 5  # longest entity name looked up, in words

_WORD = re.compile(r"\w(?:[\w./:#-]*\w)?")
TEXT_FIELDS = ("name", "title", "summary", "key")  # what the full-text index covers
TEXT_HITS = 5  # full-text results compared
TEXT_WORDS = 2  # words a full-text match must share with the question
TEXT_LEAD = 1.5  # how far the best score must be ahead of the next
# Words written like a name: with a digit, "_", "." or "/" ("session-cache-v2", "pr-999", "jwt_ttl").
# Plain numbers, plurals such as "504s" and hyphenated words such as "full-text" are ordinary words.
_NAME_LIKE = re.compile(r"(?=[\w./-]*(?:\d|_|\w[./]\w))(?!\d+s?\b)\w[\w./-]*\w", re.IGNORECASE)
STOP_WORDS = frozenset(
    [
        "a",
        "about",
        "after",
        "again",
        "all",
        "also",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "done",
        "during",
        "each",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "more",
        "most",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "over",
        "so",
        "some",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "under",
        "until",
        "up",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    ]
)


@dataclass
class Stats:
    """What the compiler did. No timings, so the same question gives the same file."""

    store_nodes: int = 0
    candidate_nodes: int = 0
    candidate_edges: int = 0
    anchor_pairs: int = 0
    relate_bridges: int = 0  # bridges found by Relate's SHORTEST
    python_fallbacks: int = 0  # pairs where Relate's shortest paths were all invalid
    truncated_expansions: int = 0  # expansions that reached CANDIDATE_LIMIT
    default_profile: bool = False  # the store shares no relationship type with the profile


@dataclass(frozen=True)
class AnchorMatch:
    """How an anchor was found: by "id", "name" (or key), "full_text" with the shared words, or
    "hybrid" search (D-050)."""

    id: str
    by: str
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class Compilation:
    question: str
    result: PackResult
    stats: Stats
    warnings: tuple[str, ...] = ()
    matches: tuple[AnchorMatch, ...] = ()
    # P12.4: for a causal question, the links whose removal leaves no valid route from the cause
    # to the incident; empty means another route remains. None when not computed.
    prevention: dict[str, Any] | None = None

    def to_json(self) -> dict[str, Any]:
        """Return everything the verifier needs, so an answer can be checked without the store."""
        r = self.result

        def edge(e: Edge, part: str) -> dict[str, Any]:
            return {
                "src": e.src_id,
                "rel": e.rel_type,
                "dst": e.dst_id,
                "props": dict(e.props),
                "part": part,
            }

        return {
            "format": FORMAT,
            "question": self.question,
            "status": str(r.status),
            "intent": str(r.query.intent),
            "as_of": r.as_of,
            "target": r.query.target,
            "anchors": list(r.anchors),
            "anchor_matches": [{**asdict(m), "words": list(m.words)} for m in self.matches],
            "sha256": r.sha256,
            "budget": r.budget,
            "used": r.used,
            "ir": r.text,
            "aliases": dict(r.citations),
            "nodes": [
                {"id": n.id, "labels": list(n.labels), "props": dict(n.props)}
                for n in r.graph.nodes
            ],
            "edges": [edge(e, "proof") for e in r.proof_edges]
            + [edge(e, "fill") for e in r.fill_edges],
            "candidates": [
                {"id": p.end, "path": [list(e.key) for e in p.edges]} for p in r.candidates
            ],
            "gaps": [
                {"start": g.start, "end": g.end, "target": g.target, "reason": str(g.reason)}
                for g in (r.gaps.gaps if r.gaps else ())
            ],
            "time_unknown": list(r.time_unknown),
            "warnings": list(self.warnings),
            "prevention": self.prevention,
            "stats": asdict(self.stats),
        }


def resolve_query(
    db: relate.Connection, question: str, profile: Profile
) -> tuple[Query, tuple[str, ...]]:
    """Classify the question. A target label that the store does not have is dropped."""
    query = classify(question, profile)
    labels = {row["label"] for row in db.execute("CALL db.labels()").fetchall()}
    if query.target is None or query.target in labels:
        return query, ()
    return Query(query.intent), (f"the store has no {query.target} nodes; target ignored",)


def _phrases(question: str) -> dict[tuple[int, int], str]:
    """Return every run of up to PHRASE_WORDS words that only spaces separate, by position."""
    words = list(_WORD.finditer(question))
    phrases = {}
    for i, first in enumerate(words):
        run: list[re.Match[str]] = []
        for word in words[i : i + PHRASE_WORDS]:
            if run and question[run[-1].end() : word.start()].strip():
                break
            run.append(word)
            phrases[first.start(), word.end()] = " ".join(w[0] for w in run)
    return phrases


def resolve_anchors(
    db: relate.Connection, question: str, profile: Profile | None = None
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the ids of the anchors, sorted, and any warnings (see match_anchors)."""
    matches, warnings = match_anchors(db, question, profile)
    return tuple(sorted(m.id for m in matches)), warnings


class AnchorSearch(Protocol):
    """A ranked search over the store's nodes, such as relatepack.search.HybridSearch."""

    def top(self, question: str, k: int) -> list[dict[str, Any]]: ...


def match_anchors(
    db: relate.Connection,
    question: str,
    profile: Profile | None = None,
    search: AnchorSearch | None = None,
) -> tuple[tuple[AnchorMatch, ...], tuple[str, ...]]:
    """Find up to MAX_ANCHORS entities in the question. Return how each was found, and warnings.

    1. Exact: an id, in the case written or in lower or upper case, where "PR 412" also reads as
       "pr-412"; or else a name or key, in any case. The longest match at a position wins, so
       "session-cache-v2" is never taken for "session-cache".
    2. Full text, over the words that no exact match used: one more anchor, but only if it shares at
       least TEXT_WORDS words with the question and its score is TEXT_LEAD times the next one. A weak
       or tied result is reported in a warning, never guessed. Words of the profile's own phrases,
       such as "caused", describe the question, not an entity, and are left out.
    3. With a search (D-050, D-052): when no exact match is found, the best MAX_ANCHORS hits of
       Relate's hybrid search over the dataset's chunk index are the anchors instead of step 2, and
       a warning says so.
    """
    phrases = _phrases(question)

    def id_forms(phrase: str) -> list[str]:
        forms = [phrase, phrase.replace(" ", "-")]
        return list(dict.fromkeys(f for x in forms for f in (x, x.lower(), x.upper())))

    rows = db.execute(
        "UNWIND $ids AS id MATCH (n:Entity {id: id}) RETURN n.id AS id ORDER BY id",
        {"ids": sorted({form for p in phrases.values() for form in id_forms(p)})},
    ).fetchall()
    ids = {row["id"] for row in rows}
    rows = db.execute(
        "MATCH (n:Entity) WHERE toLower(n.name) IN $names OR toLower(n.key) IN $names "
        "RETURN n.id AS id, toLower(n.name) AS name, toLower(n.key) AS key ORDER BY id",
        {"names": sorted({p.lower() for p in phrases.values()})},
    ).fetchall()
    names: dict[str, list[str]] = {}
    for row in rows:
        for name in {row["name"], row["key"]} - {None}:
            names.setdefault(name, []).append(row["id"])

    warnings: list[str] = []
    taken: list[tuple[int, int, str]] = []
    for (start, end), phrase in sorted(phrases.items(), key=lambda x: (x[0][0] - x[0][1], x[0])):
        if any(start < e and s < end for s, e, *_ in taken):
            continue
        if re.fullmatch(r"[a-z]+", phrase):
            continue  # one ordinary word, such as "command", is not taken as a name (D-034)
        found = [form for form in id_forms(phrase) if form in ids] or names.get(phrase.lower(), [])
        if found:
            how = "id" if found[0] in ids else "name"
            taken.append((start, end, found[0], how))
            if len(found) > 1:
                warnings.append(f"{phrase!r} matches {', '.join(found)}; used {found[0]}")
    found_in_order = {node_id: how for *_, node_id, how in sorted(taken)}
    matches = [AnchorMatch(node_id, how) for node_id, how in found_in_order.items()]
    if len(matches) > MAX_ANCHORS:
        dropped = ", ".join(m.id for m in matches[MAX_ANCHORS:])
        warnings.append(f"more than {MAX_ANCHORS} entities in the question; ignored {dropped}")
        matches = matches[:MAX_ANCHORS]
    if not matches and search is not None:
        hits = search.top(question, MAX_ANCHORS)
        if hits:
            matches = [AnchorMatch(str(hit["id"]), "hybrid") for hit in hits]
            found = ", ".join(m.id for m in matches)
            warnings.append(f"{found} found by hybrid search, not by name")
            return tuple(matches), tuple(warnings)
    if len(matches) < MAX_ANCHORS:
        rest = question
        for start, end, *_ in taken:
            rest = rest[:start] + " " * (end - start) + rest[end:]
        # A name that is not in the store is not looked for by its parts: "session-cache-v2" must
        # never become session-cache.
        unknown = [m for m in _NAME_LIKE.finditer(rest) if m[0].lower() not in STOP_WORDS]
        for m in unknown:
            rest = rest[: m.start()] + " " * len(m[0]) + rest[m.end() :]
        if unknown:
            names = ", ".join(dict.fromkeys(m[0] for m in unknown))
            warnings.append(f"not found in the store: {names}")
        text, notes = match_text(db, rest, profile, {m.id for m in matches}, quiet=bool(matches))
        matches += [text] if text else []
        warnings += notes
    if not matches and not warnings:
        warnings.append("no entity in the question was found; name one by its id or name")
    return tuple(matches), tuple(warnings)


def _words(text: str) -> list[str]:
    """Lower-case words; a plural "s" is dropped, so "504s" and "504" are the same word."""
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]


def text_index(db: relate.Connection) -> str | None:
    """Return the name of a full-text index on :Entity, or None."""
    rows = db.execute(
        "SHOW INDEXES YIELD name, type, labelsOrTypes RETURN name, type, labelsOrTypes ORDER BY name"
    ).fetchall()
    for row in rows:
        on_entity = row["type"] == "FULLTEXT" and "Entity" in (row["labelsOrTypes"] or ())
        if on_entity and re.fullmatch(r"\w+", row["name"]):
            return row["name"]
    return None


def match_text(
    db: relate.Connection,
    text: str,
    profile: Profile | None = None,
    exclude: set[str] | frozenset[str] = frozenset(),
    *,
    quiet: bool = False,
) -> tuple[AnchorMatch | None, tuple[str, ...]]:
    """Find one entity that the text describes, with Relate's full-text index (see match_anchors).

    Return the match and warnings. With quiet, a weak result gives no warning, because other
    anchors were found.
    """
    profile = profile or default_profile()
    phrase_words = {
        w
        for rules in profile.intents.values()
        for phrase in (*rules.phrases, *rules.weak_phrases)
        for w in _words(phrase)
    } | {w for phrases in profile.targets.values() for phrase in phrases for w in _words(phrase)}
    words = [w for w in dict.fromkeys(_words(text)) if w not in STOP_WORDS | phrase_words]
    if len(words) < TEXT_WORDS:
        return None, ()
    index = text_index(db)
    if index is None:
        note = "the store has no full-text index on :Entity, so only exact names were matched"
        return None, (() if quiet else (note,))
    fields = ", ".join(f"n.{f} AS {f}" for f in TEXT_FIELDS)
    rows = db.execute(
        f"MATCH (n:Entity) SEARCH n IN (FULLTEXT INDEX {index} FOR $text LIMIT $k) SCORE AS score "
        f"RETURN n.id AS id, score, {fields} ORDER BY score DESC, id",
        {"text": " ".join(words), "k": TEXT_HITS + len(exclude)},
    ).fetchall()
    hits = [row for row in rows if row["id"] not in exclude]
    if not hits:
        return None, ()

    def shared(row: Any) -> tuple[str, ...]:
        own = set(_words(" ".join(str(row[f]) for f in TEXT_FIELDS if row[f] is not None)))
        return tuple(w for w in words if w in own)

    best = hits[0]
    clear = len(hits) == 1 or best["score"] >= TEXT_LEAD * hits[1]["score"]
    if clear and len(shared(best)) >= TEXT_WORDS:
        return AnchorMatch(best["id"], "full_text", shared(best)), (
            f"{best['id']} was found by its text ({', '.join(shared(best))}), not by its name",
        )
    if quiet and len(shared(best)) < TEXT_WORDS:
        return None, ()
    names = ", ".join(row["id"] for row in hits[:3])
    why = "several match about equally" if not clear else "the best match shares too few words"
    return None, (f"no clear entity in the question ({why}): {names}; name one exactly",)


def read_timeline(db: relate.Connection) -> Subgraph:
    """Return the incidents, PRs and configs of the whole store, and the edges that date them.

    The time rule needs every PR that changed a config, even one outside the candidate graph.
    """
    labels = sorted({*INCIDENTS, *PRS, *CONFIGS})
    rows = db.execute(
        "MATCH (n:Entity) WHERE any(label IN labels(n) WHERE label IN $labels) "
        "RETURN n.id AS id ORDER BY id",
        {"labels": labels},
    ).fetchall()
    graph = read_graph(db, [row["id"] for row in rows])
    used = {CHANGED_BY, *CLAIM.values()}
    return Subgraph(graph.nodes, (e for e in graph.edges if e.rel_type in used))


def expand(
    db: relate.Connection,
    anchor: str,
    hops: int,
    types: frozenset[str] | None = None,
    *,
    limit: int = NO_LIMIT,
) -> dict[str, int]:
    """Return the nodes within some hops of the anchor, nearest first, and their distances.

    One query per hop, from the nodes found so far (D-034). A quantified pattern such as
    -[r]-{1,4} lists every path instead of every node, which took minutes around a hub in D2.
    Nodes are ordered by distance, then id, so the limit always keeps the same ones.
    """
    found = {anchor: 0}
    frontier = [anchor]
    if types is not None and not types:
        return found
    for hop in range(1, hops + 1):
        if not frontier or len(found) - 1 >= limit:
            break
        rows = db.execute(
            f"MATCH (u:Entity)-[r{type_filter(types)}]-(n:Entity) "
            "WHERE u.id IN $frontier AND NOT n.id IN $found "
            "RETURN DISTINCT n.id AS id ORDER BY id LIMIT $limit",
            {"frontier": frontier, "found": sorted(found), "limit": limit - (len(found) - 1)},
        ).fetchall()
        frontier = [row["id"] for row in rows]
        found.update(dict.fromkeys(frontier, hop))
    return found


@dataclass(frozen=True)
class BridgeSearch:
    """Finds the shortest valid path between two anchors inside Relate.

    With an incident anchor the time limit of a path is fixed, so the rule becomes a list of nodes
    and edges that no path may use, and ALL SHORTEST searches around them. Without one, the limit
    depends on the incidents each path meets, so the paths are checked afterwards.

    The search may only enter nodes within 2 hops of either end: that holds every path of at most
    4 hops, and keeps the search fast around hubs (D-034).
    """

    db: relate.Connection
    rule: PathRule
    types: frozenset[str] | None  # the rule's types that the store has
    timeline: Subgraph

    def shortest(self, a: str, b: str) -> tuple[Path | None, bool]:
        """Return the path, and whether Relate settled the answer (None then means no path)."""
        start, end = sorted((a, b))
        state = self.rule.begin(start, end)
        first = self.rule.extend(state, start)
        if first is None or (self.types is not None and not self.types):
            return None, True
        blocked = []
        if not state.on_path:
            if not self.rule.ends_ok(start, end, first):
                return None, True
            blocked = [i for i in sorted(self.rule.changes) if self.rule.extend(state, i) is None]
        blocked_edges = [list(e.key) for e in self.timeline.edges if not self.rule.edge_ok(e)]
        # A condition on the link inside the pattern makes ALL SHORTEST slow on large graphs even
        # when its list is empty (L-026), so it is only written when some link is blocked.
        link_rule = (
            " WHERE NOT [startNode(r).id, type(r), endNode(r).id] IN $blocked_edges"
            if blocked_edges
            else ""
        )
        node_rule = " AND NOT y.id IN $blocked" if blocked else ""
        rows = self.db.execute(
            "MATCH p = ALL SHORTEST (a:Entity {id: $start})"
            f"((x)-[r{type_filter(self.types)}]-(y:Entity WHERE y.id IN $near{node_rule})"
            f"{link_rule}){{1,{MAX_HOPS:d}}}(b:Entity {{id: $end}}) "
            "RETURN [r IN relationships(p) | {src: startNode(r).id, rel: type(r), "
            "dst: endNode(r).id, props: properties(r)}] AS edges ORDER BY length(p)",
            {
                "start": start,
                "end": end,
                "near": sorted(self.near(start, end)),
                "blocked": blocked,
                "blocked_edges": blocked_edges,
            },
        ).fetchall()
        paths = [tuple(map(to_edge, row["edges"])) for row in rows]
        valid = [edges for edges in paths if self.rule.allows(start, end, edges)]
        best = min(valid, key=lambda es: (len(es), [e.sort_key for e in es]), default=None)
        # Every shortest path came back, so the tie-break saw them all. If none of them is valid,
        # a longer valid one may still exist, and only the Python search can find it.
        if paths and best is None:
            return None, False
        return (None if best is None else Path(start, end, best)), True

    def near(self, a: str, b: str) -> set[str]:
        """Every node on a path of at most 4 hops between a and b is within 2 hops of one end."""
        half = (MAX_HOPS + 1) // 2
        return {i for end in (a, b) for i in expand(self.db, end, half, self.types)}

    def fallback(self, a: str, b: str) -> Path | None:
        """Search in Python, over the same nodes."""
        return shortest_bridge(read_graph(self.db, self.near(a, b)), a, b, rule=self.rule)

    def all_pairs(self, anchors: Iterable[str], stats: Stats) -> Bridges:
        paths, missing = [], []
        for pair in combinations(sorted(set(anchors)), 2):
            stats.anchor_pairs += 1
            path, settled = self.shortest(*pair)
            if not settled:
                stats.python_fallbacks += 1
                path = self.fallback(*pair)
            elif path:
                stats.relate_bridges += 1
            if path:
                paths.append(path)
            else:
                missing.append(pair)
        return Bridges(tuple(paths), tuple(missing))


def profile_for_store(db: relate.Connection, profile: Profile) -> tuple[Profile, bool]:
    """Return the profile, or a generic one if the store has none of its relationship types.

    The generic profile treats every question as a lookup over all relationship types, with no time
    rule, and its targets are the store's own labels: "which page" asks for a node labelled Page.
    """
    named = {t for rules in profile.intents.values() for t in rules.edge_types or ()}
    rows = db.execute("CALL db.relationshipTypes()").fetchall()
    if not named or named & {row["relationshipType"] for row in rows}:
        return profile, False
    labels = [row["label"] for row in db.execute("CALL db.labels()").fetchall()]
    targets = {}
    for label in sorted(set(labels) - {"Entity"}):
        noun = " ".join(re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", label)).lower() or label
        targets[label] = tuple(f"{q} {n}" for q in ("which", "what") for n in (noun, noun + "s"))
    lookup = IntentRules(TimeRule.NONE, None)
    return Profile({intent: lookup for intent in Intent}, targets), True


def store_aliases(db: relate.Connection) -> Mapping[str, str]:
    """Return an alias for every node in the store, so a citation means the same in every prompt."""
    rows = db.execute("MATCH (n:Entity) RETURN n.id AS id ORDER BY id").fetchall()
    return make_aliases(row["id"] for row in rows)


def compile_question(
    db: relate.Connection,
    question: str,
    *,
    max_tokens: int,
    profile: Profile | None = None,
    search: AnchorSearch | None = None,
) -> Compilation:
    """Compile a question into a prompt of at most max_tokens (see pack() for the exceptions).

    Raises ValueError if the store has no :Entity nodes.
    """
    stats = Stats()
    if profile is None:
        profile, stats.default_profile = profile_for_store(db, default_profile())
    aliases = store_aliases(db)
    if not aliases:
        raise ValueError("the store has no :Entity nodes with an id")
    stats.store_nodes = len(aliases)
    query, found_warnings = resolve_query(db, question, profile)
    matches, notes = match_anchors(db, question, profile, search)
    found_warnings += notes
    if stats.default_profile:
        found_warnings += (
            "the store has none of the profile's relationship types: generic profile",
        )
    base = stats

    def build(matches: tuple[AnchorMatch, ...], warnings: tuple[str, ...]) -> Compilation:
        stats = replace(base)
        anchors = tuple(sorted(m.id for m in matches))
        rules = profile.intents[query.intent]
        rows = db.execute("CALL db.relationshipTypes()").fetchall()
        in_store = frozenset(row["relationshipType"] for row in rows)
        types = None if rules.edge_types is None else rules.edge_types & in_store
        target = query.target if len(anchors) == 1 else None
        timeline = Subgraph() if rules.time_rule is TimeRule.NONE else read_timeline(db)
        rule = PathRule.build(
            timeline,
            anchors,
            rules.time_rule,
            edge_types=rules.edge_types,
            target=target,
            follow=rules.follow,
            against=rules.against,
        )
        bridges = BridgeSearch(db, rule, types, timeline).all_pairs(anchors, stats)

        ids = {*anchors, *(i for path in bridges.paths for i in path.node_ids), *hits}
        # Candidates can be 4 hops away, and so can the nodes that explain a missing bridge.
        far = bool(target or bridges.missing)
        for anchor in anchors:
            scopes = [(NEAR_HOPS, None), *([(MAX_HOPS, types)] if far else [])]
            for hops, allowed in scopes:
                found = expand(db, anchor, hops, allowed, limit=CANDIDATE_LIMIT)
                stats.truncated_expansions += len(found.keys() - {anchor}) >= CANDIDATE_LIMIT
                ids.update(found)
        if stats.truncated_expansions:
            warnings += (f"candidate graph limited to the nearest {CANDIDATE_LIMIT} nodes",)
        if stats.python_fallbacks:
            # Never silent: the count is also in stats, which every result file records.
            warnings += (
                (
                    f"{stats.python_fallbacks} bridge(s) searched in Python: every shortest path "
                    "Relate returned broke the time rule or the causal direction"
                ),
            )
        graph = read_graph(db, ids)
        stats.candidate_nodes, stats.candidate_edges = len(graph.nodes), len(graph.edges)

        result = pack(
            graph,
            anchors,
            max_tokens=max_tokens,
            query=query,
            profile=profile,
            aliases=aliases,
            rule=rule,
            bridges=bridges,
            # D-052: without a time rule there is nothing a loose pack could break, so anchors that do
            # not connect get the facts nearest them instead of an early abstention.
            fallback=rules.time_rule is TimeRule.NONE,
            include=hits,
        )
        if result.status is Status.UNCONNECTED:
            warnings += ("the anchors do not connect: the prompt holds the facts nearest each one",)
        prevention = None
        if query.intent is Intent.CAUSAL and result.status is Status.GROUNDED:
            effect = next(iter(sorted(rule.incident_anchors & set(anchors))), None)
            if result.candidates:
                cause = result.candidates[0].end
            else:
                cause = next((a for a in anchors if a != effect), None)
            if effect and cause:
                links = prevention_points(graph, cause, effect, rule=rule)
                prevention = {
                    "cause": cause,
                    "effect": effect,
                    "links": None if links is None else [list(e.key) for e in links],
                }
        return Compilation(question, result, stats, warnings + result.warnings, matches, prevention)

    # D-060: when search found the anchors, its top hits also go into the prompt as nodes.
    guessed = bool(matches) and all(m.by == "hybrid" for m in matches)
    hits = tuple(str(h["id"]) for h in search.top(question, TOP_HITS)) if guessed else ()
    compilation = build(matches, found_warnings)
    # D-053: anchors that search guessed do not get the budget-floor exemption of a named entity.
    # While the proof joining them is over budget, the lowest-ranked guess is dropped.
    while (
        len(matches) > 1
        and all(m.by == "hybrid" for m in matches)
        and compilation.result.used > max_tokens
    ):
        dropped, matches = matches[-1], matches[:-1]
        note = f"dropped search anchor {dropped.id}: the proof joining it was over the budget"
        found_warnings += (note,)
        compilation = build(matches, found_warnings)
    return compilation
