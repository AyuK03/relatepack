"""The walking skeleton (MS1): question, compile, stub answer, verify, through the command line."""

import json
import subprocess
import sys

import pytest
import relate

from relatepack.cli import main
from relatepack.cypher import FIXTURE, run_script

CASES = {
    "causal": (
        "Why did checkout-api return 504s after PR 412?",
        {"intent": "causal", "target": None, "anchors": ["pr-412", "svc-checkout"]},
        ["pr-412 MODIFIED cfg-jwt-ttl", "svc-cache READS cfg-jwt-ttl"]
        + ["svc-checkout DEPENDS_ON svc-cache"],
    ),
    "remediation": (
        "Did PR 415 fix INC-88?",
        {"intent": "remediation", "target": None, "anchors": ["INC-88", "pr-415"]},
        ["INC-88 RESOLVED_BY pr-415"],
    ),
    "single-anchor-target": (
        "Which PR caused INC-88?",
        {"intent": "causal", "target": "PR", "anchors": ["INC-88"]},
        ["INC-88 AFFECTED svc-checkout", "pr-412 MODIFIED cfg-jwt-ttl"]
        + ["svc-cache READS cfg-jwt-ttl", "svc-checkout DEPENDS_ON svc-cache"],
    ),
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("no network in compile or verify")

    monkeypatch.setattr("socket.socket.connect", refuse)


def compile_to(folder, question, store="fixture"):
    folder.mkdir(exist_ok=True)
    out, answer = folder / "compilation.json", folder / "answer.txt"
    args = ["compile", question, "--store", str(store), "--max-tokens", "450"]
    assert main([*args, "--out", str(out), "--answer", str(answer)]) == 0
    return out, answer


QUESTION_TO_VERDICTS = CASES


def test_question_to_verdicts_and_determinism(tmp_path, capsys, subtests):
    for case in QUESTION_TO_VERDICTS:
        with subtests.test("verdicts", case=case):
            question, header, proof = CASES[case]
            out, answer = compile_to(tmp_path / f"{case}-1", question)
            data = json.loads(out.read_text())
            assert {k: data[k] for k in header} == header
            assert data["status"] == "GROUNDED"
            assert data["used"] <= data["budget"] == 450
            edges = [
                f"{e['src']} {e['rel']} {e['dst']}" for e in data["edges"] if e["part"] == "proof"
            ]
            assert edges == proof
            assert data["stats"]["python_fallbacks"] == 0
            assert data["ir"] in capsys.readouterr().out

            assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 0
            printed = capsys.readouterr().out
            verdicts = [line.split()[0] for line in printed.splitlines() if "[N" in line]
            assert verdicts == ["SUPPORTED"] * len(proof)
            assert data["sha256"][:12] in printed

            again = compile_to(tmp_path / f"{case}-2", question)
            assert json.loads(again[0].read_text())["sha256"] == data["sha256"]
            assert again[0].read_bytes() == out.read_bytes()
            assert again[1].read_bytes() == answer.read_bytes()

    with subtests.test("hash same in new process"):
        question = CASES["causal"][0]
        hash_dir = tmp_path / "hash"
        out, _ = compile_to(hash_dir, question)
        other = hash_dir / "other.json"
        command = [
            sys.executable,
            "-c",
            "import sys; from relatepack.cli import main; sys.exit(main())",
        ]
        command += ["compile", question, "--store", "fixture", "--out", str(other)]
        subprocess.run(command, check=True, capture_output=True, env={"PYTHONHASHSEED": "7"})
        assert other.read_bytes() == out.read_bytes()

    with subtests.test("disk store unchanged and matches memory"):
        store_dir = tmp_path / "disk_store"
        store_dir.mkdir()
        store = store_dir / "seed.rl"
        db = relate.connect(str(store))
        run_script(db, FIXTURE.read_text(encoding="utf-8"))
        db.close()
        before = store.read_bytes()
        question = CASES["causal"][0]
        from_disk, _ = compile_to(store_dir / "disk", question, store)
        from_memory, _ = compile_to(store_dir / "memory", question)
        assert from_disk.read_bytes() == from_memory.read_bytes()
        assert store.read_bytes() == before


def test_errors_failures_and_abstention(tmp_path, monkeypatch, capsys, subtests):
    with subtests.test("wrong answer fails and drop gate abstains"):
        wrong_dir = tmp_path / "wrong"
        out, answer = compile_to(wrong_dir, CASES["causal"][0])
        answer.write_text("jwt_ttl [N950] modified pr-412 [N570]. The cache is fine [N000].")
        assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 1
        printed = capsys.readouterr().out
        assert "UNSUPPORTED" in printed
        assert "CONTRADICTED" in printed
        assert "Grounding score: 0.00" in printed
        args = ["verify", "--answer", str(answer), "--compilation", str(out), "--gate", "drop"]
        assert main(args) == 1
        assert capsys.readouterr().out.endswith("(drop):\nNot enough information.\n")

    with subtests.test("no grounded path abstains"):
        out, answer = compile_to(tmp_path / "abstain", "Did PR 420 cause INC-88?")
        assert answer.read_text() == "Not enough information.\n"
        assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 0

    with subtests.test("errors exit 2 and write nothing"):
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
        err_dir = tmp_path / "errors"
        err_dir.mkdir()
        out, answer = err_dir / "c.json", err_dir / "a.txt"
        assert main(["compile", "Why?", "--store", str(err_dir / "no.rl"), "--out", str(out)]) == 2
        args = ["compile", "Why?", "--store", "fixture", "--out", str(out), "--answer", str(answer)]
        assert main([*args, "--answerer", "ollama"]) == 2
        assert list(err_dir.iterdir()) == []
        answer.write_text("{}")
        assert main(["verify", "--answer", str(answer), "--compilation", str(answer)]) == 2
        assert "Traceback" not in capsys.readouterr().err
        for bad in (
            ["compile", "Why?", "--store", "fixture", "--max-tokens", "0"],
            ["compile"],
            [],
        ):
            with pytest.raises(SystemExit) as error:
                main(bad)
            assert error.value.code == 2
