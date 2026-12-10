"""Rescore committed raw replies after an alias or scoring rule changes (D-039).

    uv run python eval/rescore.py D2

The replies are never touched: only each reply's score, recomputed with the current aliases and
rules, and the summaries made from them. Every changed score is printed, old and new, so both sets
of numbers can be recorded in DECISIONS.md.
"""

import json
import sys

from relatepack import bench
from relatepack.datasets import DATASETS, ROOT
from relatepack.scoring import score_reply


def rescore(dataset_name: str) -> list[str]:
    dataset = DATASETS[dataset_name]
    aliases_file = ROOT / "eval" / "aliases" / f"{dataset_name.lower()}.json"
    aliases = json.loads(aliases_file.read_text("utf-8"))
    questions = {q["id"]: q for q in bench.load_questions(dataset, "all")}
    changes = []
    for path in sorted(bench_results(dataset_name)):
        result = json.loads(path.read_text("utf-8"))
        raw = ROOT / result["raw"]
        rows = bench.read_raw(raw)
        for row in rows:
            new = str(score_reply(row["reply"], questions[row["id"]], aliases))
            if new != row["score"]:
                changes.append(f"{raw.name} {row['id']} run {row['run']}: {row['score']} -> {new}")
                row["score"] = new
        text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        raw.write_text(text, "utf-8")
        split = [q for q in questions.values() if q["split"] == result["split"]]
        result["summary"] = bench.summarise(rows, split)
        result["aliases_sha256"] = bench.sha256_file(aliases_file)
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return changes


def bench_results(dataset_name: str):
    for path in (ROOT / "eval" / "results").glob(f"{dataset_name.lower()}-*.json"):
        if "arm" in json.loads(path.read_text("utf-8")):
            yield path


def main(argv: list[str]) -> int:
    for name in argv or ["D2"]:
        changes = rescore(name)
        print("\n".join(changes) or f"{name}: no score changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
