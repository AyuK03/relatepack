"""Measure the verifier on the answers in verifier_cases.yaml.

    uv run python eval/verifier_eval.py

Writes eval/results/verifier_seed.json and the table between the verifier-results markers in
README.md. It needs no model and gives the same files on every run.
"""

import hashlib
import json
import re
from importlib.metadata import version
from pathlib import Path
from typing import Any

import yaml

from relatepack.compiler import compile_question, store_aliases
from relatepack.cypher import FIXTURE, open_fixture
from relatepack.verifier import FAILING, Check, Verdict, Verifier

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "eval" / "verifier_cases.yaml"
RESULTS = ROOT / "eval" / "results" / "verifier_seed.json"
README = ROOT / "README.md"
START, END = "<!-- verifier-results:start -->", "<!-- verifier-results:end -->"
TITLES = {
    Check.ID_EXISTS: "ID exists",
    Check.RELATION: "Relation type and direction",
    Check.TIME_ORDER: "Time order",
    Check.VALUES: "Values and numbers",
    Check.SUPERSESSION: "Supersession",
    Check.COVERAGE: "Coverage",
    Check.ABSTENTION: "Abstention",
}


def run() -> dict[str, Any]:
    """Verify every case and count the outcomes per check."""
    data = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    db = open_fixture()
    try:
        aliases = store_aliases(db)
        compilations = {
            key: compile_question(db, question, max_tokens=data["max_tokens"]).to_json()
            for key, question in data["questions"].items()
        }
    finally:
        db.close()
    verifiers = {key: Verifier(compilation) for key, compilation in compilations.items()}
    cases = []
    for kind in ("correct", "wrong"):
        for case in data[kind]:
            answer = re.sub(r"\{([^}]+)\}", lambda m: f"[{aliases[m[1]]}]", case["answer"])
            (finding,) = verifiers[case["question"]].verify(answer).findings
            expected = Verdict(case["verdict"]) if kind == "wrong" else Verdict.SUPPORTED
            # An uncited claim cannot be refuted: UNDETERMINED is the right verdict for it.
            caught = finding.verdict in FAILING or finding.verdict is expected
            cases.append(
                {
                    "kind": kind,
                    "check": str(Check(case["check"])),
                    "question": data["questions"][case["question"]],
                    "answer": answer,
                    "expected": str(expected),
                    "verdict": str(finding.verdict),
                    "reason": finding.reason,
                    "detected" if kind == "wrong" else "rejected": caught
                    if kind == "wrong"
                    else finding.verdict in FAILING,
                }
            )
    for verifier in verifiers.values():
        verifier.close()

    def rates(check: str | None) -> dict[str, Any]:
        chosen = [c for c in cases if check in (None, c["check"])]
        wrong = [c for c in chosen if c["kind"] == "wrong"]
        correct = [c for c in chosen if c["kind"] == "correct"]
        detected, rejected = sum(c["detected"] for c in wrong), sum(c["rejected"] for c in correct)
        return {
            "wrong": len(wrong),
            "detected": detected,
            "expected_verdict": sum(c["verdict"] == c["expected"] for c in wrong),
            "detection_rate": round(detected / len(wrong), 4),
            "correct": len(correct),
            "falsely_rejected": rejected,
            "false_rejection_rate": round(rejected / len(correct), 4),
            "left_undetermined": sum(c["verdict"] == Verdict.UNDETERMINED for c in correct),
        }

    return {
        "dataset": "seed graph (synthetic)",
        "relate_db": version("relate-db"),
        "cases_sha256": hashlib.sha256(CASES.read_bytes()).hexdigest(),
        "graph_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "total": rates(None),
        "checks": {str(check): rates(check) for check in Check},
        "cases": cases,
    }


def table(results: dict[str, Any]) -> str:
    """Render the README table."""
    lines = [
        "| Check | Wrong answers detected | Correct answers rejected | Correct answers left undetermined |",
        "| --- | --- | --- | --- |",
    ]
    rows = [(TITLES[check], results["checks"][check]) for check in Check]
    for title, r in [*rows, ("**All**", results["total"])]:
        lines.append(
            f"| {title} | {r['detected']} of {r['wrong']} ({r['detection_rate']:.0%}) "
            f"| {r['falsely_rejected']} of {r['correct']} ({r['false_rejection_rate']:.0%}) "
            f"| {r['left_undetermined']} |"
        )
    return "\n".join(lines)


def with_table(readme: str, results: dict[str, Any]) -> str:
    before, rest = readme.split(START)
    return f"{before}{START}\n{table(results)}\n{END}{rest.split(END)[1]}"


def to_text(results: dict[str, Any]) -> str:
    return json.dumps(results, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    results = run()
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(to_text(results), encoding="utf-8")
    README.write_text(with_table(README.read_text(encoding="utf-8"), results), encoding="utf-8")
    print(table(results))
    for case in results["cases"]:
        if case["verdict"] != case["expected"]:
            print(f"{case['kind']}: {case['verdict']}, not {case['expected']}: {case['answer']}")


if __name__ == "__main__":
    main()
