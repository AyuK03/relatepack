"""Frozen question files never change (P7.2): each one's SHA-256 is recorded in docs/DECISIONS.md.

A frozen file is changed only through a new DECISIONS entry, which also updates its hash here.
"""

import hashlib

from relatepack.datasets import FROZEN, ROOT

FROZEN_FILE_IS_UNCHANGED = sorted(FROZEN)


def test_frozen_file_is_unchanged(subtests):
    for path in FROZEN_FILE_IS_UNCHANGED:
        with subtests.test(path=path):
            digest = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            assert digest == FROZEN[path], (
                f"{path} is frozen; changing it needs a new DECISIONS entry"
            )
            assert FROZEN[path] in (ROOT / "docs" / "DECISIONS.md").read_text("utf-8")
