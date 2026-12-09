"""Schema validation for benchmark question files in eval/questions/ (P1.4)."""

import json
from pathlib import Path
from typing import Any

import pytest

QUESTIONS_DIR = Path(__file__).resolve().parents[1] / "eval" / "questions"
VALID_SPLITS = {"dev", "test"}
REQUIRED_FIELDS = {
    "id": str,
    "dataset": str,
    "split": str,
    "group": str,
    "question": str,
    "gold_node_ids": list,
    "expects_abstain": bool,
    "notes": str,
}


def validate_question(item: Any, *, index: int = 0) -> None:
    """Validate one question record against the eval/questions/README.md schema."""
    if not isinstance(item, dict):
        raise TypeError(f"question[{index}] must be a dict")
    missing = set(REQUIRED_FIELDS) - set(item)
    if missing:
        raise ValueError(f"question[{index}] missing fields: {sorted(missing)}")
    for field, expected_type in REQUIRED_FIELDS.items():
        value = item[field]
        if expected_type is bool:
            if not isinstance(value, bool):
                raise ValueError(f"question[{index}].{field} must be bool")
        elif not isinstance(value, expected_type):
            raise ValueError(f"question[{index}].{field} must be {expected_type.__name__}")
    for non_empty in ("id", "dataset", "group", "question"):
        if not item[non_empty].strip():
            raise ValueError(f"question[{index}].{non_empty} must be non-empty")
    if item["split"] not in VALID_SPLITS:
        raise ValueError(f"question[{index}].split must be one of {sorted(VALID_SPLITS)}")
    if not all(isinstance(nid, str) and nid.strip() for nid in item["gold_node_ids"]):
        raise ValueError(f"question[{index}].gold_node_ids must contain non-empty strings")
    if item["expects_abstain"] and item["gold_node_ids"]:
        raise ValueError(f"question[{index}] expects_abstain=True must have empty gold_node_ids")


def validate_questions(items: list[dict[str, Any]]) -> None:
    """Validate a list of question records and ensure unique IDs."""
    seen_ids: set[str] = set()
    for idx, item in enumerate(items):
        validate_question(item, index=idx)
        qid = item["id"]
        if qid in seen_ids:
            raise ValueError(f"duplicate question id: {qid}")
        seen_ids.add(qid)


def _sample_question(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "d1-001",
        "dataset": "D1",
        "split": "dev",
        "group": "causal",
        "question": "Why did checkout-api return 504s?",
        "gold_node_ids": ["pr-412"],
        "expects_abstain": False,
        "notes": "",
    }
    return base | overrides


def test_validate_questions_accepts_valid_records():
    items = [
        _sample_question(),
        _sample_question(
            id="d1-002",
            split="test",
            group="abstain",
            gold_node_ids=[],
            expects_abstain=True,
        ),
    ]
    validate_questions(items)


@pytest.mark.parametrize(
    "bad_overrides",
    [
        {"split": "val"},
        {"question": "   "},
        {"gold_node_ids": [123]},
        {"expects_abstain": "no"},
        {"expects_abstain": True, "gold_node_ids": ["pr-412"]},
    ],
)
def test_validate_questions_rejects_invalid_records(bad_overrides):
    with pytest.raises(ValueError):
        validate_questions([_sample_question(**bad_overrides)])


def test_validate_questions_rejects_missing_field_and_duplicate_id():
    missing = _sample_question()
    del missing["notes"]
    with pytest.raises(ValueError, match="missing fields"):
        validate_questions([missing])
    with pytest.raises(ValueError, match="duplicate question id"):
        validate_questions([_sample_question(), _sample_question()])


def test_committed_question_files_match_schema():
    files = sorted(QUESTIONS_DIR.glob("*.json")) + sorted(QUESTIONS_DIR.glob("*.jsonl"))
    for path in files:
        if path.suffix == ".jsonl":
            items = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]
        else:
            items = json.loads(path.read_text("utf-8"))
        validate_questions(items)
