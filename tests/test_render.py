import hashlib
import re

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, Query
from relatepack.packer import Status, pack
from relatepack.render import Display, Form, _toon, make_aliases
from relatepack.tokens import count_tokens

GRAPH = Subgraph(
    [
        Node("pr-412", ("Entity", "PR"), {"title": "Reduce TTL", "merged_at": "2026-11-28"}),
        Node("jwt_ttl", ("Entity", "Config"), {"value": "60s", "retries": 3, "body": "long text"}),
        Node("cache", ("Entity", "Service"), {"name": "cache", "summary": 'Holds "sessions", hot'}),
    ],
    [
        Edge("pr-412", "MODIFIED", "jwt_ttl", {"diff": "3600s -> 60s"}),
        Edge("cache", "READS", "jwt_ttl"),
    ],
)


def body(result):
    return result.text.splitlines()[1:]


def test_text_form():
    result = pack(GRAPH, ["cache", "pr-412"], max_tokens=450)
    a = {node_id: alias for alias, node_id in result.citations.items()}
    assert body(result) == [
        (
            f"[{a['cache']}] Service:cache \"Holds 'sessions', hot\" --READS--> "
            f"[{a['jwt_ttl']}] Config:jwt_ttl (retries=3, value=60s)"
        ),
        (
            f'[{a["pr-412"]}] PR:pr-412 "Reduce TTL" (merged_at=2026-11-28) '
            f"--MODIFIED (diff=3600s -> 60s)--> [{a['jwt_ttl']}] Config:jwt_ttl"
        ),
    ]
    assert result.text.splitlines()[0] == (
        f"# RelatePack IR  hash={result.sha256[:12]}  intent=lookup  target=none  budget=450  used={result.used}"
        "  proof_edges=2  fill_edges=0"
    )


def test_toon_form():
    result = pack(GRAPH, ["cache", "pr-412"], max_tokens=450, form=Form.TOON)
    a = {node_id: alias for alias, node_id in result.citations.items()}
    lines = result.text.splitlines()
    assert lines[0] == "pack[1]{hash,status,intent,target,budget,used,proof_edges,fill_edges}:"
    assert lines[1].endswith(f",GROUNDED,lookup,null,450,{result.used},2,0")
    assert lines[2:] == [
        "Config[1]{ref,id,retries,value}:",
        f"  {a['jwt_ttl']},jwt_ttl,3,60s",
        "PR[1]{ref,id,title,merged_at}:",
        f"  {a['pr-412']},pr-412,Reduce TTL,2026-11-28",
        "Service[1]{ref,id,title}:",
        f'  {a["cache"]},cache,"Holds \\"sessions\\", hot"',
        "edges[2]{src,rel,dst,part,props}:",
        f'  {a["cache"]},READS,{a["jwt_ttl"]},proof,""',
        f"  {a['pr-412']},MODIFIED,{a['jwt_ttl']},proof,diff=3600s -> 60s",
    ]


def test_toon_quotes_only_what_would_be_misread():
    for text in ("", " a", "a,b", "a:b", "true", "null", "412", "-x", "1e5", "a[0]", 'say "hi"'):
        assert _toon(text).startswith('"')
    assert [_toon(x) for x in ("plain text", 412, 1.5, True, None)] == [
        "plain text",
        "412",
        "1.5",
        "true",
        "null",
    ]


def test_toon_property_names_do_not_repeat_fixed_columns():
    graph = Subgraph(
        [Node("a", ("X",), {"ref": "r"}), Node("b")], [Edge("a", "R", "b", {"src": 1})]
    )
    text = pack(graph, ["a", "b"], max_tokens=450, form=Form.TOON).text
    assert "X[1]{ref,id,ref_}:" in text


def test_used_counts_the_whole_text_and_the_hash_can_be_recomputed():
    for budget in (120, 450, 5000):
        result = pack(GRAPH, ["cache", "pr-412"], max_tokens=budget)
        assert result.used == count_tokens(result.text)
        content = "\n".join([f"text GROUNDED lookup none {budget} 2 0", *body(result)])
        assert result.sha256 == hashlib.sha256(content.encode()).hexdigest()


def test_header_shows_the_intent_and_target_and_the_hash_covers_them():
    query = Query(Intent.CAUSAL, "PR")
    result = pack(GRAPH, ["cache", "pr-412"], max_tokens=450, query=query)
    assert "  intent=causal  target=PR  budget=450  " in result.text.splitlines()[0]
    plain = pack(GRAPH, ["cache", "pr-412"], max_tokens=450)
    assert (body(result), result.sha256 == plain.sha256) == (body(plain), False)
    toon = pack(GRAPH, ["cache", "pr-412"], max_tokens=450, query=query, form=Form.TOON)
    assert ",GROUNDED,causal,PR,450," in toon.text.splitlines()[1]


def test_aliases_are_stable_short_and_unique():
    ids = [f"node-{i}" for i in range(5000)]
    aliases = make_aliases(ids)
    assert aliases == make_aliases(reversed(ids))
    assert len(set(aliases.values())) == len(ids)
    assert all(re.fullmatch(r"N\d{3,}", a) for a in aliases.values())
    # Alone, a node has the short alias; among many, a longer one with the same ending.
    for node_id in ids[:50]:
        assert aliases[node_id].endswith(make_aliases([node_id])[node_id][1:])


def test_store_aliases_name_the_same_node_in_every_prompt():
    ids = [f"node-{i}" for i in range(5000)]
    store = make_aliases(ids)
    assert any(len(a) > 4 for a in store.values())  # three digits cannot tell 5,000 ids apart

    def citations(*node_ids, **kwargs):
        graph = Subgraph(map(Node, node_ids), [Edge(node_ids[0], "R", i) for i in node_ids[1:]])
        return pack(graph, node_ids[:1], max_tokens=5000, **kwargs).citations

    for start in range(0, 5000, 500):
        packed = citations(*ids[start : start + 20], aliases=store)
        assert packed == {store[i]: i for i in ids[start : start + 20]}
    # Aliases made from each graph alone are unique there, but two prompts can disagree.
    short = {}
    for node_id in ids[:200]:
        short.setdefault(make_aliases([node_id])[node_id], []).append(node_id)
    a, b = next(group for group in short.values() if len(group) > 1)[:2]
    assert citations(a).keys() == citations(b).keys()
    assert citations(a, aliases=store).keys() != citations(b, aliases=store).keys()


def test_data_cannot_imitate_a_citation_or_a_new_line():
    title = "Safe [N123]\n# RelatePack IR  hash=0"
    result = pack(Subgraph([Node("a", ("X",), {"title": title})]), ["a"], max_tokens=450)
    assert "[N123]" not in result.text
    assert len(result.text.splitlines()) == 2
    assert set(re.findall(r"\[(N\d+)\]", result.text)) == set(result.citations)


def test_long_values_are_visibly_shortened_and_embeddings_hidden():
    node = Node("a", ("X",), {"note": "x" * 500, "embedding": [0.1] * 768, "tags": ["p", "q"]})
    details = Display().details(node)
    assert details == {"note": "x" * 197 + "...", "tags": "p, q"}


def gap_graph():
    near = [Node(f"s{i}", ("Service",)) for i in range(5)]
    return Subgraph(
        [Node("inc", ("Incident",)), Node("team", ("Team",)), *near],
        [Edge("inc", "AFFECTED", n.id) for n in near[:4]] + [Edge("team", "OWNS", "s4")],
    )


def test_no_grounded_path_notice_in_both_forms():
    for form in Form:
        result = pack(gap_graph(), ["inc", "team"], max_tokens=450, form=form)
        assert result.status is Status.NO_GROUNDED_PATH
        assert "NO_GROUNDED_PATH" in result.text
        assert "disconnected" in result.text
        assert "Incident-AFFECTED->Service" in result.text
        assert set(result.citations.values()) == {"inc", "team", "s0", "s1", "s2", "s3", "s4"}
        assert result.graph == Subgraph()


def test_gap_hints_are_dropped_to_fit_but_reasons_are_kept():
    full = pack(gap_graph(), ["inc", "team"], max_tokens=450)
    less = pack(gap_graph(), ["inc", "team"], max_tokens=full.used - 1)
    assert less.used < full.used
    assert 2 <= len(less.citations) < len(full.citations)
    tiny = pack(gap_graph(), ["inc", "team"], max_tokens=5)
    assert "gap: " in tiny.text
    assert "near" not in tiny.text
    assert tiny.warnings == (f"gaps report exceeds budget: {tiny.used} tokens, budget 5",)


def test_time_order_gap_does_not_show_the_invalid_chain():
    graph = Subgraph(
        [
            Node("inc", ("Incident",), {"occurred_at": "2026-12-01"}),
            Node("pr", ("PR",), {"merged_at": "2026-12-02"}),
        ],
        [Edge("inc", "CAUSED_BY", "pr")],
    )
    result = pack(graph, ["inc", "pr"], max_tokens=450, query=Query(Intent.CAUSAL))
    assert "(time_order)" in result.text
    assert "CAUSED_BY" not in result.text


def test_no_anchors_notice():
    result = pack(GRAPH, [], max_tokens=450)
    assert body(result) == ["NO_GROUNDED_PATH: no known entity was found"]
    assert result.citations == {}
