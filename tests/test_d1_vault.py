"""Verification tests for the committed D1 vault, store, MANIFEST, and local trap probes."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from relatepack.store import open_store

ROOT = Path(__file__).resolve().parents[1]
VAULT_DIR = ROOT / "data" / "vault"
STORE_PATH = ROOT / "data" / "eng_vault.rl"
MANIFEST_PATH = ROOT / "data" / "MANIFEST.json"
PROBES_PATH = ROOT / "data" / "traps" / "trap_probes.json"
BUILD_SCRIPT = ROOT / "scripts" / "build_store.py"
SCHEMA_TEST = ROOT / "tests" / "test_questions_schema.py"

LEAK_WORDS = re.compile(
    r"inc-\d+|caused|trigger|trap|herring|no path|unrelated|post-incident|after the incident",
    re.IGNORECASE,
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_d1_vault_notes_and_store_manifest(subtests):
    with subtests.test("vault has 100 clean synthetic notes"):
        notes = sorted(VAULT_DIR.rglob("*.md"))
        assert len(notes) >= 100
        for note in notes:
            text = note.read_text(encoding="utf-8")
            assert text.rstrip().endswith("Synthetic data for RelatePack."), (
                f"{note} missing marker"
            )
            parts = text.split("---\n", 2)
            assert len(parts) == 3, f"{note} missing YAML frontmatter"
            body = parts[2]
            assert not LEAK_WORDS.search(body), f"{note} leaked forbidden wording in body"

    with subtests.test("store matches manifest read-only"):
        assert STORE_PATH.is_file()
        assert MANIFEST_PATH.is_file()
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        assert manifest["counts"]["nodes"] >= 100
        assert manifest["counts"]["by_label"]["Service"] >= 8

        build_store = _load_module("build_store", BUILD_SCRIPT)
        db = open_store(STORE_PATH, read_only=True)
        try:
            build_store.check_nodes(db)
            assert build_store.content_sha256(db) == manifest["content_sha256"]
        finally:
            db.close()


def test_trap_probes_match_question_schema():
    if not PROBES_PATH.is_file():
        pytest.skip("trap probes are local until the questions are frozen (P7.2)")
    probes = json.loads(PROBES_PATH.read_text(encoding="utf-8"))
    assert len(probes) >= 23
    schema = _load_module("test_questions_schema", SCHEMA_TEST)
    schema.validate_questions(probes)
