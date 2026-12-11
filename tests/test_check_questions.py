"""Question text passes the checks in eval/check_questions.py, and the eval README shows the result."""

import importlib.util
from pathlib import Path

import pytest
import relate

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_questions", ROOT / "eval" / "check_questions.py"
)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

D2_STORE = ROOT / "data" / "d2_docs.rl"
D2_QUESTIONS = ROOT / "eval" / "questions" / "d2.jsonl"


WORDS = [
    ("Which application flags?", ["which", "app", "flags"]),
    ("The application's flags", ["the", "applications", "flags"]),
    ("Don't stop", ["dont", "stop"]),
]


def test_question_lint_and_counts(subtests):
    for text, expected in WORDS:
        with subtests.test("words", text=text):
            assert checker.words(text) == expected

    with subtests.test("rules catch echo and answers"):
        nodes = {
            "t": {"id": "t", "labels": ["Entity", "Term"], "term": "live read-only", "title": None},
            "p": {
                "id": "p",
                "labels": ["Entity", "Page"],
                "title": "Search by vector similarity",
                "description": "Find the nodes nearest to a query vector with an index",
            },
        }
        for node in nodes.values():
            for field in {*checker.OWN_TEXT_FIELDS, *checker.DERIVED_FROM, "command", "name"}:
                node.setdefault(field, None)

        def ask(question, gold):
            return checker.check({"id": "q", "question": question, "gold_node_ids": [gold]}, nodes)

        assert ask("Searching by vector similarity?", "t").echo == 3
        assert not ask("Searching by vector similarity?", "t").ok
        assert ask("Which page finds nodes near a query vector?", "p").ok
        assert not ask("Where do I find the nodes nearest to a query vector?", "p").ok
        assert ask("What is opening a store read-only called?", "t").term_words == ("only", "read")

    with subtests.test("counts tables are generated and current"):
        readme = checker.README.read_text("utf-8")
        for path in sorted(D2_QUESTIONS.parent.glob("d*.jsonl")):
            questions = checker.load_questions(path)
            dataset = questions[0]["dataset"]
            table = checker.counts(questions, dataset)
            assert (
                checker.with_table(readme, f"{checker.COUNTS}-{dataset.lower()}", table) == readme
            )
            assert table.splitlines()[0].split(" | ")[1:3] == ["Questions", "One-hop"]
            assert f"| {dataset} | {len(questions)} |" in table


@pytest.mark.skipif(
    not D2_STORE.exists(), reason="build D2 first: uv run python -m relatepack.d2 build"
)
def test_d2_questions_pass_and_the_readme_is_current():
    db = relate.connect(str(D2_STORE), read_only=True)
    try:
        results = checker.check_file(D2_QUESTIONS, db)
    finally:
        db.close()
    assert [r.id for r in results if not r.ok] == []
    readme = checker.README.read_text("utf-8")
    assert checker.readme_text(readme, D2_QUESTIONS, results) == readme
