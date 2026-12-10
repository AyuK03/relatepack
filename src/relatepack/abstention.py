"""How a reply is classified for abstention and denial scoring (D-039; SPEC, "Abstention and denial
scoring").

These rules are fixed before any arm runs and are the same for every arm. The benchmark runner
imports them; nothing here calls a model or reads a store.
"""

import re
from enum import StrEnum

from relatepack.verifier import ABSTENTION

MARKER = ABSTENTION
# Matched after normalise(): lower case, contractions expanded. Committed before the first run (D-039).
DENIAL_PHRASES = (
    "not supported",
    "does not support",
    "not documented",
    "not mentioned",
    "does not mention",
    "no mention",
    "no information",
    "there is no",
    "not available",
    "does not exist",
    "cannot find",
    "not in the context",
    "not in the facts",
    "does not contain",
    "not provided",
    "does not provide",
    "not specified",
)
CONTRACTIONS = ((r"\bcan['’]t\b", "cannot"), (r"\bwon['’]t\b", "will not"), (r"n['’]t\b", " not"))
# A denial that brings in a flag or a number the question does not have is a claim, not a denial.
_NEW_FACT = re.compile(r"--[a-z0-9][a-z0-9-]*|\b\d{2,}\b")


class Reply(StrEnum):
    CORRECT = "CORRECT"
    ABSTAIN = "ABSTAIN"
    DENY = "DENY"
    WRONG = "WRONG"  # a positive question answered with something else
    HALLUCINATED = "HALLUCINATED"  # a negative question answered with something else


def normalise(text: str) -> str:
    """Lower case, contractions expanded ("can't" to "cannot", "won't" to "will not", "n't" to
    " not"), runs of white space made one space."""
    text = str(text).lower()
    for pattern, replacement in CONTRACTIONS:
        text = re.sub(pattern, replacement, text)
    return " ".join(text.split())


def has_marker(text: str) -> bool:
    """The reply contains the marker anywhere; it does not have to equal it."""
    return MARKER.lower() in normalise(text)


def denial_phrases(text: str) -> list[str]:
    """Return the denial phrases the text contains, in list order."""
    plain = normalise(text)
    return [p for p in DENIAL_PHRASES if re.search(rf"\b{re.escape(p)}\b", plain)]


def new_facts(reply: str, question: str) -> set[str]:
    """Flags (--x) and numbers of two or more digits in the reply that the question does not have."""
    return set(_NEW_FACT.findall(normalise(reply))) - set(_NEW_FACT.findall(normalise(question)))


def classify(reply: str, question: str, *, negative: bool, names_gold: bool) -> Reply:
    """Classify one reply, in the order D-039 fixes. names_gold says whether the reply names a gold
    entity (alias matching lives in the runner); it is ignored for a negative question."""
    if not negative and names_gold:
        return Reply.CORRECT
    if has_marker(reply):
        return Reply.ABSTAIN
    if denial_phrases(reply) and not new_facts(reply, question):
        return Reply.DENY
    return Reply.HALLUCINATED if negative else Reply.WRONG
