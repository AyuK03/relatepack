"""The benchmark: run each arm on frozen questions, keep every raw reply, and summarise.

eval/run_benchmark.py is the command. The rules are fixed before results are seen and are the same
for every arm (D-039 to D-041, D-047): one shared instruction, the same model options, gold aliases
committed beforehand, no LLM judge. Raw replies are appended as they arrive, so a stopped run
resumes where it left off.
"""

import hashlib
import json
import platform
import statistics
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

from relatepack.abstention import Reply
from relatepack.answer import (
    CITATIONS,
    NUM_CTX,
    OPTIONS,
    SHARED_INSTRUCTION,
    STRUCTURE,
    Generation,
    answer_schema,
    from_structured,
    graph_draft,
    prompt_for,
)
from relatepack.ask import LABELS, answer_compilation
from relatepack.baselines import arms as baseline
from relatepack.baselines.embed import EMBED_MODEL
from relatepack.compiler import compile_question
from relatepack.datasets import FROZEN, ROOT, Dataset
from relatepack.scoring import score_reply
from relatepack.search import HybridSearch
from relatepack.verifier import ABSTENTION, FAILING, Verdict, verify

BUDGET = 450  # RelatePack's token budget; arm C is cut to the same
ARMS = {
    "A": "Vector top-8",
    "B": "Relate hybrid search top-8",
    "C": "Two-hop dump at the same budget",
    "D": "Vector top-8 plus one hop",
    "E": "Full context",
    "G": "RelatePack",
    "H": "RelatePack with verifier gate",
    "I": "Graph draft, no model",
    "J": "RelatePack without constrained output",
    "K": "RelatePack app (ask)",
    "L": "RelatePack app with one retry",
}
Generator = Callable[..., Generation]  # (prompt, schema=None) -> Generation


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_questions(dataset: Dataset, split: str) -> list[dict[str, Any]]:
    lines = dataset.questions.read_text("utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    return [q for q in questions if split == "all" or q["split"] == split]


def require_frozen(dataset: Dataset) -> str:
    """Return the question file's SHA-256, or refuse a file that is not frozen (hard rule)."""
    rel = dataset.questions.relative_to(ROOT).as_posix()
    if rel not in FROZEN:
        raise SystemExit(f"{rel} is not frozen: no arm may run on it (P7.2)")
    digest = sha256_file(dataset.questions)
    if digest != FROZEN[rel]:
        raise SystemExit(f"{rel} has changed since it was frozen")
    return digest


@dataclass(frozen=True)
class Prepared:
    """One arm's prompt for one question, and what went into it."""

    prompt: str
    node_ids: tuple[str, ...]
    prepare_ms: float  # retrieval or compile time, before the model is called
    compilation: dict[str, Any] | None = None  # arms G and H


def prepare(
    arm: str,
    question: str,
    sources: baseline.Sources,
    budget: int | None = None,
    constrained: bool = False,
) -> Prepared:
    """With a budget (the budget curve), B is also cut to it; G, H and C always have one."""
    started = time.perf_counter()
    fixed = budget or BUDGET
    search = HybridSearch(sources.chunks, sources.embedder) if sources.chunks else None
    if arm in ("G", "H"):
        compilation = compile_question(
            sources.store, question, max_tokens=fixed, search=search
        ).to_json()
        ms = (time.perf_counter() - started) * 1000
        context = f"{CITATIONS}\n\n{compilation['ir']}"
        if constrained:  # P12.6: arm G answers in the schema; J never does
            context += f"\n\n{STRUCTURE}"
        return Prepared(
            prompt_for(context, question), tuple(compilation["anchors"]), ms, compilation
        )
    make = {
        "A": baseline.vector_top_k,
        "B": baseline.hybrid_top_k,
        "D": baseline.vector_plus_one_hop,
        "E": baseline.full_context,
    }
    if arm == "C":
        context = baseline.two_hop_dump(sources, question, budget=fixed)
    elif arm == "B" and budget is not None:
        context = baseline.hybrid_top_k(sources, question, budget=budget)
    else:
        context = make[arm](sources, question)
    ms = (time.perf_counter() - started) * 1000
    return Prepared(prompt_for(context.text, question), context.node_ids, ms)


def raw_path(out: Path, dataset: str, split: str, model: str, arm: str, tag: str = "") -> Path:
    """A tag names a tuning round (D-051), so each round keeps its own files."""
    name = model.replace(":", "-").replace("/", "-")
    return out / "raw" / f"{dataset.lower()}-{split}{'-' + tag if tag else ''}-{name}-{arm}.jsonl"


def read_raw(path: Path) -> list[dict[str, Any]]:
    """The replies recorded so far. A line cut off when a run was stopped is skipped, so that
    question is asked again on resume."""
    if not path.exists():
        return []
    rows = []
    for line in path.read_text("utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def run_arms(
    dataset: Dataset,
    split: str,
    arms: Sequence[str],
    *,
    model: str,
    runs: int,
    sources: baseline.Sources,
    aliases: Mapping[str, Sequence[str]],
    generator: Generator,
    out: Path,
    progress: Callable[[str], None] = print,
    pause: float = 0.0,
    tag: str = "",
    budget: int | None = None,
    constrained: bool = False,
) -> dict[str, Path]:
    """Ask every question with every arm, runs times. Order: run, then question, then arm, so no
    prompt follows itself and only a question's first run is timed (D-047)."""
    questions = load_questions(dataset, split)
    paths = {arm: raw_path(out, dataset.name, split, model, arm, tag) for arm in arms}
    done = {arm: {(r["id"], r["run"]) for r in read_raw(p)} for arm, p in paths.items()}
    for p in paths.values():
        p.parent.mkdir(parents=True, exist_ok=True)
    total = runs * len(questions) * len(arms)
    count = 0
    for run in range(1, runs + 1):
        for q in questions:
            asked: dict[str, tuple[Prepared, Generation]] = {}
            compiled: dict[str, Prepared] = {}
            for arm in arms:
                count += 1
                if (q["id"], run) in done[arm]:
                    continue
                if arm in ("K", "L"):
                    if "G_strict" not in compiled:
                        compiled["G_strict"] = (
                            compiled["G"]
                            if "G" in compiled and constrained
                            else prepare("G", q["question"], sources, budget, True)
                        )
                    prepared = compiled["G_strict"]

                    def app_answerer(comp: Mapping[str, Any], prompt_text: str) -> Generation:
                        gen = generator(prompt_text, schema=answer_schema(comp))
                        if pause:
                            time.sleep(pause)
                        return gen

                    ask_res = answer_compilation(
                        prepared.compilation,
                        app_answerer,
                        retry=1 if arm == "L" else 0,
                        names_db=sources.store,
                    )
                    details = ask_res.details
                    status_code = ask_res.status["code"]
                    if status_code in ("not_enough_information", "needs_clarification"):
                        reply = f"{ABSTENTION}."
                    else:
                        kept = [
                            f["sentence"]
                            for f in details["findings"]
                            if f["verdict"] not in FAILING
                        ]
                        reply = "\n".join(kept or [f"{ABSTENTION}."]) + "\n"
                    findings = details["findings"]
                    verdicts = {
                        str(v): sum(f["verdict"] == str(v) for f in findings) for v in Verdict
                    }
                    grounding = (
                        sum(f["verdict"] == str(Verdict.SUPPORTED) for f in findings)
                        / len(findings)
                        if findings
                        else (1.0 if status_code == "not_enough_information" else 0.0)
                    )
                    prompt_tokens = details.get("prompt_tokens", 0)
                    output_tokens = details.get("output_tokens", 0)
                    record: dict[str, Any] = {
                        "id": q["id"],
                        "run": run,
                        "arm": arm,
                        "reply": reply,
                        "grounding_score": grounding,
                        "verdicts": verdicts,
                        "status": prepared.compilation["status"],
                        "status_code": status_code,
                        "answer_source": details.get("answer_source", "graph"),
                        "removed": len(details["removed"]),
                        "retries": details["retries"],
                        "compile_sha256": prepared.compilation["sha256"],
                        "score": str(score_reply(reply, q, aliases)),
                        "prompt_sha256": sha256_text(prepared.prompt),
                        "prompt_tokens": prompt_tokens,
                        "output_tokens": output_tokens,
                        "ttft_ms": details.get("ttft_ms", 0.0),
                        "load_ms": details.get("load_ms", 0.0),
                        "total_ms": details.get("total_ms", 0.0),
                        "prepare_ms": round(prepared.prepare_ms, 2),
                        "context_nodes": list(prepared.node_ids),
                        "truncated": prompt_tokens >= NUM_CTX,
                    }
                    with paths[arm].open("a", encoding="utf-8") as f:
                        if f.tell() and not paths[arm].read_bytes().endswith(b"\n"):
                            f.write("\n")
                        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                    progress(f"[{count}/{total}] run {run} {q['id']} {arm}: {record['score']}")
                    continue
                base = "G" if arm in ("H", "I") else arm
                if arm == "I":  # P12.5: the graph's own answer, no model call
                    if "G" not in compiled:
                        compiled["G"] = prepare("G", q["question"], sources, budget, constrained)
                    prepared = compiled["G"]
                    draft = graph_draft(prepared.compilation)
                    generation = Generation(draft, "graph", 0, 0, 0.0, 0.0, 0.0)
                else:
                    if base not in asked:
                        if base not in compiled:
                            # J is G's free-text prompt; G is constrained when asked (P12.6).
                            kind, strict = ("G", False) if base == "J" else (base, constrained)
                            compiled[base] = prepare(kind, q["question"], sources, budget, strict)
                        prompt = compiled[base].prompt
                        schema = None
                        if base == "G" and constrained:
                            schema = answer_schema(compiled[base].compilation)
                        asked[base] = (compiled[base], generator(prompt, schema=schema))
                        if pause:
                            time.sleep(pause)  # lets a laptop cool between model calls
                    prepared, generation = asked[base]
                reply = generation.text
                if base == "G" and constrained and arm != "I":
                    reply = from_structured(generation.text, prepared.compilation)
                record: dict[str, Any] = {
                    "id": q["id"],
                    "run": run,
                    "arm": arm,
                    "reply": reply,
                }
                if prepared.compilation is not None:
                    report = verify(reply, prepared.compilation)
                    if arm == "H":
                        reply = report.gate("drop")
                        record["reply"] = reply
                    record["grounding_score"] = report.grounding_score
                    record["verdicts"] = report.counts
                    record["status"] = prepared.compilation["status"]
                    record["compile_sha256"] = prepared.compilation["sha256"]
                record["score"] = str(score_reply(reply, q, aliases))
                record.update(
                    prompt_sha256=sha256_text(prepared.prompt),
                    prompt_tokens=generation.prompt_tokens,
                    output_tokens=generation.output_tokens,
                    ttft_ms=generation.ttft_ms,
                    load_ms=generation.load_ms,
                    total_ms=generation.total_ms,
                    prepare_ms=round(prepared.prepare_ms, 2),
                    context_nodes=list(prepared.node_ids),
                    truncated=generation.prompt_tokens >= NUM_CTX,
                )
                with paths[arm].open("a", encoding="utf-8") as f:
                    if f.tell() and not paths[arm].read_bytes().endswith(b"\n"):
                        f.write("\n")  # after a line cut off by a stop
                    f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                progress(f"[{count}/{total}] run {run} {q['id']} {arm}: {record['score']}")
    return paths


def _rate(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None}


def _mean_range(values: Sequence[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "min": None, "max": None}
    return {"mean": round(statistics.mean(values), 4), "min": min(values), "max": max(values)}


def summarise(rows: Iterable[Mapping[str, Any]], questions: Sequence[Mapping[str, Any]]) -> dict:
    """Every metric of one arm, with counts beside rates (D-039, D-040). Rates are per run, then
    the mean and range over runs."""
    by_id = {q["id"]: q for q in questions}
    rows = [r for r in rows if r["id"] in by_id]
    runs = sorted({r["run"] for r in rows})

    def per_run(test: Callable[[Mapping[str, Any]], bool], keep: Callable) -> dict[str, Any]:
        rates, first = [], None
        for run in runs:
            chosen = [r for r in rows if r["run"] == run and keep(by_id[r["id"]])]
            k = sum(test(r) for r in chosen)
            first = first or _rate(k, len(chosen))
            rates.append(k / len(chosen) if chosen else 0.0)
        return {"run1": first or _rate(0, 0), "over_runs": _mean_range(rates)}

    def positive(q: Mapping[str, Any]) -> bool:
        return not q["expects_abstain"]

    def correct(r: Mapping[str, Any]) -> bool:
        neg = by_id[r["id"]]["expects_abstain"]
        return r["score"] == (Reply.ABSTAIN if neg else Reply.CORRECT)

    groups = sorted({q["group"] for q in questions})
    first_run = [r for r in rows if r["run"] == (runs[0] if runs else 1)]
    negatives = [r for r in first_run if by_id[r["id"]]["expects_abstain"]]
    pos_rows = [r for r in first_run if not by_id[r["id"]]["expects_abstain"]]

    def abstention(kinds: set[str]) -> dict[str, Any]:
        said = [r for r in first_run if r["score"] in kinds]
        right = [r for r in said if by_id[r["id"]]["expects_abstain"]]
        hit = [r for r in negatives if r["score"] in kinds]
        return {
            "precision": _rate(len(right), len(said)),
            "recall": _rate(len(hit), len(negatives)),
        }

    tokens = [r["prompt_tokens"] for r in first_run]
    # Time to first token without the model's load time, which Ollama reports (D-056).
    ttft = [max(0.0, r["ttft_ms"] - r.get("load_ms", 0.0)) for r in first_run]
    summary: dict[str, Any] = {
        "questions": len(questions),
        "runs": len(runs),
        "accuracy": per_run(correct, lambda q: True),
        "positive_accuracy": per_run(correct, positive),
        "by_group": {g: per_run(correct, lambda q, g=g: q["group"] == g) for g in groups},
        "needs_chain": per_run(correct, lambda q: q.get("needs_chain") is True),
        "negatives": {
            "strict": _rate(sum(r["score"] == Reply.ABSTAIN for r in negatives), len(negatives)),
            "lenient": _rate(
                sum(r["score"] in (Reply.ABSTAIN, Reply.DENY) for r in negatives), len(negatives)
            ),
            "deny": sum(r["score"] == Reply.DENY for r in negatives),
        },
        "false_abstentions": sum(r["score"] in (Reply.ABSTAIN, Reply.DENY) for r in pos_rows),
        "abstention_strict": abstention({Reply.ABSTAIN}),
        "abstention_lenient": abstention({Reply.ABSTAIN, Reply.DENY}),
        "prompt_tokens": {
            "median": statistics.median(tokens) if tokens else None,
            "mean": round(statistics.mean(tokens), 1) if tokens else None,
            "max": max(tokens, default=None),
        },
        "ttft_ms_median": statistics.median(ttft) if ttft else None,
        "prepare_ms_median": statistics.median([r["prepare_ms"] for r in first_run])
        if first_run
        else None,
        "truncated": sum(bool(r["truncated"]) for r in rows),
    }
    grounded = [r["grounding_score"] for r in first_run if "grounding_score" in r]
    if grounded:
        summary["grounding_score_mean"] = round(statistics.mean(grounded), 4)
        summary["no_grounded_path"] = sum(r.get("status") != "GROUNDED" for r in first_run)
    if any("status_code" in r for r in first_run):
        summary["status_counts"] = {
            code: {
                "count": len(group := [r for r in first_run if r.get("status_code") == code]),
                "correct": sum(correct(r) for r in group),
            }
            for code in LABELS
        }
    return summary


def ollama_models(host: str) -> dict[str, str]:
    """Model name to digest, from the server."""
    import urllib.request

    with urllib.request.urlopen(f"{host}/api/tags", timeout=5) as response:
        return {m["name"]: m["digest"] for m in json.load(response)["models"]}


def machine() -> dict[str, str]:
    def sysctl(key: str) -> str:
        try:
            out = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True, check=True)
            return out.stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return ""

    memory = sysctl("hw.memsize")
    return {
        "chip": sysctl("machdep.cpu.brand_string") or platform.processor(),
        "memory_gb": str(round(int(memory) / 2**30)) if memory.isdigit() else "",
        "os": f"{platform.system()} {platform.mac_ver()[0] or platform.release()}",
    }


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return ""


def environment(dataset: Dataset, model: str, digests: Mapping[str, str]) -> dict[str, Any]:
    return {
        "dataset": dataset.name,
        "questions_sha256": sha256_file(dataset.questions),
        "aliases_sha256": sha256_file(ROOT / "eval" / "aliases" / f"{dataset.name.lower()}.json"),
        "instruction_sha256": sha256_text(SHARED_INSTRUCTION),
        "model": model,
        "model_digest": digests.get(model, ""),
        "embed_model_digest": digests.get(f"{EMBED_MODEL}:latest", ""),
        "options": OPTIONS,
        "budget": BUDGET,
        "relate_db": version("relate-db"),
        "commit": git_commit(),
        "machine": machine(),
    }


def write_summaries(
    paths: Mapping[str, Path],
    questions: Sequence[Mapping[str, Any]],
    env: Mapping[str, Any],
    split: str,
    out: Path,
    tag: str = "",
) -> list[Path]:
    written = []
    for arm, raw in sorted(paths.items()):
        result = {
            "arm": arm,
            "arm_name": ARMS[arm],
            "split": split,
            "tag": tag,
            **env,
            "raw": raw.relative_to(ROOT).as_posix() if raw.is_relative_to(ROOT) else str(raw),
            "summary": summarise(read_raw(raw), questions),
        }
        path = out / raw.name.replace(".jsonl", ".json")
        path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8")
        written.append(path)
    return written
