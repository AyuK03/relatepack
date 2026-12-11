"""Adapters (P4.4): any Relate store, or a markdown vault built into a temporary store."""

import shutil

from relatepack import adapters
from relatepack.cli import main
from relatepack.cypher import open_fixture
from relatepack.datasets import ROOT

VAULT = ROOT / "tests" / "fixtures" / "mini_vault"


def test_adapters_schema_and_vault_compile(tmp_path, capsys, subtests):
    with subtests.test("schema comes from the store"):
        db = open_fixture()
        try:
            found = adapters.schema(db)
        finally:
            db.close()
        assert "Entity" not in found.labels and found.labels["Incident"] >= 1
        assert found.relationship_types["AFFECTED"] >= 1
        assert not adapters.is_vault(ROOT / "data" / "eng_vault.rl") and adapters.is_vault(VAULT)

    if shutil.which("relate") is not None:
        with subtests.test("compile from vault leaves vault untouched"):
            before = sorted(p.relative_to(VAULT) for p in VAULT.rglob("*"))
            out = tmp_path / "c.json"
            assert (
                main(["compile", "What is svc-a?", "--store", str(VAULT), "--out", str(out)]) == 0
            )
            assert "# RelatePack IR" in capsys.readouterr().out
            assert sorted(p.relative_to(VAULT) for p in VAULT.rglob("*")) == before
