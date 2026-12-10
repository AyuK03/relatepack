"""Schema check for benchmark question files in eval/questions/ (P1.4)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

QUESTIONS_DIR = Path(__file__).resolve().parents[1] / "eval" / "questions"
FIELDS = {
    "id": str,
    "dataset": str,
    "split": str,
    "group": str,
    "question": str,
    "gold_node_ids": list,
    "expects_abstain": bool,
    "gold_chain": list,
    "needs_chain": (bool, type(None)),
    "gold_prevention": (list, str),
    "gold_rule": str,
    "as_of": str,
    "notes": str,
}
GOLD = ("gold_node_ids", "gold_chain", "gold_prevention", "gold_rule", "as_of")
UTC_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_question(item: Any, index: int = 0) -> None:
    """Raise ValueError if one question does not match eval/questions/README.md."""

    def fail(message: str) -> None:
        raise ValueError(f"question[{index}]: {message}")

    if not isinstance(item, dict):
        fail("must be an object")
    if set(item) != set(FIELDS):
        fail(
            f"missing fields {sorted(set(FIELDS) - set(item))}, unknown {sorted(set(item) - set(FIELDS))}"
        )
    for field, kind in FIELDS.items():
        if not isinstance(item[field], kind):
            fail(f"{field} has the wrong type")
    for field in ("id", "dataset", "group", "question"):
        if not item[field].strip():
            fail(f"{field} must not be empty")
    if item["split"] not in {"dev", "test"}:
        fail("split must be dev or test")
    if not all(_is_id(n) for n in item["gold_node_ids"] + item["gold_chain"]):
        fail("gold_node_ids and gold_chain must hold non-empty ids")
    if len(item["gold_chain"]) == 1:
        fail("gold_chain needs at least two ids")
    if (item["needs_chain"] is None) != (len(item["gold_chain"]) < 3):
        fail("needs_chain is true or false for a chain of two or more hops, and null otherwise")
    prevention = item["gold_prevention"]
    if isinstance(prevention, str):
        if prevention not in {"", "none"}:
            fail('gold_prevention must be a list of links or "none"')
    else:
        for link in prevention:
            if not (isinstance(link, list) and len(link) == 3 and all(map(_is_id, link))):
                fail("each prevention link must be [source id, relationship type, target id]")
            if link[1] == "CAUSED_BY":
                fail("CAUSED_BY is never a prevention link (D-026)")
    if item["as_of"] and not UTC_TIME.fullmatch(item["as_of"]):
        fail("as_of must look like 2026-11-28T10:15:00Z")
    if item["expects_abstain"] and any(item[field] for field in GOLD):
        fail("a question that expects abstention has empty gold fields")


def validate_questions(items: list[Any]) -> None:
    """Validate every question and refuse an id used twice."""
    seen: set[str] = set()
    for index, item in enumerate(items):
        validate_question(item, index)
        if item["id"] in seen:
            raise ValueError(f"duplicate question id: {item['id']}")
        seen.add(item["id"])


def readme_example() -> dict[str, Any]:
    text = (QUESTIONS_DIR / "README.md").read_text("utf-8")
    return json.loads(re.search(r"```json\n(.*?)```", text, re.DOTALL)[1])


def abstain_question() -> dict[str, Any]:
    return readme_example() | {
        "id": "d1-002",
        "group": "abstain",
        "gold_node_ids": [],
        "expects_abstain": True,
        "gold_chain": [],
        "needs_chain": None,
        "gold_prevention": "",
        "as_of": "",
    }


def test_readme_example_and_an_abstain_question_are_valid():
    validate_questions([readme_example(), abstain_question()])


@pytest.mark.parametrize(
    "change",
    [
        {"split": "val"},
        {"question": "   "},
        {"gold_node_ids": [123]},
        {"expects_abstain": "no"},
        {"gold_chain": ["pr-412"]},
        {"gold_prevention": [["pr-412", "MODIFIED"]]},
        {"gold_prevention": [["inc-88", "CAUSED_BY", "pr-412"]]},
        {"gold_prevention": "unknown"},
        {"as_of": "2026-11-28 12:00"},
        {"gold_cahin": []},
        {"needs_chain": None},
        {"gold_chain": ["pr-412", "jwt_ttl"], "needs_chain": True},
    ],
    ids=[
        "split",
        "empty question",
        "number as id",
        "abstain not bool",
        "one-id chain",
        "short link",
        "CAUSED_BY link",
        "prevention text",
        "as_of form",
        "unknown field",
        "needs_chain missing for a long chain",
        "needs_chain on a one-hop chain",
    ],
)
def test_invalid_question_is_refused(change):
    with pytest.raises(ValueError):
        validate_questions([readme_example() | change])


def test_abstain_with_gold_missing_field_and_duplicate_id_are_refused():
    with pytest.raises(ValueError, match="empty gold fields"):
        validate_questions([abstain_question() | {"gold_rule": "adr-7"}])
    missing = readme_example()
    del missing["notes"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_questions([missing])
    with pytest.raises(ValueError, match="duplicate question id"):
        validate_questions([readme_example(), readme_example()])


def test_committed_question_files_match_schema():
    for path in sorted(QUESTIONS_DIR.glob("*.json")) + sorted(QUESTIONS_DIR.glob("*.jsonl")):
        text = path.read_text("utf-8")
        items = (
            [json.loads(line) for line in text.splitlines() if line.strip()]
            if path.suffix == ".jsonl"
            else json.loads(text)
        )
        validate_questions(items)
