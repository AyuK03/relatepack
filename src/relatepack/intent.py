"""Classify a question by editable rules: what it asks for, and which kind of node answers it.

The intent decides which relationships a path may use and how times are compared. No model is
involved, so the same question always gives the same result.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any, TypeVar

import yaml

T = TypeVar("T")


class Intent(StrEnum):
    CAUSAL = "causal"
    REMEDIATION = "remediation"
    POLICY = "policy"
    OWNERSHIP = "ownership"
    LOOKUP = "lookup"


class TimeRule(StrEnum):
    CAUSE_NOT_AFTER_INCIDENT = "cause_not_after_incident"
    FIX_NOT_BEFORE_INCIDENT = "fix_not_before_incident"
    NONE = "none"


@dataclass(frozen=True)
class Query:
    """What a question asks for. The target is the label of the node that would answer it."""

    intent: Intent = Intent.LOOKUP
    target: str | None = None


LOOKUP = Query()


@dataclass(frozen=True)
class IntentRules:
    time_rule: TimeRule = TimeRule.NONE
    edge_types: frozenset[str] | None = None  # None allows every type
    phrases: tuple[str, ...] = ()
    weak_phrases: tuple[str, ...] = ()
    follow: frozenset[str] = frozenset()  # direction (P12.1): along the arrow, effect to cause
    against: frozenset[str] = frozenset()  # against the arrow, effect to cause


@dataclass(frozen=True)
class Profile:
    """The rules for one schema, in file order."""

    intents: Mapping[Intent, IntentRules]
    targets: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


def _strings(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError(f"{where} must be a list of non-empty strings")
    return tuple(value)


def parse_profile(text: str) -> Profile:
    """Read a YAML profile. Raises ValueError for anything that is missing or not recognised."""
    data = yaml.safe_load(text)
    if not isinstance(data, dict) or not set(data) <= {"intents", "targets"}:
        raise ValueError("a profile has the keys intents and targets")
    raw_intents, raw_targets = data.get("intents"), data.get("targets", {})
    if not isinstance(raw_intents, dict) or set(raw_intents) != {str(i) for i in Intent}:
        raise ValueError(f"intents must be exactly: {', '.join(Intent)}")

    intents = {}
    for name, rules in raw_intents.items():
        known = {"time_rule", "edge_types", "phrases", "weak_phrases", "direction"}
        if not isinstance(rules, dict) or not {"time_rule", "edge_types"} <= set(rules) <= known:
            raise ValueError(f"{name} needs time_rule and edge_types, and allows only {known}")
        types = rules["edge_types"]
        intents[Intent(name)] = IntentRules(
            TimeRule(rules["time_rule"]),
            None if types == "all" else frozenset(_strings(types, f"{name}.edge_types")),
            _strings(rules.get("phrases", []), f"{name}.phrases"),
            _strings(rules.get("weak_phrases", []), f"{name}.weak_phrases"),
            frozenset(_strings(rules.get("direction", {}).get("follow", []), f"{name}.follow")),
            frozenset(_strings(rules.get("direction", {}).get("against", []), f"{name}.against")),
        )
    targets = {str(k): _strings(v, f"targets.{k}") for k, v in dict(raw_targets or {}).items()}
    return Profile(intents, targets)


@cache
def default_profile() -> Profile:
    """Return the bundled D1 profile."""
    path = files("relatepack").joinpath("profiles", "intent.yaml")
    return parse_profile(path.read_text(encoding="utf-8"))


def load_profile(path: str | Path) -> Profile:
    """Read a profile for another schema."""
    return parse_profile(Path(path).read_text(encoding="utf-8"))


def _first_match(question: str, rules: Iterable[tuple[T, tuple[str, ...]]]) -> T | None:
    """Return the key with the earliest phrase, then the longest, then the first in order."""
    best: tuple[int, int, int] | None = None
    winner = None
    for order, (key, phrases) in enumerate(rules):
        for phrase in phrases:
            words = r"\s+".join(map(re.escape, phrase.split()))
            match = re.search(rf"(?<![\w-]){words}(?![\w-])", question, re.IGNORECASE)
            if match:
                rank = (match.start(), match.start() - match.end(), order)
                if best is None or rank < best:
                    best, winner = rank, key
    return winner


def classify(question: str, profile: Profile | None = None) -> Query:
    """Return the question's intent and target. An unknown question is a lookup with no target."""
    profile = profile or default_profile()
    intent = _first_match(question, [(i, r.phrases) for i, r in profile.intents.items()])
    if intent is None:
        intent = _first_match(question, [(i, r.weak_phrases) for i, r in profile.intents.items()])
    return Query(intent or Intent.LOOKUP, _first_match(question, profile.targets.items()))
