"""Build a dataset's baseline index: uv run python -m relatepack.baselines index D2"""

import argparse
import sys

from relatepack.baselines.index import build_index
from relatepack.datasets import DATASETS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m relatepack.baselines")
    parser.add_argument("command", choices=["index"])
    parser.add_argument("dataset", choices=sorted(DATASETS))
    args = parser.parse_args(argv)
    dataset = DATASETS[args.dataset]

    def progress(done: int, total: int) -> None:
        print(f"\rembedded {done}/{total} chunks", end="", file=sys.stderr, flush=True)

    info = build_index(dataset, progress=progress)
    print(f"\nwrote {dataset.chunk_store}: {info}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
