"""Store builds from tests/fixtures/mini_vault/ and from the data guide's examples (P1.2, P1.3)."""

import importlib.util
import re
import shutil
from pathlib import Path

import pytest
import relate

from relatepack.compiler import text_index
from relatepack.store import open_store

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_store", ROOT / "scripts" / "build_store.py")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)

needs_cli = pytest.mark.skipif(
    shutil.which("relate") is None, reason="relate CLI not on PATH; vault build needs it"
)


def files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def note(name, **fields):
    lines = [f"{key}: {value}" for key, value in {"name": name, **fields}.items()]
    return "\n".join(["---", "type: Service", *lines, "---", "Text.", ""])


INVALID_NOTES = {
    "dup": (note("dup", labels="[Entity]", id="checkout-api"), "'checkout-api' is used 2 times"),
    "noid": (note("noid", labels="[Entity]"), "Service 'noid' needs"),
    "num": (note("num", labels="[Entity]", id=412), "Service '412' needs"),
    "nolabel": (note("nolabel", id="nolabel"), "Service 'nolabel' needs"),
    "link": (note("link", labels="[Entity]", id="link", READS='["[[Config/gone]]"]'), "'gone'"),
}


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / "vault"
    shutil.copytree(ROOT / "tests" / "fixtures" / "mini_vault", root)
    return root


@needs_cli
def test_build_store_determinism_and_examples(vault, tmp_path, subtests):
    with subtests.test("writes store and manifest, leaves vault alone"):
        before = files(vault)
        out = tmp_path / "build" / "mini.rl"
        manifest = builder.build_store(vault, out)
        db = open_store(out)
        try:
            assert text_index(db) == "entity_text"
        finally:
            db.close()

        assert files(vault) == before
        assert sorted(p.name for p in out.parent.iterdir()) == ["MANIFEST.json", "mini.rl"]
        assert manifest["counts"] == {
            "by_label": {"Config": 1, "Entity": 6, "PR": 2, "Service": 3},
            "by_rel_type": {"DEPENDS_ON": 2, "MODIFIED": 2, "READS": 1},
            "nodes": 6,
            "relationships": 5,
        }
        db = open_store(out, read_only=False)
        try:
            assert [c["name"] for c in db.execute("SHOW CONSTRAINTS").fetchall()] == ["entity_id"]
            with pytest.raises(relate.IntegrityError):
                db.execute("CREATE (:Entity:Service {id: 'checkout-api'})")
        finally:
            db.close()

    with subtests.test("rebuild gives same manifest unless note changed"):
        rebuild_dir = tmp_path / "rebuild"
        rebuild_dir.mkdir()
        out, manifest = rebuild_dir / "mini.rl", rebuild_dir / "MANIFEST.json"
        builder.build_store(vault, out)
        first = manifest.read_bytes()
        builder.build_store(vault, out)
        assert manifest.read_bytes() == first

        config = vault / "Config" / "jwt_ttl.md"
        config.write_text(config.read_text("utf-8").replace('"60s"', '"90s"'), encoding="utf-8")
        builder.build_store(vault, out)
        assert manifest.read_bytes() != first

    with subtests.test("data guide examples build"):
        guide = (ROOT / "docs" / "DATA_GUIDE.md").read_text("utf-8")
        examples = re.findall(r"### `([^`]+\.md)`\n\n```markdown\n(.*?)```", guide, re.DOTALL)
        assert len(examples) >= 2
        guide_dir = tmp_path / "guide"
        for name, body in examples:
            path = guide_dir / "vault" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        manifest = builder.build_store(guide_dir / "vault", guide_dir / "guide.rl")
        assert manifest["counts"]["nodes"] == len(examples)


def test_build_store_errors(vault, tmp_path, capsys, subtests):
    with subtests.test("missing vault refused"):
        out = tmp_path / "missing_out" / "x.rl"
        assert builder.main(["--vault", str(tmp_path / "missing"), "--out", str(out)]) == 2
        assert "vault directory not found" in capsys.readouterr().err
        assert not out.parent.exists()

    with subtests.test("invalid vault lists every problem and keeps old store"):
        if shutil.which("relate") is None:
            pytest.skip("relate CLI not on PATH; vault build needs it")
        out = tmp_path / "out" / "mini.rl"
        builder.build_store(vault, out)
        before = files(out.parent)

        for name, (body, _) in INVALID_NOTES.items():
            (vault / "Service" / f"{name}.md").write_text(body, encoding="utf-8")
        assert builder.main(["--vault", str(vault), "--out", str(out)]) == 2
        error = capsys.readouterr().err
        assert [message for _, message in INVALID_NOTES.values() if message not in error] == []
        assert files(out.parent) == before
