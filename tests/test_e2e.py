"""The walking skeleton (MS1): question, compile, stub answer, verify, through the command line."""

import json
import subprocess
import sys

import pytest
import relate

from relatepack.cli import PLANNED, main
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


@pytest.mark.parametrize("case", CASES)
def test_question_to_verdicts(case, tmp_path, capsys):
    question, header, proof = CASES[case]
    out, answer = compile_to(tmp_path / "1", question)
    data = json.loads(out.read_text())
    assert {k: data[k] for k in header} == header
    assert data["status"] == "GROUNDED"
    assert data["used"] <= data["budget"] == 450
    edges = [f"{e['src']} {e['rel']} {e['dst']}" for e in data["edges"] if e["part"] == "proof"]
    assert edges == proof
    assert data["stats"]["python_fallbacks"] == 0
    assert data["ir"] in capsys.readouterr().out

    assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 0
    printed = capsys.readouterr().out
    verdicts = [line.split()[0] for line in printed.splitlines() if "[N" in line]
    assert verdicts == ["SUPPORTED"] * len(proof)
    assert data["sha256"][:12] in printed

    again = compile_to(tmp_path / "2", question)
    assert json.loads(again[0].read_text())["sha256"] == data["sha256"]
    assert again[0].read_bytes() == out.read_bytes()
    assert again[1].read_bytes() == answer.read_bytes()


def test_hash_is_the_same_in_a_new_process(tmp_path):
    question = CASES["causal"][0]
    out, _ = compile_to(tmp_path, question)
    other = tmp_path / "other.json"
    command = [
        sys.executable,
        "-c",
        "import sys; from relatepack.cli import main; sys.exit(main())",
    ]
    command += ["compile", question, "--store", "fixture", "--out", str(other)]
    subprocess.run(command, check=True, capture_output=True, env={"PYTHONHASHSEED": "7"})
    assert other.read_bytes() == out.read_bytes()


def test_a_store_on_disk_gives_the_same_prompt_and_is_not_changed(tmp_path):
    store = tmp_path / "seed.rl"
    db = relate.connect(str(store))
    run_script(db, FIXTURE.read_text(encoding="utf-8"))
    db.close()
    before = store.read_bytes()
    question = CASES["causal"][0]
    from_disk, _ = compile_to(tmp_path / "disk", question, store)
    from_memory, _ = compile_to(tmp_path / "memory", question)
    assert from_disk.read_bytes() == from_memory.read_bytes()
    assert store.read_bytes() == before


def test_a_wrong_answer_fails(tmp_path, capsys):
    out, answer = compile_to(tmp_path, CASES["causal"][0])
    answer.write_text("jwt_ttl [N950] modified pr-412 [N570]. The cache is fine [N000].")
    assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 1
    printed = capsys.readouterr().out
    assert "UNSUPPORTED" in printed
    assert "CONTRADICTED" in printed
    assert "Grounding score: 0.00" in printed
    args = ["verify", "--answer", str(answer), "--compilation", str(out), "--gate", "drop"]
    assert main(args) == 1
    assert capsys.readouterr().out.endswith("(drop):\nNot enough information.\n")


def test_no_grounded_path_abstains(tmp_path):
    out, answer = compile_to(tmp_path, "Did PR 420 cause INC-88?")
    assert answer.read_text() == "Not enough information.\n"
    assert main(["verify", "--answer", str(answer), "--compilation", str(out)]) == 0


@pytest.mark.parametrize("command", PLANNED)
def test_planned_commands_exit_2(command, capsys):
    assert main([command]) == 2
    assert main([command, "--any", "argument"]) == 2
    assert "not implemented" in capsys.readouterr().err


def test_errors_exit_2_and_write_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    out, answer = tmp_path / "c.json", tmp_path / "a.txt"
    assert main(["compile", "Why?", "--store", str(tmp_path / "no.rl"), "--out", str(out)]) == 2
    args = ["compile", "Why?", "--store", "fixture", "--out", str(out), "--answer", str(answer)]
    assert main([*args, "--answerer", "ollama"]) == 2
    assert list(tmp_path.iterdir()) == []
    answer.write_text("{}")
    assert main(["verify", "--answer", str(answer), "--compilation", str(answer)]) == 2
    assert "Traceback" not in capsys.readouterr().err
    for bad in (["compile", "Why?", "--store", "fixture", "--max-tokens", "0"], ["compile"], []):
        with pytest.raises(SystemExit) as error:
            main(bad)
        assert error.value.code == 2
