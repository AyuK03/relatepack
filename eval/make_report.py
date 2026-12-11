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
UNLOAD_EACH_CALL = "unload-each-call"  # D-056
CURVE_MARK = "budget-curve"
CURVE_SVG = ROOT / "docs" / "budget-curve.svg"
CURVE_ARMS = {"B": "#2a6fdb", "C": "#c77c02", "G": "#1a9e5c"}  # colour-blind-safe trio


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


KIND = {"D1": "engineering incident questions", "D2": "documentation questions"}
STATUS_LABELS = (
    ("grounded", "Confirmed"),
    ("partly_grounded", "Likely"),
    ("not_enough_information", "Couldn't establish"),
    ("needs_clarification", "Which one did you mean?"),
)
FRACTIONS = (
    (0.1, "a tenth"),
    (0.2, "a fifth"),
    (0.25, "a quarter"),
    (1 / 3, "a third"),
    (0.5, "half"),
)


def _share(ratio: float) -> str:
    """A ratio in words: a simple fraction when it is close to one, else a percentage."""
    word = next((w for f, w in FRACTIONS if abs(ratio - f) <= 0.1 * f), None)
    return f"about {word}" if word else f"{round(100 * ratio)}%"


def verdict(dataset: str, rows: list[Mapping[str, Any]]) -> str:
    """One plain sentence: accuracy beside prompt size, RelatePack against the best other arm."""
    by_arm = {r["arm"]: r["summary"] for r in rows}
    # D-066: a constrained G can decline through a JSON field, so the fair comparison with the
    # baselines is J, the same prompt as free text.
    ours = "J" if any(r.get("constrained") for r in rows) and "J" in by_arm else "G"
    if ours not in by_arm or len(by_arm) < 2:
        return ""
    g = by_arm[ours]
    candidates = [(a, s) for a, s in by_arm.items() if a not in ("G", "H", "I", "J", "K", "L")]
    if not candidates:
        return ""
    best_arm, best = max(candidates, key=lambda x: (x[1]["accuracy"]["run1"]["k"], x[0]))
    gk, bk, n = g["accuracy"]["run1"]["k"], best["accuracy"]["run1"]["k"], g["questions"]
    size = _share(g["prompt_tokens"]["median"] / best["prompt_tokens"]["median"])
    name = next(r["arm_name"] for r in rows if r["arm"] == best_arm)
    kind = KIND.get(dataset, "these questions")
    if bk > gk:
        return (
            f"On {kind}, {name} ({best_arm}) answers more ({bk} of {n} against {gk}), while "
            f"RelatePack's prompts are {size} of the size."
        )
    return (
        f"On {kind}, RelatePack answers {gk} of {n} against {bk} for {name} ({best_arm}), "
        f"with prompts {size} of the size."
    )


def status_table(rows: Iterable[Mapping[str, Any]]) -> str:
    """Status counts and correct answers for arms K and L (first run)."""
    app_rows = [
        r
        for r in sorted(rows, key=lambda r: r["arm"])
        if r["arm"] in ("K", "L") and r["summary"].get("status_counts")
    ]
    if not app_rows:
        return ""
    lines = [
        "| Arm | " + " | ".join(label for _, label in STATUS_LABELS) + " |",
        "| --- | " + " | ".join("---" for _ in STATUS_LABELS) + " |",
    ]
    for r in app_rows:
        counts = r["summary"]["status_counts"]
        cells = [
            f"{counts[code]['count']} ({counts[code]['correct']} correct)"
            for code, _ in STATUS_LABELS
        ]
        lines.append(f"| {r['arm']}: {r['arm_name']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def table(results: Iterable[Mapping[str, Any]]) -> str:
    """One table per dataset, split and model, one row per arm."""
    groups: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for r in results:
        if r.get("tag", "").startswith("budget"):
            continue  # shown once, in the budget curve
        groups[r["dataset"], r["split"], r.get("tag", ""), r["model"]].append(r)
    if not groups:
        return "No benchmark results yet."
    parts = []
    for (dataset, split, tag, model), rows in sorted(groups.items()):
        label = f"{split} split, {tag}" if tag else f"{split} split"
        first = rows[0]
        s0 = first["summary"]
        commit = first.get("commit", "")[:7] or "unknown"
        parts += [
            (
                f"**{dataset}, {label}, {model}** ({s0['questions']} questions, "
                f"{s0['runs']} runs; {first['machine']['chip']}, {first['machine']['memory_gb']} GB; "
                f"method commit `{commit}`)."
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
        if any(r["arm"] == "D" and r.get("timing") != UNLOAD_EACH_CALL for r in rows):
            parts.append(
                "\nArm D's time to first token here is too low: its prompt begins with arm A's "
                "chunks, which the model server still had cached. Runs after D-056 unload the "
                "model after every call."
            )
        if any(r.get("constrained") for r in rows):
            parts.append(
                "\nArm G answers in a JSON schema and can decline by setting a field, while the other "
                "arms must write the exact phrase, which makes G's strict decline rate easier to reach. "
                "Arm J, the same prompt as free text, is the fair comparison with the baselines; read "
                "the strict and lenient columns side by side (D-066)."
            )
        if split == "test" and (line := verdict(dataset, rows)):
            parts.append(f"\n{line}")
        if statuses := status_table(rows):
            parts.extend(["", statuses])
        parts.append("")
    return "\n".join(parts).rstrip()


def curve_points(results: Iterable[Mapping[str, Any]]) -> dict[str, list[tuple[int, float, Any]]]:
    """Arm to (budget, accuracy, median prompt tokens), from dev runs tagged budgetNNN."""
    points: dict[str, list[tuple[int, float, Any]]] = defaultdict(list)
    for r in results:
        tag = r.get("tag", "")
        if r["split"] == "dev" and tag.startswith("budget") and r["arm"] in CURVE_ARMS:
            s = r["summary"]
            rate = s["accuracy"]["run1"]["rate"] or 0.0
            points[r["arm"]].append(
                (int(tag.removeprefix("budget")), rate, s["prompt_tokens"]["median"])
            )
    return {arm: sorted(v) for arm, v in sorted(points.items())}


def curve_table(points: Mapping[str, list[tuple[int, float, Any]]]) -> str:
    if not points:
        return "No budget-curve runs yet."
    budgets = sorted({b for v in points.values() for b, *_ in v})
    head = "| Arm | " + " | ".join(f"{b} tokens" for b in budgets) + " |"
    rows = [head, "|" + " --- |" * (len(budgets) + 1)]
    for arm, values in points.items():
        by = {b: (a, m) for b, a, m in values}
        cells = [f"{round(100 * by[b][0])}% ({by[b][1]:,})" if b in by else "–" for b in budgets]
        rows.append(f"| {arm} | " + " | ".join(cells) + " |")
    return "\n".join(rows) + "\n\nEach cell: share correct on the first run (median prompt tokens)."


def curve_svg(points: Mapping[str, list[tuple[int, float, Any]]]) -> str:
    """A plain SVG line chart, one line per arm, no plotting library. The x axis is the median
    number of prompt tokens the model actually read, not the budget asked for: an arm whose prompt
    does not shrink with the budget shows that honestly."""
    w, h, left, right, top, bottom = 560, 320, 56, 96, 20, 44
    sizes = [float(m) for v in points.values() for *_, m in v if m is not None] or [1200.0]
    step = 300 if max(sizes) > 900 else 150
    ticks = list(range(0, int(max(sizes)) + step, step))
    lo, hi = 0.0, float(ticks[-1])

    def x(b: float) -> float:
        return left + (b - lo) / ((hi - lo) or 1) * (w - left - right)

    def y(a: float) -> float:
        return top + (1 - a) * (h - top - bottom)

    out = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            'font-family="sans-serif" font-size="12" role="img" '
            'aria-label="Accuracy against prompt size">'
        ),
        f'<rect width="{w}" height="{h}" fill="white"/>',
    ]
    for tick in (0, 0.25, 0.5, 0.75, 1):
        out.append(
            f'<line x1="{left}" x2="{w - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="#ddd"/>'
        )
        out.append(
            f'<text x="{left - 6}" y="{y(tick) + 4:.1f}" text-anchor="end">{round(tick * 100)}%</text>'
        )
    for tick in ticks:
        out.append(
            f'<text x="{x(tick):.1f}" y="{h - bottom + 16}" text-anchor="middle">{tick}</text>'
        )
    out.append(
        f'<text x="{(left + w - right) / 2}" y="{h - 8}" text-anchor="middle">Median prompt tokens the model read</text>'
    )
    for i, (arm, values) in enumerate(points.items()):
        colour = CURVE_ARMS[arm]
        line = " ".join(f"{x(m):.1f},{y(a):.1f}" for _, a, m in values)
        out.append(f'<polyline points="{line}" fill="none" stroke="{colour}" stroke-width="2.5"/>')
        out += [
            f'<circle cx="{x(m):.1f}" cy="{y(a):.1f}" r="3.5" fill="{colour}"/>'
            for _, a, m in values
        ]
        ly = top + 16 + 20 * i
        out.append(
            f'<line x1="{w - right + 12}" x2="{w - right + 30}" y1="{ly}" y2="{ly}" stroke="{colour}" stroke-width="2.5"/>'
        )
        out.append(f'<text x="{w - right + 36}" y="{ly + 4}">{arm}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def with_table(text: str, body: str, mark: str = MARK) -> str:
    start, end = f"<!-- {mark}:start -->", f"<!-- {mark}:end -->"
    before, rest = text.split(start)
    return f"{before}{start}\n{body}\n{end}{rest.split(end)[1]}"


def main(argv: list[str]) -> int:
    results = load()
    updates = {
        MAIN: table(r for r in results if r["split"] == "test"),
        EVAL: table(results),
    }
    points = curve_points(results)
    stale = []
    svg = curve_svg(points) if points else None
    if svg is not None and (not CURVE_SVG.exists() or CURVE_SVG.read_text("utf-8") != svg):
        stale.append(CURVE_SVG.relative_to(ROOT).as_posix())
        if "--check" not in argv:
            CURVE_SVG.write_text(svg, "utf-8")
    for path, body in updates.items():
        text = path.read_text("utf-8")
        new = with_table(text, body)
        if path == EVAL:
            new = with_table(new, curve_table(points), CURVE_MARK)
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
