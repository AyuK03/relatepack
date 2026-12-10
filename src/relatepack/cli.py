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

from relatepack import doctor
from relatepack.answer import AnswererUnavailable, ollama_answer, stub_answer
from relatepack.compiler import FORMAT, compile_question
from relatepack.cypher import open_fixture
from relatepack.store import open_store
from relatepack.verifier import verify

PLANNED = {
    "index": "build a store from a vault",
    "bench": "run the benchmark",
    "report": "write the results tables",
    "demo": "compile, answer and verify a sample question",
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
