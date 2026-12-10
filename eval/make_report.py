"""Write the benchmark tables from eval/results/*.json into README.md and eval/README.md.

    uv run python eval/make_report.py

README.md shows test-split results only; eval/README.md shows every split, including the dev runs
used for tuning. Every number comes from a result file; nothing is typed by hand. Run with --check
to fail if either README is out of date.
"""

import json
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
MAIN, EVAL = ROOT / "README.md", ROOT / "eval" / "README.md"
MARK = "benchmark-results"


def load(folder: Path = RESULTS) -> list[dict[str, Any]]:
    """Benchmark result files only: each has an arm. (The verifier's results live here too.)"""
    results = [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]
    return [r for r in results if "arm" in r]


def _rate(rate: Mapping[str, Any]) -> str:
    if not rate or not rate.get("n"):
        return "–"
    return f"{rate['k']} of {rate['n']} ({round(100 * rate['rate'])}%)"


def _spread(per_run: Mapping[str, Any]) -> str:
    over = per_run["over_runs"]
    if over["mean"] is None:
        return "–"
    lo, hi = round(100 * over["min"]), round(100 * over["max"])
    return f"{round(100 * over['mean'])}%" + (f" ({lo}–{hi}%)" if lo != hi else "")


def _ms(value: Any) -> str:
    return "–" if value is None else f"{round(value):,} ms"


def table(results: Iterable[Mapping[str, Any]]) -> str:
    """One table per dataset, split and model, one row per arm."""
    groups: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for r in results:
        groups[r["dataset"], r["split"], r.get("tag", ""), r["model"]].append(r)
    if not groups:
        return "No benchmark results yet."
    parts = []
    for (dataset, split, tag, model), rows in sorted(groups.items()):
        label = f"{split} split, {tag}" if tag else f"{split} split"
        first = rows[0]
        s0 = first["summary"]
        parts += [
            (
                f"**{dataset}, {label}, {model}** ({s0['questions']} questions, "
                f"{s0['runs']} runs; {first['machine']['chip']}, {first['machine']['memory_gb']} GB)."
            ),
            "",
            (
                "| Arm | Correct, first run | Mean over runs | Questions that need the chain | "
                "Unanswerable, declined (strict) | Declined or denied (lenient) | "
                "Median prompt tokens | Median time to first token |"
            ),
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for r in sorted(rows, key=lambda r: r["arm"]):
            s = r["summary"]
            parts.append(
                f"| {r['arm']}: {r['arm_name']} | {_rate(s['accuracy']['run1'])} "
                f"| {_spread(s['accuracy'])} | {_rate(s['needs_chain']['run1'])} "
                f"| {_rate(s['negatives']['strict'])} | {_rate(s['negatives']['lenient'])} "
                f"| {s['prompt_tokens']['median']:,} | {_ms(s['ttft_ms_median'])} |"
            )
        parts.append("")
    return "\n".join(parts).rstrip()


def with_table(text: str, body: str) -> str:
    start, end = f"<!-- {MARK}:start -->", f"<!-- {MARK}:end -->"
    before, rest = text.split(start)
    return f"{before}{start}\n{body}\n{end}{rest.split(end)[1]}"


def main(argv: list[str]) -> int:
    results = load()
    updates = {
        MAIN: table(r for r in results if r["split"] == "test"),
        EVAL: table(results),
    }
    stale = []
    for path, body in updates.items():
        text = path.read_text("utf-8")
        new = with_table(text, body)
        if new != text:
            stale.append(path.relative_to(ROOT).as_posix())
            if "--check" not in argv:
                path.write_text(new, "utf-8")
    if "--check" in argv and stale:
        print(f"out of date: {', '.join(stale)}; run uv run python eval/make_report.py")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
