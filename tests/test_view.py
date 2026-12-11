"""relatepack graph and demo: a judge can see the graph and the whole pipeline with no model."""

import pytest

from relatepack.cli import main
from relatepack.cypher import open_fixture
from relatepack.datasets import ROOT
from relatepack.view import draw


def test_diagram_and_offline_demo(tmp_path, monkeypatch, capsys, subtests):
    with subtests.test("committed D1 diagram is current"):
        out = tmp_path / "graph.md"
        assert main(["graph", "--store", "data/eng_vault.rl", "--out", str(out)]) == 0
        assert out.read_text() == (ROOT / "docs" / "graph-d1.md").read_text()

    with subtests.test("diagram around a node"):
        db = open_fixture()
        try:
            text = draw(db, "seed", around="INC-88", hops=1)
            with pytest.raises(ValueError, match="no node"):
                draw(db, "seed", around="INC-404")
        finally:
            db.close()
        assert text.startswith("# seed\n\n```mermaid\nflowchart LR\n")
        assert "n_INC_88 -->|AFFECTED| n_svc_checkout" in text

    with subtests.test("demo runs offline"):
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
        capsys.readouterr()
        assert main(["demo"]) == 0
        out = capsys.readouterr().out
        assert "from the graph itself (no model is running)" in out
        assert out.count("SUPPORTED ") == 4 and "Grounding score 1.00" in out
