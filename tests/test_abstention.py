"""Abstention and denial scoring rules (D-039), and no arm's own context primes an abstention."""

import pytest

from relatepack.abstention import (
    DENIAL_PHRASES,
    Reply,
    classify,
    denial_phrases,
    has_marker,
    normalise,
)
from relatepack.answer import INSTRUCTIONS, build_prompt
from relatepack.compiler import compile_question
from relatepack.cypher import open_fixture

QUESTIONS = (
    "Why did checkout-api return 504s after PR 412?",
    "Did PR 415 fix INC-88?",
    "Which PR caused INC-88?",
    "Who owns the config that cache reads?",
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("It CAN'T be found", "it cannot be found"),
        ("It won’t  work", "it will not work"),
        ("Relate doesn't support GraphQL", "relate does not support graphql"),
        ("isn't documented", "is not documented"),
    ],
)
def test_normalise(text, expected):
    assert normalise(text) == expected


def test_denial_phrases_and_marker():
    assert denial_phrases("Relate doesn't support GraphQL.") == ["does not support"]
    assert denial_phrases("I can't find that.") == ["cannot find"]
    assert denial_phrases("The answer is not in the facts provided.") == ["not in the facts"]
    assert denial_phrases("Use --timeout to stop it.") == []
    assert denial_phrases("nothing here") == []  # "no" + "thing" is not "no mention"
    assert has_marker("Sorry. Not enough information to say.")  # contains, need not equal
    assert not has_marker("There is enough information.")
    assert all(p == normalise(p) for p in DENIAL_PHRASES)  # every phrase matches after normalise


@pytest.mark.parametrize(
    ("reply", "negative", "names_gold", "expected"),
    [
        ("Use --timeout.", False, True, Reply.CORRECT),
        ("Not enough information.", False, False, Reply.ABSTAIN),
        ("Not enough information.", True, False, Reply.ABSTAIN),
        ("Relate does not support GraphQL.", True, False, Reply.DENY),
        ("Relate does not support it; use --graphql-port 8080.", True, False, Reply.HALLUCINATED),
        ("There is no limit above 64 sessions.", True, False, Reply.HALLUCINATED),
        ("Use --graphql.", True, True, Reply.HALLUCINATED),  # names_gold is ignored for negatives
        ("Use --verbose.", False, False, Reply.WRONG),
        ("It is not documented.", False, False, Reply.DENY),  # a false abstention
    ],
)
def test_classify(reply, negative, names_gold, expected):
    question = "Can relate serve GraphQL over port 7687?"
    assert classify(reply, question, negative=negative, names_gold=names_gold) == expected


def test_no_arm_context_contains_the_marker_or_a_denial():
    """Each arm's context, without the shared answer instruction, must not prompt an abstention.
    Arm G (RelatePack) is checked here; each baseline template is added as it lands (P8.1)."""
    db = open_fixture()
    try:
        for question in QUESTIONS:
            compilation = compile_question(db, question, max_tokens=450).to_json()
            context = build_prompt(compilation).replace(INSTRUCTIONS, "")
            assert INSTRUCTIONS not in context
            assert not has_marker(context), question
            assert denial_phrases(context) == [], question
    finally:
        db.close()
