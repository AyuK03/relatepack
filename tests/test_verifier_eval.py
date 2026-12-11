"""The published verifier results are the current ones, and the README shows exactly those."""

import importlib.util
import json
from pathlib import Path

import yaml

from relatepack.verifier import Check, Verdict

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verifier_eval", ROOT / "eval" / "verifier_eval.py")
verifier_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier_eval)


def test_verifier_eval_cases_results_and_readme(subtests):
    with subtests.test("cases cover every check"):
        data = yaml.safe_load(verifier_eval.CASES.read_text(encoding="utf-8"))
        for kind in ("correct", "wrong"):
            assert len(data[kind]) >= 20
            assert {case["check"] for case in data[kind]} == set(Check)
        answers = [
            (c["question"], c["answer"]) for kind in ("correct", "wrong") for c in data[kind]
        ]
        assert len(answers) == len(set(answers))

    with subtests.test("results and readme up to date"):
        results = verifier_eval.run()
        assert verifier_eval.RESULTS.read_text(encoding="utf-8") == verifier_eval.to_text(results)
        readme = verifier_eval.README.read_text(encoding="utf-8")
        assert verifier_eval.with_table(readme, results) == readme

    with subtests.test("no wrong answer is supported"):
        results = json.loads(verifier_eval.RESULTS.read_text(encoding="utf-8"))
        wrong = [c for c in results["cases"] if c["kind"] == "wrong"]
        assert [c["answer"] for c in wrong if c["verdict"] == Verdict.SUPPORTED] == []
