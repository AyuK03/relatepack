"""Write eval/protocol.json: the rules a test-split run must match, fixed before it runs.

    uv run python eval/make_protocol.py D2

It records the answer instruction's hash, and for each dataset the frozen questions' and the
committed aliases' hashes. Commit it, then record that commit in DECISIONS.md as the method freeze;
eval/run_benchmark.py --test refuses to run if anything differs.
"""

import json
import sys

from relatepack import bench
from relatepack.answer import SHARED_INSTRUCTION
from relatepack.datasets import DATASETS, ROOT

PROTOCOL = ROOT / "eval" / "protocol.json"


def protocol(names: list[str]) -> dict:
    datasets = {}
    for name in names:
        dataset = DATASETS[name]
        aliases = ROOT / "eval" / "aliases" / f"{name.lower()}.json"
        datasets[name] = {
            "questions_sha256": bench.require_frozen(dataset),
            "aliases_sha256": bench.sha256_file(aliases),
        }
    return {"instruction_sha256": bench.sha256_text(SHARED_INSTRUCTION), "datasets": datasets}


def main(argv: list[str]) -> int:
    current = json.loads(PROTOCOL.read_text("utf-8")) if PROTOCOL.exists() else {"datasets": {}}
    new = protocol(argv or ["D2"])
    current["instruction_sha256"] = new["instruction_sha256"]
    current["datasets"].update(new["datasets"])
    PROTOCOL.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n", "utf-8")
    print(f"wrote {PROTOCOL.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
