"""The relatepack command.

Exit codes: 0 done; 1 the answer has an unsupported or contradicted sentence; 2 the command could
not run (wrong usage, a missing file or store, no model, or not implemented yet).
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import relate

from relatepack import doctor, view
from relatepack.answer import AnswererUnavailable, ollama_answer, stub_answer
from relatepack.compiler import FORMAT, compile_question
from relatepack.cypher import open_fixture
from relatepack.store import open_store
from relatepack.verifier import verify

PLANNED = {
    "index": "build a store from a vault",
    "bench": "run the benchmark",
    "report": "write the results tables",
}
ANSWERERS = {"stub": stub_answer, "ollama": ollama_answer}


def open_source(store: str) -> relate.Connection:
    """Open the seed fixture in memory, or an existing store read-only."""
    if store == "fixture":
        return open_fixture()
    return open_store(store)


def _compile(args: argparse.Namespace) -> int:
    db = open_source(args.store)
    try:
        compilation = compile_question(db, args.question, max_tokens=args.max_tokens)
    finally:
        db.close()
    data = compilation.to_json()
    answer = ANSWERERS[args.answerer](data) if args.answer else None
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(data["ir"], end="")
    if answer is not None:
        args.answer.write_text(answer, encoding="utf-8")
        print(f"\n{answer}", end="")
    for warning in data["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    written = [str(p) for p in (args.out, args.answer) if p]
    print(f"wrote {' and '.join(written)}", file=sys.stderr)
    return 0


def _verify(args: argparse.Namespace) -> int:
    compilation = json.loads(args.compilation.read_text(encoding="utf-8"))
    if not isinstance(compilation, dict) or compilation.get("format") != FORMAT:
        raise ValueError(f"{args.compilation} is not a compilation in format {FORMAT}")
    report = verify(args.answer.read_text(encoding="utf-8"), compilation)
    if not report.findings:
        raise ValueError(f"{args.answer} has no sentences")
    for finding in report.findings:
        reason = f"{finding.check}: {finding.reason}" if finding.check else finding.reason
        print(f"{finding.verdict:<12}  {finding.sentence}\n{'':<14}{reason}")
    counts = ", ".join(f"{n} {verdict}" for verdict, n in report.counts.items() if n)
    print(f"\nSentences: {counts}  (hash {report.sha256[:12]})")
    print(f"Grounding score: {report.grounding_score:.2f}")
    if args.gate:
        print(f"\nAnswer after the gate ({args.gate}):\n{report.gate(args.gate)}", end="")
    return 0 if report.ok else 1


DEMO_QUESTION = "Which PR caused INC-88?"


def _demo(args: argparse.Namespace) -> int:
    """The quick start in one command: compile, answer (local model if running, else the graph's
    own sentences), then check every sentence against the prompt's facts."""
    db = open_source(args.store)
    try:
        data = compile_question(db, args.question, max_tokens=450).to_json()
    finally:
        db.close()
    print(
        f"Question: {args.question}\n\n1. The prompt RelatePack compiled ({data['used']} of "
        f"{data['budget']} tokens, hash {data['sha256'][:12]}):\n\n{data['ir']}"
    )
    try:
        answer, source = ollama_answer(data), "the local model"
    except AnswererUnavailable:
        answer, source = stub_answer(data), "the graph itself (no model is running)"
    print(f"2. The answer, from {source}:\n\n{answer}")
    report = verify(answer, data)
    print("3. Every sentence checked against the prompt's facts:\n")
    for finding in report.findings:
        print(f"   {finding.verdict:<12} {finding.sentence}")
    print(
        f"\nGrounding score {report.grounding_score:.2f}: the share of sentences the graph supports."
    )
    return 0 if report.ok else 1


def _graph(args: argparse.Namespace) -> int:
    db = open_source(args.store)
    try:
        title = f"{args.store}" + (
            f", {args.hops} hop(s) around {args.around}" if args.around else ""
        )
        text = view.draw(db, title, args.around, args.hops)
    finally:
        db.close()
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(text, end="")
    return 0


def _doctor(args: argparse.Namespace) -> int:
    checks = doctor.run()
    print(doctor.report(checks))
    return 2 if any(c.status == doctor.FAIL for c in checks) else 0


def _positive(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="relatepack", description="Compile small, cited prompts from a Relate graph."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("compile", help="compile a question into a prompt")
    p.add_argument("question")
    p.add_argument("--store", required=True, help="path to a Relate store, or 'fixture'")
    p.add_argument("--max-tokens", type=_positive, default=450, help="default: 450")
    p.add_argument("--out", type=Path, default=Path("compilation.json"), help="compilation file")
    p.add_argument("--answer", type=Path, help="also answer the prompt and write it here")
    p.add_argument("--answerer", choices=sorted(ANSWERERS), default="stub", help="default: stub")
    p.set_defaults(run=_compile)

    p = commands.add_parser("verify", help="check an answer against its compilation")
    p.add_argument("--answer", type=Path, required=True)
    p.add_argument("--compilation", type=Path, required=True)
    p.add_argument(
        "--gate",
        choices=["drop", "flag"],
        help="also print the answer without its failing sentences, or with them marked",
    )
    p.set_defaults(run=_verify)

    p = commands.add_parser("doctor", help="check that this machine can run the README")
    p.set_defaults(run=_doctor)

    p = commands.add_parser("demo", help="ask, answer and check a sample question, offline")
    p.add_argument("--question", default=DEMO_QUESTION)
    p.add_argument("--store", default="fixture", help="default: the seed graph")
    p.set_defaults(run=_demo)

    p = commands.add_parser("graph", help="draw a store, or part of it, as a Mermaid diagram")
    p.add_argument("--store", required=True)
    p.add_argument("--around", help="draw only the nodes near this id")
    p.add_argument("--hops", type=_positive, default=1, help="with --around; default: 1")
    p.add_argument("--out", type=Path, help="write a Markdown file instead of printing")
    p.set_defaults(run=_graph)

    for name, summary in PLANNED.items():
        commands.add_parser(name, help=f"{summary} (not implemented yet)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args, extra = build_parser().parse_known_args(argv)
    if args.command in PLANNED:
        print(f"relatepack {args.command} is not implemented yet", file=sys.stderr)
        return 2
    if extra:
        build_parser().error(f"unrecognized arguments: {' '.join(extra)}")
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError, TypeError, relate.Error, AnswererUnavailable) as error:
        print(f"relatepack: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
