"""Frozen question files never change (P7.2): each one's SHA-256 is recorded in docs/DECISIONS.md.

A frozen file is changed only through a new DECISIONS entry, which also updates its hash here.
"""

import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FROZEN = {
    "eval/questions/d2.jsonl": "adeabdcfefe0044c948e32d0f863b95361c74b858db135f5dc4d3f80e16b4ce3",  # D-043
}


@pytest.mark.parametrize("path", sorted(FROZEN))
def test_frozen_file_is_unchanged(path):
    digest = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    assert digest == FROZEN[path], f"{path} is frozen; changing it needs a new DECISIONS entry"
    assert FROZEN[path] in (ROOT / "docs" / "DECISIONS.md").read_text("utf-8")
