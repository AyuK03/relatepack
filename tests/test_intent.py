import pytest

from relatepack.intent import (
    Intent,
    Query,
    TimeRule,
    classify,
    default_profile,
    load_profile,
    parse_profile,
)

CLASSIFY = [
    ("Why did checkout-api return 504s after PR 412?", "causal", None),
    ("Which PR caused INC-88?", "causal", "PR"),
    ("WHICH  pull\nrequest broke checkout?", "causal", "PR"),
    ("Which PR was responsible for INC-88?", "causal", "PR"),
    ("Which config led to the outage?", "causal", "Config"),
    ("Which incident was triggered by PR 412?", "causal", "Incident"),
    ("Which PR fixed INC-88?", "remediation", "PR"),
    ("How was INC-88 resolved?", "remediation", None),
    ("Which ADR governs jwt_ttl?", "policy", "ADR"),
    ("Does PR 412 violate ADR-009?", "policy", None),
    ("Who owns checkout-api?", "ownership", "Team"),
    ("Who is responsible for checkout-api?", "ownership", "Team"),
    ("Which team is on call for checkout-api?", "ownership", "Team"),
    ("Which service reads jwt_ttl?", "lookup", "Service"),
    ("What is the value of jwt_ttl?", "lookup", None),
    ("", "lookup", None),
    # The earliest phrase is the question; later ones describe the entities in it.
    ("Who owns the service that caused INC-88?", "ownership", "Team"),
    ("Which PR fixed the outage caused by PR 412?", "remediation", "PR"),
    ("What caused the outage that PR 500 fixed?", "causal", None),
    # "Why" says little, so a clearer phrase wins even when it comes later.
    ("Why does PR 412 violate the TTL floor?", "policy", None),
    # Words inside entity names are not phrases.
    ("What is policy-service?", "lookup", None),
    ("What does fix_timeout do?", "lookup", None),
    ("Describe ADR-009", "lookup", None),
]


def test_classify_and_profiles(tmp_path, subtests):
    for question, intent, target in CLASSIFY:
        with subtests.test("classify", question=question):
            assert classify(question) == Query(Intent(intent), target)

    with subtests.test("default profile"):
        rules = default_profile().intents
        assert {i: r.time_rule for i, r in rules.items()} == {
            Intent.CAUSAL: TimeRule.CAUSE_NOT_AFTER_INCIDENT,
            Intent.REMEDIATION: TimeRule.FIX_NOT_BEFORE_INCIDENT,
            Intent.POLICY: TimeRule.NONE,
            Intent.OWNERSHIP: TimeRule.NONE,
            Intent.LOOKUP: TimeRule.NONE,
        }
        assert not rules[Intent.CAUSAL].edge_types & {
            "OWNS",
            "GOVERNS",
            "SUPERSEDES",
            "RESOLVED_BY",
        }
        assert "RESOLVED_BY" in rules[Intent.REMEDIATION].edge_types
        assert "GOVERNS" in rules[Intent.POLICY].edge_types
        assert "OWNS" in rules[Intent.OWNERSHIP].edge_types
        assert rules[Intent.LOOKUP].edge_types is None
        assert set(default_profile().targets) == {
            "PR",
            "Config",
            "ADR",
            "Team",
            "Service",
            "Incident",
        }

    with subtests.test("custom profile"):
        path = tmp_path / "docs.yaml"
        rules = "{time_rule: none, edge_types: [LINKS_TO], phrases: [depends on]}"
        path.write_text(profile(causal=rules) + "targets:\n  Page: [which page]\n")
        custom = load_profile(path)
        assert classify("Which page depends on X?", custom) == Query(Intent.CAUSAL, "Page")
        assert custom.intents[Intent.CAUSAL].edge_types == {"LINKS_TO"}

    for text in MISTAKES_IN_A_PROFILE_ARE_ERRORS:
        with subtests.test("profile error", text=text), pytest.raises(ValueError, match=r"."):
            parse_profile(text)


def profile(**changes):
    names = {i: "{time_rule: none, edge_types: all}" for i in Intent} | changes
    return "intents:\n" + "".join(f"  {k}: {v}\n" for k, v in names.items())


MISTAKES_IN_A_PROFILE_ARE_ERRORS = [
    "[]",
    "intents: {}",
    profile() + "extra: 1\n",
    profile(causal="{time_rule: none}"),
    profile(causal="{time_rule: sometimes, edge_types: all}"),
    profile(causal="{time_rule: none, edge_types: OWNS}"),
    profile(causal="{time_rule: none, edge_types: all, phrase: [why]}"),
    profile() + "targets: {PR: which pr}\n",
]
