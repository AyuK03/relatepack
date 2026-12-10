"""Generate the gold aliases for a question file from its store (D-039), for committing.

    uv run python eval/make_aliases.py D2

Writes eval/aliases/<dataset>.json: every gold id of the file, with the names a reply may use for it.
The file is committed before any arm runs; changing it afterwards needs a DECISIONS entry and a
rescore of every arm.
"""

import json
import sys
from pathlib import Path

from relatepack.datasets import DATASETS
from relatepack.scoring import node_aliases
from relatepack.store import open_store

ROOT = Path(__file__).resolve().parents[1]


def aliases_for(dataset: str) -> dict[str, list[str]]:
    ds = DATASETS[dataset]
    questions = [json.loads(line) for line in ds.questions.read_text("utf-8").splitlines() if line]
    ids = sorted({g for q in questions for g in q["gold_node_ids"]})
    db = open_store(ds.store)
    try:
        rows = db.execute(
            "UNWIND $ids AS i MATCH (n:Entity {id: i}) "
            "RETURN n.id AS id, labels(n) AS labels, properties(n) AS props ORDER BY id",
            {"ids": ids},
        ).fetchall()
    finally:
        db.close()
    found = {
        r["id"]: node_aliases(next(x for x in r["labels"] if x != "Entity"), dict(r["props"]))
        for r in rows
    }
    missing = sorted(set(ids) - set(found))
    if missing:
        raise SystemExit(f"gold ids missing from {ds.store}: {', '.join(missing)}")
    return found


def main(argv: list[str]) -> int:
    for dataset in argv or ["D2"]:
        path = ROOT / "eval" / "aliases" / f"{dataset.lower()}.json"
        path.write_text(
            json.dumps(aliases_for(dataset), indent=1, ensure_ascii=False) + "\n", "utf-8"
        )
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
