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

from relatepack import adapters, doctor, view
from relatepack.answer import AnswererUnavailable, default_model, ollama_answer, stub_answer
from relatepack.compiler import FORMAT, compile_question
from relatepack.cypher import open_fixture
from relatepack.search import search_for
from relatepack.verifier import verify

ANSWERERS = {"stub": stub_answer, "ollama": ollama_answer}


def open_source(store: str) -> relate.Connection:
    """Open the seed fixture in memory, a store read-only, or a markdown vault (P4.4)."""
    if store == "fixture":
        return open_fixture()
    return adapters.open_source(store)


def _compile(args: argparse.Namespace) -> int:
    db = open_source(args.store)
    search, note = search_for(args.store, args.question)
    try:
        compilation = compile_question(db, args.question, max_tokens=args.max_tokens, search=search)
    finally:
        db.close()
        if search is not None:
            search.chunks.close()
    data = compilation.to_json()
    if note:
        data["warnings"].append(note)
    answer = ANSWERERS[args.answerer](data) if args.answer else None
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(data["ir"], end="")
    if data.get("prevention") and data["prevention"]["links"] is not None:
        links = data["prevention"]["links"]
        found = "; ".join(f"{s} {r} {d}" for s, r, d in links) or "none: another route remains"
        print(
            f"prevention points ({data['prevention']['cause']} to {data['prevention']['effect']}): {found}"
        )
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


def _ask(args: argparse.Namespace) -> int:
    """One question to one checked answer (docs/INTEGRATION_PLAN.md, W5)."""
    from relatepack.ask import ask, render_text

    result = ask(
        args.question,
        args.store,
        model=args.model,
        endpoint=args.endpoint,
        max_tokens=args.max_tokens,
        retry=args.retry,
        use_model=not args.no_model,
    )
    if args.json:
        print(json.dumps(result.to_json(), indent=2, ensure_ascii=False))
    else:
        print(render_text(result), end="")
    return 0


def _serve(args: argparse.Namespace) -> int:
    """RelatePack as a local server for chat apps and programs (W6)."""
    from relatepack.ask import Asker, AskWorker
    from relatepack.serve import make_server

    asker = AskWorker(
        lambda: Asker(
            args.store,
            model=args.model,
            endpoint=args.upstream,
            max_tokens=args.max_tokens,
            retry=args.retry,
            use_model=not args.no_model,
        )
    )
    model = (args.model or default_model()) if asker.has_model else "graph"
    server = make_server(asker, host=args.host, port=args.port, upstream=args.upstream, model=model)
    host, port = server.server_address[:2]
    print(
        f"RelatePack on http://{host}:{port} (store: {args.store}; answers from "
        f"{model if asker.has_model else 'the graph only'}). "
        f"Chat apps: base URL http://{host}:{port}/v1, model relatepack-{model}. Ctrl+C stops.",
        file=sys.stderr,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        asker.close()
    return 0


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


def _model_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--model", help="model name; default: RELATEPACK_MODEL or qwen2.5:3b")
    p.add_argument("--max-tokens", type=_positive, default=450, help="default: 450")
    p.add_argument(
        "--retry", type=int, choices=[0, 1], default=0, help="one corrective retry; default: 0"
    )
    p.add_argument("--no-model", action="store_true", help="answer from the graph only")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="relatepack", description="Compile small, cited prompts from a Relate graph."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("ask", help="ask a question and get one checked answer")
    p.add_argument("question")
    p.add_argument(
        "--store", default="fixture", help="a Relate store or vault; default: the seed graph"
    )
    _model_options(p)
    p.add_argument("--endpoint", help="an OpenAI-compatible server, e.g. http://localhost:11434/v1")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p.set_defaults(run=_ask)

    p = commands.add_parser(
        "serve", help="run RelatePack as a local server for chat apps and programs"
    )
    p.add_argument(
        "--store", default="fixture", help="a Relate store or vault; default: the seed graph"
    )
    _model_options(p)
    p.add_argument(
        "--upstream", help="the OpenAI-compatible model server, e.g. http://localhost:11434/v1"
    )
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(run=_serve)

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

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args, extra = build_parser().parse_known_args(argv)
    if extra:
        build_parser().error(f"unrecognized arguments: {' '.join(extra)}")
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError, TypeError, relate.Error, AnswererUnavailable) as error:
        print(f"relatepack: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
