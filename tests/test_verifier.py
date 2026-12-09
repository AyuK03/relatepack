import copy
import re

import pytest
import relate

from relatepack.answer import SAYS, stub_answer
from relatepack.compiler import compile_question
from relatepack.cypher import write_graph
from relatepack.graph import Edge, Node, Subgraph
from relatepack.intent import Intent, default_profile
from relatepack.packer import MAX_HOPS
from relatepack.verifier import Check, Verdict, Verifier, load_verbs, split_sentences, verify

INC, CHECKOUT, CACHE, TTL = "[N695]", "[N851]", "[N227]", "[N950]"
PR412, PR415, AUTH = "[N570]", "[N395]", "[N557]"


@pytest.fixture
def causal(seed_db):
    question = "Which PR caused INC-88?"
    return compile_question(seed_db, question, max_tokens=450).to_json()


@pytest.fixture
def checker(causal):
    with Verifier(causal) as verifier:
        yield verifier


@pytest.mark.parametrize(
    ("sentence", "verdict"),
    [
        # Direction, in the active and the passive
        (f"pr-412 {PR412} modified jwt_ttl {TTL}.", Verdict.SUPPORTED),
        (f"jwt_ttl {TTL} was modified by pr-412 {PR412}.", Verdict.SUPPORTED),
        (f"jwt_ttl {TTL} modified pr-412 {PR412}.", Verdict.UNSUPPORTED),
        (f"session-cache {CACHE} depends on checkout-api {CHECKOUT}.", Verdict.UNSUPPORTED),
        # A typed walk of several hops, and the same walk the wrong way round
        (f"pr-412 {PR412} caused errors in checkout-api {CHECKOUT}.", Verdict.SUPPORTED),
        (f"checkout-api {CHECKOUT} caused pr-412 {PR412}.", Verdict.UNSUPPORTED),
        (f"INC-88 {INC} was caused by jwt_ttl {TTL}.", Verdict.SUPPORTED),
        # The service an incident affected is not its cause
        (f"checkout-api {CHECKOUT} caused INC-88 {INC}.", Verdict.UNSUPPORTED),
        # The nodes are connected, but not by the stated type
        (f"pr-412 {PR412} resolved INC-88 {INC}.", Verdict.UNSUPPORTED),
        # Citations at the end, inside one bracket, or after the full stop
        (f"PR 412 modified jwt_ttl {PR412}{TTL}.", Verdict.SUPPORTED),
        (f"jwt_ttl modified PR 412 {PR412}{TTL}.", Verdict.UNSUPPORTED),
        ("PR 412 modified jwt_ttl [N570, N950].", Verdict.SUPPORTED),
        (f"PR 412 modified jwt_ttl. {PR412} {TTL}", Verdict.SUPPORTED),
        # Several claims in one sentence
        (
            f"INC-88 {INC} affected checkout-api {CHECKOUT}, which depends on session-cache {CACHE}.",
            Verdict.SUPPORTED,
        ),
        (
            f"INC-88 {INC} affected checkout-api {CHECKOUT} and was caused by jwt_ttl {TTL}.",
            Verdict.SUPPORTED,
        ),
        (
            f"checkout-api {CHECKOUT} depends on session-cache {CACHE} and auth-service {AUTH}.",
            Verdict.SUPPORTED,
        ),
        (
            f"INC-88 {INC} affected checkout-api {CHECKOUT} and session-cache {CACHE}.",
            Verdict.UNSUPPORTED,
        ),
        # A type written out
        (f"{CHECKOUT} DEPENDS_ON {CACHE}", Verdict.SUPPORTED),
        (f"{CACHE} DEPENDS_ON {CHECKOUT}", Verdict.UNSUPPORTED),
        # Ids
        (f"pr-412 {PR412} modified jwt_ttl [N000].", Verdict.CONTRADICTED),
        (f"pr-415 {PR415} modified jwt_ttl {TTL}.", Verdict.CONTRADICTED),  # not in this prompt
        # Not decided
        (f"pr-412 {PR412} did not cause INC-88 {INC}.", Verdict.UNDETERMINED),
        (f"pr-412 {PR412} caused the outage.", Verdict.UNDETERMINED),
        (f"pr-412 {PR412} and INC-88 {INC} are related.", Verdict.UNDETERMINED),
        ("pr-412 caused INC-88.", Verdict.UNDETERMINED),
        ("Not enough information.", Verdict.UNDETERMINED),  # the prompt has a path
    ],
)
def test_verdicts(checker, sentence, verdict):
    (finding,) = checker.verify(sentence).findings
    assert finding.verdict is verdict, finding.reason


def test_reasons_name_the_problem(checker):
    assert "direction is wrong" in checker.check(f"jwt_ttl {TTL} modified pr-412 {PR412}.").reason
    assert "N000" in checker.check("It broke [N000].").reason
    path = checker.check(f"pr-412 {PR412} caused errors in checkout-api {CHECKOUT}.").paths
    assert path == (("svc-checkout", "svc-cache", "cfg-jwt-ttl", "pr-412"),)


def test_abstention_is_right_when_there_is_no_path(seed_db):
    data = compile_question(seed_db, "Did PR 420 cause INC-88?", max_tokens=450).to_json()
    inc, pr = ({v: k for k, v in data["aliases"].items()}[i] for i in ("INC-88", "pr-420"))
    report = verify(f"Not enough information.\npr-420 [{pr}] caused INC-88 [{inc}].", data)
    assert [f.verdict for f in report.findings] == [Verdict.SUPPORTED, Verdict.UNSUPPORTED]
    assert not report.ok
    assert report.counts["SUPPORTED"] == 1


def test_compilations_do_not_share_facts(causal, seed_db):
    fix = compile_question(seed_db, "Did PR 415 fix INC-88?", max_tokens=450).to_json()
    sentence = f"INC-88 {INC} was resolved by pr-415 {PR415}."
    with Verifier(causal) as a, Verifier(fix) as b:
        assert a.check(sentence).verdict is Verdict.CONTRADICTED
        assert b.check(sentence).verdict is Verdict.SUPPORTED


def test_changed_facts_are_rejected(causal):
    for change in (
        lambda d: d["edges"].pop(),
        lambda d: d["edges"][0].update(src=d["edges"][0]["dst"], dst=d["edges"][0]["src"]),
        lambda d: d["nodes"][0]["props"].update(tier=9),
        lambda d: d.update(ir=d["ir"] + "extra"),
        lambda d: d["aliases"].popitem(),
    ):
        data = copy.deepcopy(causal)
        change(data)
        with pytest.raises(ValueError, match=r"missing node|do not match|no alias"):
            Verifier(data)


def test_split_sentences():
    text = "1. First [N1]. Second at 99.9% [N2]!\n\n- Third. [N3]\n  * \n"
    assert split_sentences(text) == ["First [N1].", "Second at 99.9% [N2]!", "Third. [N3]"]


def test_every_stub_phrase_is_a_forward_phrase_for_its_type():
    for rel_type, words in SAYS.items():
        relation, reverse = load_verbs().phrases[words.removeprefix("was ")]
        assert rel_type in relation.follow
        assert not reverse


# The full checks, on a prompt that holds the whole seed graph


@pytest.fixture
def whole(seed_db):
    """Return check(text), where {id} stands for a citation, on a prompt with every seed fact."""
    data = compile_question(seed_db, "Who owns session-cache?", max_tokens=1200).to_json()
    aliases = {node_id: alias for alias, node_id in data["aliases"].items()}
    assert len(aliases) == 16
    with Verifier(data) as verifier:
        yield lambda text: verifier.check(
            re.sub(r"\{([^}]+)\}", lambda m: f"[{aliases[m[1]]}]", text)
        )


def test_a_causal_claim_may_use_every_path_the_packer_may_prove(checker, seed_db):
    """The hop mismatch: the packer proved 4 hops and the verifier allowed 3 (L-016)."""
    finding = checker.check(f"PR 412 caused INC-88 {PR412}{INC}.")
    assert finding.verdict is Verdict.SUPPORTED
    assert finding.paths == (("INC-88", "svc-checkout", "svc-cache", "cfg-jwt-ttl", "pr-412"),)
    assert Check.TIME_ORDER in finding.passed
    wrong = checker.check(f"INC-88 {INC} caused PR 412 {PR412}.")
    assert wrong.verdict is Verdict.UNSUPPORTED
    assert "direction is wrong" in wrong.reason

    causal, _ = load_verbs().phrases["caused"]
    assert causal.max_hops == MAX_HOPS
    allowed = default_profile().intents[Intent.CAUSAL].edge_types
    assert {*causal.follow, *causal.against} == allowed


@pytest.mark.parametrize(
    "question",
    [
        "Which PR caused INC-88?",
        "Did PR 415 fix INC-88?",
        "Who owns session-cache?",
        "What is INC-88?",
    ],
)
@pytest.mark.parametrize("budget", [200, 450, 1200])
@pytest.mark.parametrize(
    "words",
    ["PR 415 [N395] caused INC-88 [N695].", "The root cause of INC-88 [N695] is PR 415 [N395]."],
)
def test_a_later_fix_is_never_the_cause(seed_db, question, budget, words):
    data = compile_question(seed_db, question, max_tokens=budget).to_json()
    (finding,) = verify(words, data).findings
    assert finding.verdict in {Verdict.CONTRADICTED, Verdict.UNSUPPORTED}


@pytest.mark.parametrize(
    "text",
    [
        "INC-88 {INC-88} was caused by PR 412 {pr-412}, which changed jwt_ttl {cfg-jwt-ttl} from 3600s to 60s.",
        "PR 412 {pr-412} set jwt_ttl {cfg-jwt-ttl} to 60s and PR 415 {pr-415} set jwt_ttl {cfg-jwt-ttl} to 900s.",
        "PR 415 {pr-415} raised jwt_ttl {cfg-jwt-ttl} to 900s, which resolved INC-88 {INC-88}.",
        "INC-88 {INC-88} was resolved by PR 415 {pr-415} by raising jwt_ttl {cfg-jwt-ttl} to 15 minutes.",
        "PR 412 {pr-412}, merged on 28 November 2026, caused INC-88 {INC-88}.",
        "jwt_ttl {cfg-jwt-ttl} was changed from 60s to 900s by PR 415 {pr-415}.",
        "PR 412 {pr-412} caused INC-88 {INC-88} by lowering jwt_ttl {cfg-jwt-ttl} to 60s.",
        "The fix for INC-88 {INC-88} was PR 415 {pr-415}.",
        "ADR-009 {ADR-009} requires the TTL to stay at 900s and governs jwt_ttl {cfg-jwt-ttl}.",
        "The current policy, ADR-009 {ADR-009}, superseded ADR-004 {ADR-004}.",
        "INC-88 {INC-88} occurred on 2026-11-29 at 02:00.",
        "checkout-api {svc-checkout} is tier 0.",
        "PR 412 {pr-412} set jwt_ttl {cfg-jwt-ttl} to 60.",
    ],
)
def test_supported(whole, text):
    finding = whole(text)
    assert finding.verdict is Verdict.SUPPORTED, finding.reason


@pytest.mark.parametrize(
    ("text", "verdict", "check"),
    [
        (
            "PR 412 {pr-412} and PR 415 {pr-415} caused INC-88 {INC-88}.",
            "CONTRADICTED",
            "time_order",
        ),
        ("PR 415 {pr-415} broke checkout-api {svc-checkout}.", "UNDETERMINED", "time_order"),
        ("session-cache-v2 {svc-cache} reads jwt_ttl {cfg-jwt-ttl}.", "CONTRADICTED", "id_exists"),
        ("auth-service {svc-cache} reads jwt_ttl {cfg-jwt-ttl}.", "CONTRADICTED", "id_exists"),
        ("PR 415 and PR 412 {pr-412} caused INC-88 {INC-88}.", "UNDETERMINED", "coverage"),
        ("PR 412 {pr-412} set jwt_ttl {cfg-jwt-ttl} to 60ms.", "CONTRADICTED", "values"),
        (
            "PR 415 {pr-415} resolved INC-88 {INC-88} by lowering jwt_ttl {cfg-jwt-ttl}.",
            "CONTRADICTED",
            "values",
        ),
        ("PR 412 {pr-412}, merged on Nov 30, caused INC-88 {INC-88}.", "CONTRADICTED", "values"),
        ("INC-88 {INC-88} occurred at 2026-11-29T05:00:00Z.", "CONTRADICTED", "values"),
        ("INC-88 {INC-88} occurred on 2026-11-29 at 05:00.", "UNDETERMINED", "values"),
        ("PR 412 {pr-412} caused INC-88 {INC-88} four hours later.", "UNDETERMINED", "values"),
        (
            "The policy for jwt_ttl {cfg-jwt-ttl} is ADR-004 {ADR-004}.",
            "CONTRADICTED",
            "supersession",
        ),
        ("ADR-004 {ADR-004} supersedes ADR-009 {ADR-009}.", "UNSUPPORTED", "relation"),
        (
            "PR 412 {pr-412} lowered jwt_ttl {cfg-jwt-ttl}, which resolved INC-88 {INC-88}.",
            "UNSUPPORTED",
            "relation",
        ),
        (
            "INC-88 {INC-88} affected search-api {svc-search} and auth-service {svc-auth}, which fail.",
            "UNSUPPORTED",
            "relation",
        ),
        (
            "PR 412 {pr-412} caused INC-91 {INC-91} by changing jwt_ttl {cfg-jwt-ttl}.",
            "UNSUPPORTED",
            "relation",
        ),
        ("INC-88 {INC-88} caused PR 412 {pr-412} by accident.", "UNSUPPORTED", "relation"),
        ("Was INC-88 {INC-88} caused by PR 412 {pr-412}?", "UNDETERMINED", "relation"),
        ("PR 412 {pr-412} may have caused INC-88 {INC-88}.", "UNDETERMINED", "relation"),
        ("PR 415 {pr-415} may have caused INC-88 {INC-88}.", "CONTRADICTED", "time_order"),
        ("jwt_ttl {cfg-jwt-ttl} is 900s and melts servers.", "UNDETERMINED", "relation"),
    ],
)
def test_not_supported(whole, text, verdict, check):
    finding = whole(text)
    assert (finding.verdict, finding.check) == (verdict, check), finding.reason


def compiled(graph, question):
    db = relate.connect(":memory:")
    write_graph(db, graph)
    return compile_question(db, question, max_tokens=2000).to_json()


def cite(data, text):
    aliases = {node_id: alias for alias, node_id in data["aliases"].items()}
    return re.sub(r"\{([^}]+)\}", lambda m: f"[{aliases[m[1]]}]", text)


def test_missing_times_do_not_count_against_a_claim_but_the_opposite_link_does():
    nodes = [
        Node("INC-1", ("Incident",), {"occurred_at": "2026-12-03"}),
        Node("PR-1", ("PR",)),
        Node("svc", ("Service",)),
    ]
    edges = [Edge("INC-1", "AFFECTED", "svc"), Edge("PR-1", "MODIFIED", "svc")]
    data = compiled(Subgraph(nodes, edges), "How are PR-1 and INC-1 linked?")
    (finding,) = verify(cite(data, "PR-1 {PR-1} caused INC-1 {INC-1}."), data).findings
    assert finding.verdict is Verdict.SUPPORTED
    edges.append(Edge("INC-1", "RESOLVED_BY", "PR-1"))
    data = compiled(Subgraph(nodes, edges), "How are PR-1 and INC-1 linked?")
    (finding,) = verify(cite(data, "PR-1 {PR-1} caused INC-1 {INC-1}."), data).findings
    assert finding.verdict is Verdict.UNSUPPORTED


def test_words_inside_names_and_dates_are_not_read():
    graph = Subgraph(
        [
            Node("a", ("Service",), {"name": "no read cache"}),
            Node("b", ("Config",), {"key": "may_fail", "updated_at": "2026-05-05"}),
        ],
        [Edge("a", "READS", "b")],
    )
    data = compiled(graph, "How are no read cache and may_fail linked?")
    text = cite(data, "no read cache {a} reads may_fail {b}, updated on May 5.")
    assert verify(text, data).findings[0].verdict in {Verdict.SUPPORTED, Verdict.UNDETERMINED}
    (finding,) = verify(cite(data, "no read cache {a} reads may_fail {b}."), data).findings
    assert finding.verdict is Verdict.SUPPORTED


def test_superseded_by_status_when_the_new_rule_is_not_in_the_prompt():
    graph = Subgraph(
        [Node("ADR-1", ("ADR",), {"status": "superseded"}), Node("cfg-1", ("Config",))],
        [Edge("ADR-1", "GOVERNS", "cfg-1")],
    )
    data = compiled(graph, "Which ADR governs cfg-1?")
    assert "governed" in stub_answer(data)
    assert verify(stub_answer(data), data).findings[0].verdict is Verdict.SUPPORTED
    (finding,) = verify(cite(data, "ADR-1 {ADR-1} governs cfg-1 {cfg-1}."), data).findings
    assert finding.check is Check.SUPERSESSION


def test_score_counts_and_gate(causal):
    answer = f"PR 412 {PR412} caused INC-88 {INC}. INC-88 {INC} caused PR 412 {PR412}. It was a long night."
    report = verify(answer, causal)
    assert report.grounding_score == pytest.approx(1 / 3)
    assert report.checks["relation"] == {"passed": 1, "stopped": 1}
    assert report.checks["coverage"]["stopped"] == 1
    assert report.gate("drop") == f"PR 412 {PR412} caused INC-88 {INC}.\nIt was a long night.\n"
    flagged = report.gate("flag").splitlines()
    assert flagged[0].endswith(f"{INC}.")
    assert "(UNSUPPORTED: " in flagged[1]
    assert "(UNDETERMINED: no citation)" in flagged[2]
    nothing = verify(f"INC-88 {INC} caused PR 412 {PR412}.", causal)
    assert nothing.gate("drop") == "Not enough information.\n"
    assert verify("", causal).grounding_score == 0
    with pytest.raises(ValueError, match="gate mode"):
        report.gate("other")
