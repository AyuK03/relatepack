"""Check benchmark question text against the store before the questions are frozen.

    uv run python eval/check_questions.py eval/questions/d2.jsonl --store data/d2_docs.rl

Rule A (no title echo): a question shares fewer than 3 consecutive content words with any node's
title, name or term. Stop words are dropped and longer words lose -ing, -es, -ed or -s first.
Rule B (no answer in the question): a question repeats fewer than 6 consecutive words of its gold
node's own text, and a question whose gold is a Term uses no 3+ letter word of that term.
A flag question may name its command and share words with the flag's own name.

Writes the per-question worst values to stdout and exits with 1 if a rule fails. With
--write-readme it also writes two tables into eval/README.md: the question counts by group, split and
needs_chain, and the worst values over the file.
"""

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import relate

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "eval" / "README.md"
CHECKS = "question-checks"
COUNTS = "question-counts"
GROUPS = (
    ("one_hop", "One-hop"),
    ("two_hop", "Two-hop"),
    ("three_four_hop", "Three-to-four-hop"),
    ("policy", "Policy"),
    ("negative", "Negative"),
)
STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "to",
        "in",
        "on",
        "for",
        "and",
        "or",
        "is",
        "it",
        "its",
        "that",
        "this",
        "what",
        "which",
        "who",
        "how",
        "do",
        "does",
        "can",
        "with",
        "from",
        "by",
        "as",
        "at",
        "be",
        "are",
        "was",
        "into",
        "your",
        "you",
        "our",
        "we",
        "i",
        "my",
        "me",
        "one",
    ]
)
TITLE_FIELDS = ("title", "name", "term")
# The D2 build copies a name from these when a node has none (relatepack.d2.NAME_FROM). Such a name
# is a heading or a sentence, not a name, so rule A ignores it.
DERIVED_FROM = ("title", "term", "word", "flag", "heading", "text")
OWN_TEXT_FIELDS = ("title", "name", "term", "short", "summary", "description", "problem")
ECHO_LIMIT = 3  # rule A fails at this many consecutive shared words
ANSWER_LIMIT = 6  # rule B fails at this many


def words(text: str) -> list[str]:
    """Lower-case words of [a-z0-9], apostrophes dropped, "application" read as "app"."""
    found = re.findall(r"[a-z0-9]+", str(text).lower().replace("'", "").replace("’", ""))
    return ["app" if w == "application" else w for w in found]


def stem(word: str) -> str:
    if len(word) > 4:
        for suffix in ("ing", "es", "ed", "s"):
            if word.endswith(suffix):
                return word[: -len(suffix)]
    return word


def content_words(text: str) -> list[str]:
    return [stem(w) for w in words(text) if w not in STOP_WORDS]


def longest_run(a: Sequence[str], b: Sequence[str]) -> int:
    """Return the length of the longest run of consecutive words that both lists contain."""
    best, previous = 0, [0] * (len(b) + 1)
    for x in a:
        current = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                current[j] = previous[j - 1] + 1
                best = max(best, current[j])
        previous = current
    return best


@dataclass(frozen=True)
class Result:
    id: str
    echo: int  # rule A: longest run shared with any node's title, name or term
    echo_node: str
    answer: int  # rule B: longest run of the gold node's own text
    term_words: tuple[str, ...]  # rule B: words of a gold term used in the question

    @property
    def ok(self) -> bool:
        return self.echo < ECHO_LIMIT and self.answer < ANSWER_LIMIT and not self.term_words


def load_nodes(db: relate.Connection) -> dict[str, dict[str, Any]]:
    fields = sorted({*TITLE_FIELDS, *OWN_TEXT_FIELDS, *DERIVED_FROM, "command"})
    rows = db.execute(
        "MATCH (n:Entity) RETURN n.id AS id, labels(n) AS labels, "
        + ", ".join(f"n.{f} AS {f}" for f in fields)
        + " ORDER BY id"
    ).fetchall()
    return {row["id"]: dict(row) for row in rows}


def check(question: Mapping[str, Any], nodes: Mapping[str, Mapping[str, Any]]) -> Result:
    text = question["question"]
    gold = [nodes[i] for i in question["gold_node_ids"]]
    # A flag question may name its command and the flag itself.
    allowed = {g["id"] for g in gold if "Flag" in g["labels"]}
    commands = {g["command"] for g in gold if "Flag" in g["labels"] and g["command"]}
    allowed |= {
        n["id"] for n in nodes.values() if "Command" in n["labels"] and n["word"] in commands
    }

    asked = content_words(text)
    echo, echo_node = 0, ""
    for node_id, node in nodes.items():
        if node_id in allowed:
            continue
        derived = next((node[f] for f in DERIVED_FROM if node.get(f)), None)
        for field in TITLE_FIELDS:
            if field == "name" and node.get("name") == derived:
                continue
            if node.get(field):
                run = longest_run(asked, content_words(node[field]))
                if run > echo:
                    echo, echo_node = run, node_id

    plain = words(text)
    answer = max(
        (
            longest_run(plain, words(g[field]))
            for g in gold
            if g["id"] not in allowed
            for field in OWN_TEXT_FIELDS
            if g.get(field)
        ),
        default=0,
    )
    term_words = tuple(
        sorted(
            {
                w
                for g in gold
                if "Term" in g["labels"] and g.get("term")
                for w in words(g["term"])
                if len(w) >= 3 and w in plain
            }
        )
    )
    return Result(question["id"], echo, echo_node, answer, term_words)


def load_questions(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def check_file(path: Path, db: relate.Connection) -> list[Result]:
    nodes = load_nodes(db)
    return [check(q, nodes) for q in load_questions(path)]


def counts(questions: Sequence[Mapping[str, Any]], dataset: str) -> str:
    """Return the counts table: questions by group, split and needs_chain. A group with no
    questions in the file is left out."""
    groups = [(key, title) for key, title in GROUPS if any(q["group"] == key for q in questions)]

    def n(**match: Any) -> int:
        return sum(all(q[k] == v for k, v in match.items()) for q in questions)

    head = ["Dataset", "Questions", *(t for _, t in groups), "Dev", "Test"]
    head += ["`needs_chain` true", "`needs_chain` false"]
    row = [dataset, len(questions), *(n(group=k) for k, _ in groups), n(split="dev")]
    row += [n(split="test"), n(needs_chain=True), n(needs_chain=False)]
    return "\n".join(
        [
            "| " + " | ".join(head) + " |",
            "|" + " --- |" * len(head),
            "| " + " | ".join(map(str, row)) + " |",
        ]
    )


def summary(results: Iterable[Result], name: str) -> str:
    results = list(results)
    failing = [r.id for r in results if not r.ok]
    return "\n".join(
        [
            (
                "| File | Questions | Longest title echo (fails at 3) "
                "| Longest answer echo (fails at 6) | Term words used | Failing |"
            ),
            "| --- | --- | --- | --- | --- | --- |",
            (
                f"| `{name}` | {len(results)} | {max(r.echo for r in results)} "
                f"| {max(r.answer for r in results)} | {sum(bool(r.term_words) for r in results)} "
                f"| {', '.join(failing) or 'none'} |"
            ),
        ]
    )


def with_table(readme: str, name: str, table: str) -> str:
    """Replace the text between the <!-- name:start --> and <!-- name:end --> markers."""
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    before, rest = readme.split(start)
    return f"{before}{start}\n{table}\n{end}{rest.split(end)[1]}"


def readme_text(readme: str, questions_path: Path, results: Sequence[Result]) -> str:
    """Return the eval README with both generated tables brought up to date."""
    name = questions_path.resolve().relative_to(ROOT).as_posix()
    questions = load_questions(questions_path)
    dataset = questions[0]["dataset"] if questions else questions_path.stem.upper()
    suffix = dataset.lower()  # one pair of tables per dataset
    readme = with_table(readme, f"{COUNTS}-{suffix}", counts(questions, dataset))
    return with_table(readme, f"{CHECKS}-{suffix}", summary(results, name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("questions", type=Path)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--write-readme", action="store_true", help="update eval/README.md")
    args = parser.parse_args(argv)
    db = relate.connect(str(args.store), read_only=True)
    try:
        results = check_file(args.questions, db)
    finally:
        db.close()
    for r in results:
        mark = "ok  " if r.ok else "FAIL"
        terms = f" term words: {', '.join(r.term_words)}" if r.term_words else ""
        print(f"{mark} {r.id}  echo={r.echo} ({r.echo_node})  answer={r.answer}{terms}")
    if args.write_readme:
        README.write_text(readme_text(README.read_text("utf-8"), args.questions, results), "utf-8")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
