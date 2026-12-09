"""Every gold id in eval/questions/ exists in its dataset's store, so a typo cannot reach the benchmark.

Each question is checked against the store its `dataset` names: the ids in `gold_node_ids`,
`gold_chain` and `gold_rule` must be nodes, each step of `gold_chain` must be a relationship in either
direction, and each `gold_prevention` link must be a relationship of that type, in that direction.
"""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pytest
import relate

from relatepack import d2
from relatepack.cypher import open_fixture
from relatepack.store import open_store

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_DIR = ROOT / "eval" / "questions"
D1_STORE = ROOT / "data" / "eng_vault.rl"


def load_questions(folder: Path = QUESTIONS_DIR) -> list[dict[str, Any]]:
    items = []
    for path in sorted(folder.glob("*.json")) + sorted(folder.glob("*.jsonl")):
        text = path.read_text("utf-8")
        if path.suffix == ".jsonl":
            items += [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            items += json.loads(text)
    return items


def gold_problems(questions: Iterable[Mapping[str, Any]], db: relate.Connection) -> list[str]:
    """Return one line per gold id or link that the store does not have."""
    questions = list(questions)
    ids = set()
    for q in questions:
        ids |= {
            *q["gold_node_ids"],
            *q["gold_chain"],
            *([q["gold_rule"]] if q["gold_rule"] else []),
        }
        if isinstance(q["gold_prevention"], list):
            ids |= {i for src, _, dst in q["gold_prevention"] for i in (src, dst)}
    rows = db.execute(
        "UNWIND $ids AS id MATCH (n:Entity {id: id}) RETURN n.id AS id ORDER BY id",
        {"ids": sorted(ids)},
    ).fetchall()
    known = {row["id"] for row in rows}
    pairs = set()
    for q in questions:
        pairs |= set(zip(q["gold_chain"], q["gold_chain"][1:], strict=False))
    rows = db.execute(
        "UNWIND $pairs AS pair MATCH (a:Entity {id: pair[0]})-[r]-(b:Entity {id: pair[1]}) "
        "RETURN DISTINCT a.id AS a, b.id AS b, type(r) AS rel, startNode(r) = a AS forward "
        "ORDER BY a, b, rel",
        {"pairs": sorted(map(list, pairs))},
    ).fetchall()
    linked = {(r["a"], r["b"]) for r in rows}
    directed = {(r["a"], r["rel"], r["b"]) for r in rows if r["forward"]}
    directed |= {(r["b"], r["rel"], r["a"]) for r in rows if not r["forward"]}
    link_rows = db.execute(
        "UNWIND $links AS link MATCH (a:Entity {id: link[0]})-[r]->(b:Entity {id: link[2]}) "
        "WHERE type(r) = link[1] RETURN DISTINCT a.id AS a, type(r) AS rel, b.id AS b ORDER BY a",
        {
            "links": sorted(
                list(link)
                for q in questions
                if isinstance(q["gold_prevention"], list)
                for link in q["gold_prevention"]
            )
        },
    ).fetchall()
    directed |= {(r["a"], r["rel"], r["b"]) for r in link_rows}

    problems = []
    for q in questions:
        name = f"{q['id']} ({q['dataset']})"
        for field in ("gold_node_ids", "gold_chain"):
            problems += [
                f"{name}: {field} has unknown id {i!r}" for i in q[field] if i not in known
            ]
        if q["gold_rule"] and q["gold_rule"] not in known:
            problems.append(f"{name}: gold_rule has unknown id {q['gold_rule']!r}")
        for a, b in zip(q["gold_chain"], q["gold_chain"][1:], strict=False):
            if {a, b} <= known and (a, b) not in linked:
                problems.append(f"{name}: gold_chain has no relationship between {a!r} and {b!r}")
        if isinstance(q["gold_prevention"], list):
            for link in q["gold_prevention"]:
                if tuple(link) not in directed:
                    problems.append(f"{name}: gold_prevention link {link} is not in the store")
    return problems


def question(**fields: Any) -> dict[str, Any]:
    base = {
        "id": "t-1",
        "dataset": "seed",
        "split": "dev",
        "group": "causal",
        "question": "Which PR caused INC-88?",
        "gold_node_ids": ["pr-412"],
        "expects_abstain": False,
        "gold_chain": ["pr-412", "cfg-jwt-ttl", "svc-cache", "svc-checkout", "INC-88"],
        "gold_prevention": [["pr-412", "MODIFIED", "cfg-jwt-ttl"]],
        "gold_rule": "ADR-009",
        "as_of": "2026-11-29T03:00:00Z",
        "notes": "",
    }
    return base | fields


@pytest.fixture(scope="module")
def seed():
    db = open_fixture()
    yield db
    db.close()


def test_correct_gold_ids_pass(seed):
    assert gold_problems([question()], seed) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"gold_node_ids": ["pr-421"]}, "gold_node_ids has unknown id 'pr-421'"),
        ({"gold_chain": ["pr-412", "jwt_ttl"]}, "gold_chain has unknown id 'jwt_ttl'"),
        (
            {"gold_chain": ["pr-412", "svc-cache"]},
            "no relationship between 'pr-412' and 'svc-cache'",
        ),
        ({"gold_rule": "ADR-9"}, "gold_rule has unknown id 'ADR-9'"),
        ({"gold_prevention": [["cfg-jwt-ttl", "MODIFIED", "pr-412"]]}, "is not in the store"),
        ({"gold_prevention": [["pr-412", "READS", "cfg-jwt-ttl"]]}, "is not in the store"),
    ],
)
def test_typos_are_found(seed, change, problem):
    (found,) = gold_problems([question(**change)], seed)
    assert problem in found


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    """The store for each dataset that questions use, or the reason it is missing."""
    opened: dict[str, relate.Connection | str] = {}
    datasets = {q["dataset"] for q in load_questions()}
    if "D1" in datasets:
        opened["D1"] = open_store(D1_STORE) if D1_STORE.exists() else f"{D1_STORE} is not built"
    if "D2" in datasets:
        path = tmp_path_factory.mktemp("d2") / "d2_docs.rl"
        d2.build(store=path)
        opened["D2"] = open_store(path)
    yield opened
    for db in opened.values():
        if not isinstance(db, str):
            db.close()


def test_committed_questions_name_ids_that_exist(stores):
    questions = load_questions()
    if not questions:
        pytest.skip("no questions are committed yet")
    problems = []
    for dataset in sorted({q["dataset"] for q in questions}):
        db = stores.get(dataset)
        if db is None or isinstance(db, str):
            pytest.fail(f"cannot check {dataset} questions: {db or 'no store for this dataset'}")
        problems += gold_problems([q for q in questions if q["dataset"] == dataset], db)
    assert problems == [], "\n".join(problems)
