"""Compile a question into a cited prompt from a Relate store.

Classify the question, resolve its anchors, find the bridges between them, read the graph around
them, and pack it. Relate does every lookup and path search; Python applies the part of the time
rule that one Cypher pattern cannot express, and packs the result.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from itertools import combinations
from typing import Any

import relate

from relatepack.cypher import read_graph, to_edge, type_filter
from relatepack.graph import Edge, Subgraph
from relatepack.intent import Profile, Query, TimeRule, classify, default_profile
from relatepack.packer import MAX_HOPS, Bridges, PackResult, Path, pack, shortest_bridge
from relatepack.render import make_aliases
from relatepack.time_order import CHANGED_BY, CLAIM, CONFIGS, INCIDENTS, PRS, PathRule

FORMAT = 1  # version of the compilation JSON
MAX_ANCHORS = 3
NEAR_HOPS = 2  # candidate graph around each anchor
CANDIDATE_LIMIT = 200  # nodes per expansion, nearest first
NO_LIMIT = 2**53
SHORTEST_K = 32  # paths Relate returns per anchor pair
PHRASE_WORDS = 5  # longest entity name looked up, in words

_WORD = re.compile(r"\w(?:[\w./:#-]*\w)?")


@dataclass
class Stats:
    """What the compiler did. No timings, so the same question gives the same file."""

    store_nodes: int = 0
    candidate_nodes: int = 0
    candidate_edges: int = 0
    anchor_pairs: int = 0
    relate_bridges: int = 0  # bridges found by Relate's SHORTEST
    python_fallbacks: int = 0  # pairs where Relate's k paths did not settle the answer
    truncated_expansions: int = 0  # expansions that reached CANDIDATE_LIMIT


@dataclass(frozen=True)
class Compilation:
    question: str
    result: PackResult
    stats: Stats
    warnings: tuple[str, ...] = ()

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
            "target": r.query.target,
            "anchors": list(r.anchors),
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
    db: relate.Connection, question: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Find up to MAX_ANCHORS entities named in the question. Return their ids and any warnings.

    Matches are exact: an id, in the case written or in lower or upper case, where "PR 412" also
    reads as "pr-412"; or else a name or key, in any case. The longest match at a position wins, so
    "session-cache-v2" is never taken for "session-cache".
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
        if any(start < e and s < end for s, e, _ in taken):
            continue
        found = [form for form in id_forms(phrase) if form in ids] or names.get(phrase.lower(), [])
        if found:
            taken.append((start, end, found[0]))
            if len(found) > 1:
                warnings.append(f"{phrase!r} matches {', '.join(found)}; used {found[0]}")
    anchors = list(dict.fromkeys(node_id for _, _, node_id in sorted(taken)))
    if len(anchors) > MAX_ANCHORS:
        dropped = ", ".join(anchors[MAX_ANCHORS:])
        warnings.append(f"more than {MAX_ANCHORS} entities in the question; ignored {dropped}")
    return tuple(sorted(anchors[:MAX_ANCHORS])), tuple(warnings)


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
    """Return the nodes within some hops of the anchor, nearest first, and their distances."""
    if types is not None and not types:
        return {anchor: 0}
    rows = db.execute(
        f"MATCH (s:Entity {{id: $anchor}})-[r{type_filter(types)}]-{{1,{hops:d}}}(n:Entity) "
        "RETURN n.id AS id, min(size(r)) AS hops ORDER BY hops, id LIMIT $limit",
        {"anchor": anchor, "limit": limit},
    ).fetchall()
    return {**{row["id"]: row["hops"] for row in rows}, anchor: 0}


@dataclass(frozen=True)
class BridgeSearch:
    """Finds the shortest valid path between two anchors inside Relate.

    With an incident anchor the time limit of a path is fixed, so the rule becomes a list of nodes
    and edges that no path may use, and SHORTEST searches around them. Without one, the limit
    depends on the incidents each path meets, so the paths are checked afterwards.
    """

    db: relate.Connection
    rule: PathRule
    types: frozenset[str] | None  # the rule's types that the store has
    timeline: Subgraph
    k: int = SHORTEST_K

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
        rows = self.db.execute(
            f"MATCH p = SHORTEST {self.k:d} (a:Entity {{id: $start}})"
            f"((x)-[r{type_filter(self.types)}]-(y:Entity WHERE NOT y.id IN $blocked) "
            "WHERE NOT [startNode(r).id, type(r), endNode(r).id] IN $blocked_edges)"
            f"{{1,{MAX_HOPS:d}}}(b:Entity {{id: $end}}) "
            "RETURN [r IN relationships(p) | {src: startNode(r).id, rel: type(r), "
            "dst: endNode(r).id, props: properties(r)}] AS edges ORDER BY length(p)",
            {
                "start": start,
                "end": end,
                "blocked": blocked,
                "blocked_edges": [
                    list(e.key) for e in self.timeline.edges if not self.rule.edge_ok(e)
                ],
            },
        ).fetchall()
        paths = [tuple(map(to_edge, row["edges"])) for row in rows]
        valid = [edges for edges in paths if self.rule.allows(start, end, edges)]
        best = min(valid, key=lambda es: (len(es), [e.sort_key for e in es]), default=None)
        # With k paths there may be more. The best is certain only if a longer one was also
        # returned: then every path of its length was, and the tie-break saw them all.
        complete = len(paths) < self.k or (best is not None and max(map(len, paths)) > len(best))
        if not complete:
            return None, False
        return (None if best is None else Path(start, end, best)), True

    def fallback(self, a: str, b: str) -> Path | None:
        """Search in Python. Every node on a path of at most 4 hops is within 2 of one end."""
        half = (MAX_HOPS + 1) // 2
        ids = {i for end in (a, b) for i in expand(self.db, end, half, self.types)}
        return shortest_bridge(read_graph(self.db, ids), a, b, rule=self.rule)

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
    shortest_k: int = SHORTEST_K,
) -> Compilation:
    """Compile a question into a prompt of at most max_tokens (see pack() for the exceptions).

    Raises ValueError if the store has no :Entity nodes.
    """
    profile, stats = profile or default_profile(), Stats()
    aliases = store_aliases(db)
    if not aliases:
        raise ValueError("the store has no :Entity nodes with an id")
    stats.store_nodes = len(aliases)
    query, warnings = resolve_query(db, question, profile)
    anchors, notes = resolve_anchors(db, question)
    warnings += notes

    rules = profile.intents[query.intent]
    rows = db.execute("CALL db.relationshipTypes()").fetchall()
    in_store = frozenset(row["relationshipType"] for row in rows)
    types = None if rules.edge_types is None else rules.edge_types & in_store
    target = query.target if len(anchors) == 1 else None
    timeline = Subgraph() if rules.time_rule is TimeRule.NONE else read_timeline(db)
    rule = PathRule.build(
        timeline, anchors, rules.time_rule, edge_types=rules.edge_types, target=target
    )
    bridges = BridgeSearch(db, rule, types, timeline, shortest_k).all_pairs(anchors, stats)

    ids = {*anchors, *(i for path in bridges.paths for i in path.node_ids)}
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
    )
    return Compilation(question, result, stats, warnings + result.warnings)
