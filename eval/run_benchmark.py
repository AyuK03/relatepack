"""Run the benchmark on a frozen question set (SPEC, "Benchmark protocol").

    uv run python eval/run_benchmark.py D2 --split dev --model qwen2.5:3b --arms A,B,C,D,G,H

Needs Ollama (OLLAMA_HOST, default http://localhost:11434), the dataset's store, its baseline index
(python -m relatepack.baselines index D2) and its committed aliases (eval/make_aliases.py). Raw
replies go to eval/results/raw/ as they arrive; a stopped run resumes. The test split runs only
with --test, under eval/protocol.json, and only once per dataset and model.
"""

import argparse
import json
import os
import sys
import urllib.request

import relate

from relatepack import bench
from relatepack.answer import OPTIONS, Generation, generate
from relatepack.baselines.arms import Sources
from relatepack.baselines.embed import QUERY, embed
from relatepack.baselines.index import check_index
from relatepack.datasets import DATASETS, ROOT
from relatepack.store import open_store

OUT = ROOT / "eval" / "results"
PROTOCOL = ROOT / "eval" / "protocol.json"


def check_protocol(dataset: str, model: str, env: dict) -> None:
    """The test split runs once, under the protocol committed before it (benchmark integrity)."""
    if not PROTOCOL.exists():
        raise SystemExit(
            "no eval/protocol.json: the test split runs only under a committed protocol"
        )
    protocol = json.loads(PROTOCOL.read_text("utf-8"))
    if dataset not in protocol.get("datasets", {}):
        raise SystemExit(f"{dataset} is not in eval/protocol.json: run eval/make_protocol.py first")
    for key in ("questions_sha256", "aliases_sha256", "instruction_sha256"):
        expected = (
            protocol["datasets"][dataset][key] if key != "instruction_sha256" else protocol[key]
        )
        if env[key] != expected:
            raise SystemExit(f"{key} differs from eval/protocol.json; the protocol was fixed first")
    if env["commit"].endswith("-dirty"):
        raise SystemExit("the test split runs only from a clean, committed tree")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("dataset", choices=sorted(DATASETS))
    parser.add_argument("--split", choices=["dev", "test"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--arms", default="A,B,C,D,G,H")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--test", action="store_true", help="confirm a test-split run")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between model calls")
    parser.add_argument("--tag", default="", help="a dev tuning round, such as round1 (D-051)")
    parser.add_argument(
        "--constrained", action="store_true", help="arm G answers in a JSON schema (P12.6)"
    )
    parser.add_argument("--budget", type=int, help="token budget for B, C, G and H (budget curve)")
    args = parser.parse_args(argv)
    dataset = DATASETS[args.dataset]
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    unknown = sorted(set(arms) - set(bench.ARMS))
    if unknown or ("E" in arms and not dataset.full_context):
        raise SystemExit(f"arms not available for {dataset.name}: {unknown or ['E']}")
    bench.require_frozen(dataset)
    aliases_file = ROOT / "eval" / "aliases" / f"{dataset.name.lower()}.json"
    aliases = json.loads(aliases_file.read_text("utf-8"))

    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    host = host if "://" in host else f"http://{host}"
    os.environ["OLLAMA_HOST"] = host
    digests = bench.ollama_models(host)
    if args.model not in digests:
        raise SystemExit(f"{args.model} is not pulled: ollama pull {args.model}")
    env = bench.environment(dataset, args.model, digests)
    env["budget"] = args.budget or bench.BUDGET
    env["timing"] = "unload-each-call"  # D-056: no arm reuses another arm's cached prompt
    env["constrained"] = args.constrained
    if args.budget is not None and not args.tag:
        raise SystemExit("a run at another budget needs a tag, such as budget300")
    if args.split == "test" and args.tag:
        raise SystemExit("the test split runs once, untagged")
    if args.split == "test":
        if not args.test:
            raise SystemExit("the test split runs once: add --test to confirm")
        check_protocol(dataset.name, args.model, env)

    store = open_store(dataset.store)
    chunks = None
    if set(arms) & {"A", "B", "C", "D", "E", "G", "H", "I", "J", "K", "L"}:
        chunks = relate.connect(str(dataset.chunk_store), read_only=True, preview="hybrid-search")
        env["index"] = check_index(dataset, chunks)
    questions = bench.load_questions(dataset, args.split)
    sources = Sources(store, chunks)
    if chunks is not None:
        # Embed every question once, before the answer model loads: with one model in memory
        # (OLLAMA_MAX_LOADED_MODELS=1) a per-question embedding would evict it every time (D-047).
        texts = [q["question"] for q in questions]
        vectors = dict(zip(texts, embed([QUERY + t for t in texts]), strict=True))
        sources = Sources(store, chunks, embedder=vectors.__getitem__)

    def unload() -> None:
        body = json.dumps({"model": args.model, "keep_alive": 0}).encode()
        request = urllib.request.Request(f"{host}/api/generate", body)
        urllib.request.urlopen(request, timeout=60).read()

    def ask(prompt: str, schema: dict | None = None) -> Generation:
        # D-056: unloaded after every call, so no arm starts from another arm's cached prompt.
        # The load time Ollama reports is subtracted from time to first token in the summary.
        generation = generate(prompt, model=args.model, schema=schema)
        unload()
        return generation

    unload()

    try:
        paths = bench.run_arms(
            dataset,
            args.split,
            arms,
            model=args.model,
            runs=args.runs,
            sources=sources,
            aliases=aliases,
            generator=ask,
            out=OUT,
            pause=args.pause,
            tag=args.tag,
            budget=args.budget,
            constrained=args.constrained,
        )
    finally:
        store.close()
        if chunks is not None:
            chunks.close()
    for path in bench.write_summaries(paths, questions, env, args.split, OUT, args.tag):
        print(f"wrote {path.relative_to(ROOT)}")
    print(f"options: {OPTIONS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
