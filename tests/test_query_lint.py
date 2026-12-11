"""Lint: no Cypher statement may use LIMIT without ORDER BY (CONTRIBUTING.md, golden rule 4).

Scans queries/**/*.cypher and the Cypher strings in src/**/*.py. A row LIMIT needs an ORDER BY in
the same clause. The LIMIT inside SEARCH (...) is required by Relate and picks the index's top k,
so there the rule is that the statement sorts its rows afterwards.

Python strings are checked one expression at a time, so keep ORDER BY and LIMIT in the same string.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STRINGS_AND_COMMENTS = re.compile(
    r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`[^`]*`|//[^\n]*|/\*.*?\*/""", re.DOTALL
)
SEARCH_OPEN = re.compile(r"\bSEARCH\s+\w+\s+IN\s*\(", re.IGNORECASE)
LIMIT = re.compile(r"(?<![.$:\w])LIMIT\s+(?=[\d$(]|\w+\s*\()", re.IGNORECASE)
ORDER_BY = re.compile(r"\bORDER\s+BY\b", re.IGNORECASE)
CLAUSE_START = re.compile(
    r"\b(?:MATCH|RETURN|UNWIND|CALL|LIMIT|(?<!STARTS )(?<!ENDS )WITH)\b", re.IGNORECASE
)
# Upper-case keywords, or a lower-case "match (...) return", so ordinary prose is not linted.
LOOKS_LIKE_CYPHER = re.compile(
    r"\b(?:MATCH|RETURN|UNWIND|CALL|WITH)\b|\bLIMIT\s+[\d$]|(?i:\bmatch\b[^;]*\([^;]*\breturn\b)"
)


def _blank(match):
    return " " if match[0].startswith("/") else "''"


def _split_search(statement):
    """Return the statement without its SEARCH (...) bodies, and the offsets where they were."""
    offsets = []
    while opening := SEARCH_OPEN.search(statement):
        depth, end = 1, opening.end()
        while depth and end < len(statement):
            depth += {"(": 1, ")": -1}.get(statement[end], 0)
            end += 1
        statement = statement[: opening.start()] + " " + statement[end:]
        offsets.append(opening.start())
    return statement, offsets


def unsorted_limits(cypher):
    """Return the statements in a Cypher script that limit rows without sorting them."""
    bad = []
    for raw in STRINGS_AND_COMMENTS.sub(_blank, cypher).split(";"):
        statement, searches = _split_search(raw)
        ok = all(ORDER_BY.search(statement, offset) for offset in searches)
        for limit in LIMIT.finditer(statement):
            before = statement[: limit.start()]
            starts = [m.start() for m in CLAUSE_START.finditer(before)]
            ok = ok and bool(ORDER_BY.search(before, starts[-1] if starts else 0))
        if not ok:
            bad.append(" ".join(raw.split()))
    return bad


def _text(node):
    """Text of a string expression, with $_ for interpolated parts; None if it is not a string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_text(part) or "$_" for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text(node.left), _text(node.right)
        if left is not None or right is not None:
            return (left if left is not None else "$_") + (right if right is not None else "$_")
    return None


def cypher_strings(source):
    """Yield (line, text) for each Cypher-looking string in Python source, skipping docstrings."""

    def visit(node):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return
        text = _text(node)
        if text is None:
            for child in ast.iter_child_nodes(node):
                yield from visit(child)
        elif LOOKS_LIKE_CYPHER.search(text):
            yield node.lineno, text

    yield from visit(ast.parse(source))


def test_no_limit_without_order_by():
    problems = []
    for path in sorted((ROOT / "queries").rglob("*.cypher")):
        for statement in unsorted_limits(path.read_text(encoding="utf-8")):
            problems.append(f"{path.relative_to(ROOT)}: {statement}")
    for path in sorted((ROOT / "src").rglob("*.py")):
        for line, text in cypher_strings(path.read_text(encoding="utf-8")):
            for statement in unsorted_limits(text):
                problems.append(f"{path.relative_to(ROOT)}:{line}: {statement}")
    assert not problems, "LIMIT without ORDER BY:\n" + "\n".join(problems)


LINT_CATCHES_UNSORTED_LIMIT = [
    "MATCH (n) RETURN n.id AS id LIMIT 50",
    "match (n) return n limit $k",
    "MATCH (n) RETURN n // ORDER BY n.id\nLIMIT 5",
    "MATCH (n) WHERE n.x = 'ORDER BY' RETURN n LIMIT 5",
    "MATCH (n) WITH n LIMIT 5 RETURN n ORDER BY n.id",
    "MATCH (n) WITH n ORDER BY n.id LIMIT 5 RETURN n LIMIT 3",
    "MATCH (n) RETURN n ORDER BY n.id LIMIT 5; MATCH (m) RETURN m LIMIT 5",
    "MATCH (d) SEARCH d IN (FULLTEXT INDEX t FOR $q LIMIT 3) RETURN d.id",
]


def test_the_lint_itself(subtests):
    """Unsorted limits are caught, sorted or unlimited ones pass, and Python strings are read as Cypher."""
    # Lint catches unsorted limit.
    for cypher in LINT_CATCHES_UNSORTED_LIMIT:
        with subtests.test(cypher=cypher):
            assert len(unsorted_limits(cypher)) == 1

    # Lint accepts sorted or unlimited.
    for cypher in LINT_ACCEPTS_SORTED_OR_UNLIMITED:
        with subtests.test(cypher=cypher):
            assert unsorted_limits(cypher) == []

    # Lint reads python strings.
    for source, expected in LINT_READS_PYTHON_STRINGS:
        with subtests.test(source=source):
            assert sum(len(unsorted_limits(text)) for _, text in cypher_strings(source)) == expected


LINT_ACCEPTS_SORTED_OR_UNLIMITED = [
    "MATCH (n) RETURN n.id AS id",
    "MATCH (n) RETURN n.id AS id ORDER BY id SKIP 5 LIMIT 50",
    "MATCH (n) RETURN n.limit AS x // LIMIT 5",
    "MATCH (n) WHERE n.url = 'http://x' RETURN n.id AS id ORDER BY id LIMIT 5",
    (
        "MATCH (d) SEARCH d IN (COMBINE (VECTOR INDEX v FOR $v LIMIT $k WEIGHT 1.0, "
        "FULLTEXT INDEX t FOR $t LIMIT $k WEIGHT 1.0) USING WRRF WITH CONSTANT 60 LIMIT $k) "
        "SCORE AS score RETURN d.id AS id, score ORDER BY score DESC, id"
    ),
]


LINT_READS_PYTHON_STRINGS = [
    ('Q = "MATCH (n) RETURN n LIMIT 5"', 1),
    ('Q = f"MATCH (n:{label}) RETURN n LIMIT {k}"', 1),
    ('Q = "MATCH (n) RETURN n " + "LIMIT 5"', 1),
    ('Q = base + " LIMIT 5"', 1),
    ('Q = "MATCH (n) RETURN n " "ORDER BY n.id LIMIT 5"', 0),
    ('def f():\n    """MATCH (n) RETURN n LIMIT 5 is wrong."""', 0),
    ('msg = "you may return up to a limit (10) of rows"', 0),
]
