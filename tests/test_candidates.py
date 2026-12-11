"""Questions that name one entity and ask for a kind of node, such as "Which PR caused INC-88?"."""

from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, classify
from relatepack.packer import GapReason, Status, find_candidates, pack
from relatepack.render import Form

TIMES = {"PR": "merged_at", "Config": "updated_at", "Incident": "occurred_at"}


def node(node_id, label, when=None):
    return Node(node_id, ("Entity", label), {TIMES[label]: when} if when else {})


def ask(question, graph, *anchors, max_tokens=2000, **kwargs):
    return pack(graph, anchors, max_tokens=max_tokens, query=classify(question), **kwargs)


def found(result):
    return [p.end for p in result.candidates]


def incident_graph(*prs, edges=()):
    """INC-88 affected a service; each PR is (id, merged_at) and modified that service."""
    return Subgraph(
        [
            node("INC-88", "Incident", "2026-12-10"),
            node("svc", "Service"),
            *(node(i, "PR", when) for i, when in prs),
        ],
        [
            Edge("INC-88", "AFFECTED", "svc"),
            *(Edge(i, "MODIFIED", "svc") for i, _ in prs),
            *edges,
        ],
    )


def test_candidate_ranking_and_time_rules(subtests):
    # Candidate paths rank by hops, then recency, then id.
    with subtests.test("rank is length then time then id"):
        graph = incident_graph(
            ("a-undated", None),
            ("b-old", "2026-12-01"),
            ("c-near", "2026-12-09"),
            ("d-near", "2026-12-09"),
            ("e-late", "2026-12-11"),
            ("f-direct", "2026-11-01"),
            edges=[Edge("INC-88", "CAUSED_BY", "f-direct")],
        )
        result = ask("Which PR caused INC-88?", graph, "INC-88")
        assert found(result) == ["f-direct", "c-near", "d-near"]
        assert [len(p.edges) for p in result.candidates] == [1, 2, 2]
        assert {e for p in result.candidates for e in p.edges} == set(result.proof_edges)

        everything = find_candidates(graph, "INC-88", "PR")
        assert [p.end for p in everything] == [
            "f-direct",
            "c-near",
            "d-near",
            "e-late",
            "b-old",
            "a-undated",
        ]

    with subtests.test("fix must not come before incident"):
        graph = incident_graph(
            ("early", "2026-12-09"), ("late", "2026-12-12"), ("later", "2026-12-20")
        )
        assert found(ask("Which PR fixed INC-88?", graph, "INC-88")) == ["late", "later"]
        assert found(ask("Which PR caused INC-88?", graph, "INC-88")) == ["early"]

    with subtests.test("cause PR never offered as fix"):
        links = [Edge("INC-88", "CAUSED_BY", "bad"), Edge("INC-88", "RESOLVED_BY", "good")]
        graph = incident_graph(("bad", None), ("good", None), edges=links)
        assert found(ask("Which PR fixed INC-88?", graph, "INC-88")) == ["good"]
        assert found(ask("Which PR caused INC-88?", graph, "INC-88")) == ["bad"]

    with subtests.test("fix for outage named by cause"):
        links = [Edge("INC-88", "CAUSED_BY", "bad"), Edge("INC-88", "RESOLVED_BY", "good")]
        graph = incident_graph(("bad", "2026-12-09"), ("good", "2026-12-11"), edges=links)
        assert found(ask("Which PR fixed the outage caused by bad?", graph, "bad")) == ["good"]

    with subtests.test("missing times allowed and reported"):
        result = ask("Which PR caused INC-88?", incident_graph(("undated", None)), "INC-88")
        assert found(result) == ["undated"]
        assert result.time_unknown == ("undated",)

    with subtests.test("target incident compared with candidate itself"):
        graph = Subgraph(
            [
                node("pr", "PR", "2026-12-05"),
                node("svc", "Service"),
                node("before", "Incident", "2026-12-04"),
                node("after", "Incident", "2026-12-06"),
            ],
            [
                Edge("pr", "MODIFIED", "svc"),
                Edge("before", "AFFECTED", "svc"),
                Edge("after", "AFFECTED", "svc"),
            ],
        )
        assert found(ask("Which incident was caused by pr?", graph, "pr")) == ["after"]
        assert found(ask("Which incident was fixed by pr?", graph, "pr")) == ["before"]


def test_candidate_graph_scope_and_chains(subtests):
    with subtests.test("candidates stop at four hops"):
        services = [node(f"s{i}", "Service") for i in range(5)]
        chain = [Edge(f"s{i}", "DEPENDS_ON", f"s{i + 1}") for i in range(4)]
        near, far = node("near", "Config"), node("far", "Config")
        graph = Subgraph(
            [*services, near, far],
            [*chain, Edge("s3", "READS", "near"), Edge("s4", "READS", "far")],
        )
        result = ask("Which config broke s0?", graph, "s0")
        assert found(result) == ["near"]
        assert len(result.candidates[0].edges) == 4

    with subtests.test("hub shortcut does not beat causal chain"):
        nodes = [
            node("INC-88", "Incident", "2026-12-10"),
            *(node(i, "Service") for i in ("checkout", "cache", "billing")),
            node("jwt_ttl", "Config", "2026-12-08"),
            node("pr-real", "PR", "2026-12-08"),
            node("pr-decoy", "PR", "2026-12-09"),
            node("team", "Team"),
            node("adr", "ADR"),
        ]
        edges = [
            Edge("INC-88", "AFFECTED", "checkout"),
            Edge("checkout", "DEPENDS_ON", "cache"),
            Edge("cache", "READS", "jwt_ttl"),
            Edge("pr-real", "MODIFIED", "jwt_ttl"),
            Edge("team", "OWNS", "checkout"),
            Edge("team", "OWNS", "billing"),
            Edge("pr-decoy", "MODIFIED", "billing"),
            Edge("adr", "GOVERNS", "checkout"),
            Edge("adr", "GOVERNS", "jwt_ttl"),
        ]
        graph = Subgraph(nodes, edges)
        decoys = find_candidates(graph, "INC-88", "PR")
        assert [p.end for p in decoys] == ["pr-decoy", "pr-real"]
        result = ask("Which PR caused INC-88?", graph, "INC-88")
        assert found(result) == ["pr-real"]

        shortcut = Subgraph(nodes, [*edges, Edge("team", "OWNS", "pr-real")])
        result = ask("Did pr-real cause INC-88?", shortcut, "INC-88", "pr-real")
        chain = {("cache", "READS", "jwt_ttl"), ("checkout", "DEPENDS_ON", "cache")}
        assert len(result.proof_edges) == 4
        assert chain <= {e.key for e in result.proof_edges}
        lookup = pack(shortcut, ["INC-88", "pr-real"], max_tokens=2000)
        assert len(lookup.proof_edges) == 3

    with subtests.test("target needs single anchor"):
        graph = incident_graph(("pr", "2026-12-09"), ("other", "2026-12-09"))
        result = ask("Which PR caused INC-88?", graph, "INC-88", "svc")
        assert result.candidates == ()
        assert [e.key for e in result.proof_edges] == [("INC-88", "AFFECTED", "svc")]
        assert result.query.intent is Intent.CAUSAL

    with subtests.test("anchor is not its own answer"):
        graph = incident_graph(("pr-1", "2026-12-08"), ("pr-2", "2026-12-09"))
        assert found(ask("Which PR changed the same service as pr-1?", graph, "pr-1")) == ["pr-2"]


NO_VALID_CANDIDATE_IS_NOT_GROUNDED = Form


def test_no_valid_candidate_is_not_grounded(subtests):
    question = "Which PR caused INC-88?"
    for form in NO_VALID_CANDIDATE_IS_NOT_GROUNDED:
        with subtests.test(form=form):

            def gap(graph, form=form):
                result = ask(question, graph, "INC-88", form=form)
                assert (result.status, result.candidates) == (Status.NO_GROUNDED_PATH, ())
                assert "any PR" in result.text
                (only,) = result.gaps.gaps
                assert (only.start, only.end, only.target) == ("INC-88", None, "PR")
                return only

            late = gap(incident_graph(("late", "2026-12-11")))
            assert late.reason is GapReason.TIME_ORDER
            assert late.rejected.end == "late"

            assert gap(incident_graph()).reason is GapReason.DISCONNECTED

            hub = Subgraph(
                [node("INC-88", "Incident"), *(node(i, "Service") for i in "ab"), node("t", "Team")]
                + [node("pr", "PR")],
                [Edge("INC-88", "AFFECTED", "a"), Edge("t", "OWNS", "a"), Edge("t", "OWNS", "b")]
                + [Edge("pr", "MODIFIED", "b")],
            )
            only = gap(hub)
            assert only.reason is GapReason.EDGE_TYPES
            assert [x.rel_type for x in only.missing_links] == ["MODIFIED"]
