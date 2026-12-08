import copy

import pytest

from relatepack.answer import SAYS
from relatepack.compiler import compile_question
from relatepack.verifier import Verdict, Verifier, split_sentences, verb_phrases, verify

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
        # What v0 does not decide
        (f"pr-412 {PR412} did not cause INC-88 {INC}.", Verdict.UNDETERMINED),
        (f"pr-412 {PR412} caused the outage.", Verdict.UNDETERMINED),
        (f"jwt_ttl {TTL} is 60s.", Verdict.UNDETERMINED),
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
        relation, reverse = verb_phrases()[words.removeprefix("was ")]
        assert rel_type in relation.follow
        assert not reverse
