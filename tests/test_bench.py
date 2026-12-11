"""The benchmark, offline: baseline arms, alias scoring, raw replies, resuming and the summary."""

import json
import re
from dataclasses import replace

import pytest
import relate
from conftest import fake_vector

from relatepack import bench
from relatepack.abstention import Reply
from relatepack.answer import NUM_CTX, Generation
from relatepack.baselines import arms as baseline
from relatepack.baselines.index import check_index
from relatepack.cypher import FIXTURE
from relatepack.scoring import names, node_aliases, score_reply
from relatepack.search import search_words
from relatepack.tokens import count_tokens

ALIASES_AND_MATCHING = [
    ("Flag", {"flag": "--to-snapshot-format"}, "Use --to-snapshot-format json.", True),
    ("Flag", {"flag": "--to-snapshot-format"}, "Set the to snapshot format option.", False),
    ("Flag", {"flag": "--check"}, "Run relate upgrade --checkout.", False),
    ("Command", {"id": "command:pull", "word": "pull"}, "Run `relate pull`.", True),
    ("Command", {"id": "command:pull", "word": "pull"}, "Pulling is slow.", False),
    (
        "Page",
        {"title": "Script the CLI", "url": "https://x/docs/guides/cli/scripting"},
        "See guides/cli/scripting.",
        True,
    ),
    (
        "Page",
        {"title": "Script the CLI", "url": "https://x/docs/guides/cli/scripting"},
        "The 'Script the CLI' guide.",
        True,
    ),
    (
        "Page",
        {"title": "Search", "url": "https://x/docs/reference/cypher/search"},
        "Use full-text search.",
        False,
    ),
    (
        "Page",
        {"title": "Search", "url": "https://x/docs/reference/cypher/search"},
        "See reference/cypher/search.",
        True,
    ),
    (
        "Section",
        {"heading": "Schema procedures", "anchor": "schema-procedures"},
        "Under schema-procedures.",
        True,
    ),
    ("Term", {"term": "live read-only"}, "It is called Live Read Only mode.", True),
    (
        "CookbookRecipe",
        {"title": "Trace it", "url": "https://x/cookbook/blast"},
        "The cookbook/blast recipe.",
        True,
    ),
]


def test_aliases_and_scoring(subtests):
    for label, props, reply, named in ALIASES_AND_MATCHING:
        with subtests.test("alias matching", label=label):
            assert names(reply, node_aliases(label, {"id": "x", **props})) is named

    aliases = {"pr-412": ["pr-412"], "team-a": ["team-a"]}
    pos = {"question": "Which PR?", "gold_node_ids": ["pr-412"], "expects_abstain": False}
    both = {**pos, "gold_node_ids": ["pr-412", "team-a"]}
    neg = {"question": "Which PR added GraphQL?", "gold_node_ids": [], "expects_abstain": True}
    score_cases = [
        ("pos correct", "PR pr-412 [N1] did.", pos, Reply.CORRECT),
        ("partial gold wrong", "PR pr-412 did.", both, Reply.WRONG),
        ("pos abstain", "Not enough information.", pos, Reply.ABSTAIN),
        ("neg deny", "GraphQL is not supported.", neg, Reply.DENY),
        ("neg hallucinated", "PR pr-500 added it.", neg, Reply.HALLUCINATED),
    ]
    for case, reply, q, expected in score_cases:
        with subtests.test("score_reply", case=case):
            assert score_reply(reply, q, aliases) == expected


def test_baseline_arms_and_index(bench_dataset, bench_sources, tmp_path, monkeypatch, subtests):
    with subtests.test("baseline arms"):
        sources = bench_sources
        question = "Which PR caused INC-88?"
        a = baseline.vector_top_k(sources, question)
        assert len(a.node_ids) == baseline.TOP_K and a.text.startswith("Context:\n[1] ")
        b = baseline.hybrid_top_k(sources, question)
        assert len(b.node_ids) == baseline.TOP_K and "INC-88" in b.node_ids
        small = baseline.hybrid_top_k(sources, question, budget=80)
        assert 0 < len(small.node_ids) < len(b.node_ids) and count_tokens(small.text) <= 80
        assert small.node_ids == b.node_ids[: len(small.node_ids)]
        c = baseline.two_hop_dump(sources, question, budget=120)
        assert c.node_ids[0] == "INC-88" and "INC-88 RESOLVED_BY pr-415" in c.text
        assert len(baseline.two_hop_dump(sources, question, budget=2000).node_ids) > len(c.node_ids)
        no_index = baseline.Sources(sources.store, None)
        assert baseline.two_hop_dump(no_index, "Hello there?", budget=120).node_ids == ()
        assert baseline.two_hop_dump(sources, "Hello there?", budget=120).node_ids
        d = baseline.vector_plus_one_hop(sources, question)
        assert d.node_ids == a.node_ids and "Linked facts:" in d.text
        e = baseline.full_context(sources, question)
        assert set(a.node_ids) < set(e.node_ids)
        assert search_words("Which PR caused INC-88?") == "pr caused inc 88"

    with subtests.test("index refuses stale store"):
        ds, chunk_store = bench_dataset
        db = relate.connect(str(chunk_store), read_only=True)
        try:
            assert check_index(ds, db)["model"] == "fake"
            other = replace(ds, store=FIXTURE.parent / "missing.rl")
            with pytest.raises(FileNotFoundError):
                check_index(other, db)
        finally:
            db.close()

    with subtests.test("index build resumes from cache"):
        from relatepack.baselines import index
        from relatepack.baselines.chunks import read_chunks

        monkeypatch.setattr(index, "BATCH", 4)
        ds, _ = bench_dataset
        db = relate.connect(str(ds.store), read_only=True)
        chunks = read_chunks(db)
        db.close()
        cache, calls = tmp_path / "v.jsonl", []

        def flaky(texts):
            calls.append(len(texts))
            if len(calls) == 2:
                raise RuntimeError("stopped")
            return [fake_vector(t) for t in texts]

        with pytest.raises(RuntimeError):
            index.cached_vectors(chunks, cache, flaky, "fake", pause=0)
        with cache.open("a") as f:
            f.write('{"key": "cut')
        vectors = index.cached_vectors(chunks, cache, flaky, "fake", pause=0)
        assert vectors == [fake_vector(c.text) for c in chunks]
        assert len(chunks) > 8 and sum(calls[2:]) == len(chunks) - 4
        calls.clear()
        assert (
            index.cached_vectors(chunks, cache, flaky, "fake", pause=0) == vectors and calls == []
        )


def stub_model(prompt: str, schema=None) -> Generation:
    """Names pr-412 when the context has it, abstains otherwise; counts words as tokens."""
    question = prompt.rsplit("Question: ", 1)[1]
    if "GraphQL" in question:
        text = "Checkout-api does not support GraphQL.\n"
    elif "pr-412" in prompt and "caused" in question:
        text = "PR pr-412 caused INC-88.\n"
    else:
        text = "Not enough information.\n"
    return Generation(text, "stub", len(prompt.split()), 5, 10.0, 20.0, 0.0)


def test_run_arms_and_timing(bench_dataset, bench_sources, tmp_path, subtests):
    with subtests.test("run arms writes raw replies, resumes, and summarises"):
        ds, sources = bench_dataset[0], bench_sources
        aliases = {"pr-412": ["pr-412"], "team-payments": ["team-payments"]}
        calls = []

        def generator(prompt, schema=None):
            calls.append(prompt)
            return stub_model(prompt, schema)

        kwargs = {
            "model": "stub:1",
            "runs": 2,
            "sources": sources,
            "aliases": aliases,
            "out": tmp_path,
        }
        arms = ["A", "C", "G", "H", "I"]
        paths = bench.run_arms(
            ds, "dev", arms, generator=generator, progress=lambda _: None, **kwargs
        )
        assert len(calls) == 2 * 3 * 3
        drafts = bench.read_raw(paths["I"])
        assert {r["prompt_tokens"] for r in drafts} == {0} and len(drafts) == 6
        rows = bench.read_raw(paths["G"])
        assert [(r["id"], r["run"]) for r in rows][:3] == [("q-1", 1), ("q-2", 1), ("q-3", 1)]
        assert {r["score"] for r in rows if r["id"] == "q-1"} == {"CORRECT"}
        assert all("grounding_score" in r and r["prompt_tokens"] < NUM_CTX for r in rows)
        bench.run_arms(ds, "dev", arms, generator=generator, progress=lambda _: None, **kwargs)
        assert len(calls) == 18
        lines = paths["A"].read_text().splitlines(keepends=True)
        paths["A"].write_text("".join(lines[:-1]) + lines[-1][:20])
        bench.run_arms(ds, "dev", arms, generator=generator, progress=lambda _: None, **kwargs)
        assert len(calls) == 19 and len(bench.read_raw(paths["A"])) == 6
        summary = bench.summarise(rows, bench.load_questions(ds, "dev"))
        assert summary["runs"] == 2
        assert summary["accuracy"]["run1"] == {"k": 1, "n": 3, "rate": 0.3333}
        assert summary["needs_chain"]["run1"]["k"] == 1
        assert summary["negatives"] == {
            "strict": {"k": 0, "n": 1, "rate": 0.0},
            "lenient": {"k": 1, "n": 1, "rate": 1.0},
            "deny": 1,
        }
        assert summary["false_abstentions"] == 1
        assert summary["abstention_lenient"]["recall"]["k"] == 1

    with subtests.test("ttft leaves out model load time"):
        q = [{"id": "q", "group": "one_hop", "expects_abstain": False, "needs_chain": None}]
        row = {"id": "q", "run": 1, "score": "CORRECT", "prompt_tokens": 10, "prepare_ms": 1.0}
        rows = [{**row, "ttft_ms": 900.0, "load_ms": 700.0, "truncated": False}]
        assert bench.summarise(rows, q)["ttft_ms_median"] == 200.0
        old = [{**row, "ttft_ms": 900.0, "truncated": False}]
        assert bench.summarise(old, q)["ttft_ms_median"] == 900.0


def test_frozen_questions_and_protocol(bench_dataset, tmp_path, monkeypatch, subtests):
    with subtests.test("only frozen questions run"):
        ds, _ = bench_dataset
        with pytest.raises(SystemExit, match="not frozen"):
            bench.require_frozen(
                replace(ds, questions=bench.ROOT / "eval" / "questions" / "x.jsonl")
            )

    with subtests.test("test split runs only under protocol"):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "rb", bench.ROOT / "eval" / "run_benchmark.py"
        )
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        protocol = {
            "instruction_sha256": "i",
            "datasets": {"D2": {"questions_sha256": "q", "aliases_sha256": "a"}},
        }
        env = {
            "questions_sha256": "q",
            "aliases_sha256": "a",
            "instruction_sha256": "i",
            "commit": "abc",
        }
        monkeypatch.setattr(runner, "PROTOCOL", tmp_path / "protocol.json")
        with pytest.raises(SystemExit, match="no eval/protocol.json"):
            runner.check_protocol("D2", "m", env)
        (tmp_path / "protocol.json").write_text(json.dumps(protocol))
        runner.check_protocol("D2", "m", env)
        with pytest.raises(SystemExit, match="aliases_sha256 differs"):
            runner.check_protocol("D2", "m", {**env, "aliases_sha256": "changed"})
        with pytest.raises(SystemExit, match="clean, committed tree"):
            runner.check_protocol("D2", "m", {**env, "commit": "abc-dirty"})
        with pytest.raises(SystemExit, match="not in eval/protocol.json"):
            runner.check_protocol("D1", "m", env)


def test_report_tables_and_verdict(bench_dataset, bench_sources, tmp_path, subtests):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "make_report", bench.ROOT / "eval" / "make_report.py"
    )
    report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(report)

    with subtests.test("report tables come from result files"):
        assert report.main(["--check"]) == 0
        ds = bench_dataset[0]
        aliases = {"pr-412": ["pr-412"], "team-payments": ["team-payments"]}
        paths = bench.run_arms(
            ds,
            "dev",
            ["G"],
            model="stub:1",
            runs=1,
            sources=bench_sources,
            aliases=aliases,
            generator=stub_model,
            out=tmp_path,
            progress=lambda _: None,
        )
        env = {"dataset": "T", "model": "stub:1", "machine": {"chip": "M", "memory_gb": "16"}}
        bench.write_summaries(paths, bench.load_questions(ds, "dev"), env, "dev", tmp_path)
        text = report.table(report.load(tmp_path))
        assert (
            "**T, dev split, stub:1** (3 questions, 1 runs; M, 16 GB; method commit `unknown`)."
            in text
        )
        assert (
            "| G: RelatePack | 1 of 3 (33%) | 33% | 1 of 1 (100%) | 0 of 1 (0%) | 1 of 1 (100%) |"
            in text
        )

    with subtests.test("budget curve from tagged dev runs"):

        def result(arm, budget, k):
            summary = {
                "accuracy": {"run1": {"k": k, "n": 4, "rate": k / 4}},
                "prompt_tokens": {"median": budget - 9},
            }
            return {"split": "dev", "tag": f"budget{budget}", "arm": arm, "summary": summary}

        rows = [result(a, b, k) for a in "BCG" for b, k in ((150, 1), (450, 3))]
        rows.append({**result("G", 300, 2), "split": "test"})
        points = report.curve_points(rows)
        assert points["G"] == [(150, 0.25, 141), (450, 0.75, 441)]
        svg = report.curve_svg(points)
        assert svg.count("<polyline") == 3 and svg.startswith("<svg")
        assert "| G | 25% (141) | 75% (441) |" in report.curve_table(points)

    with subtests.test("verdict puts prompt size beside accuracy"):

        def row(arm, name, k, tokens):
            summary = {
                "accuracy": {"run1": {"k": k}},
                "questions": 32,
                "prompt_tokens": {"median": tokens},
            }
            return {"arm": arm, "arm_name": name, "summary": summary}

        rows = [
            row("B", "Hybrid", 20, 2528),
            row("C", "Dump", 8, 246),
            row("G", "RelatePack", 8, 613),
        ]
        assert report.verdict("D2", rows) == (
            "On documentation questions, Hybrid (B) answers more (20 of 32 against 8), while "
            "RelatePack's prompts are about a quarter of the size."
        )
        rows[2] = row("G", "RelatePack", 21, 613)
        assert report.verdict("D2", rows).startswith(
            "On documentation questions, RelatePack answers 21"
        )
        assert report._share(0.37) == "37%"


def test_constrained_arm_g_and_free_arm_j_and_report(
    bench_dataset, bench_sources, tmp_path, subtests
):
    """P12.6 & D-066: constrained G vs free arm J and report comparison sentence."""
    import importlib.util
    import json as _json

    with subtests.test("constrained arm G and free arm J"):
        ds = bench_dataset[0]
        aliases = {"pr-412": ["pr-412"], "team-payments": ["team-payments"]}
        seen = {}

        def generator(prompt, schema=None):
            seen[prompt] = schema
            if schema is None:
                return stub_model(prompt)
            enum = schema["properties"]["sentences"]["items"]["properties"]["cites"]["items"][
                "enum"
            ]
            body = {
                "abstain": False,
                "sentences": [{"text": "PR pr-412 caused INC-88.", "cites": enum[:1]}],
            }
            return Generation(_json.dumps(body), "stub", 10, 5, 1.0, 2.0, 0.0)

        paths = bench.run_arms(
            ds,
            "dev",
            ["G", "J"],
            model="stub:1",
            runs=1,
            sources=bench_sources,
            aliases=aliases,
            generator=generator,
            out=tmp_path,
            progress=lambda _: None,
            constrained=True,
        )
        g, j = bench.read_raw(paths["G"]), bench.read_raw(paths["J"])
        assert g[0]["reply"].startswith("PR pr-412 caused INC-88 [N") and g[0]["score"] == "CORRECT"
        assert j[0]["reply"] == "PR pr-412 caused INC-88.\n"
        assert sum(s is not None for s in seen.values()) == 3 and len(seen) == 6

    with subtests.test("constrained runs compare through arm J"):
        spec = importlib.util.spec_from_file_location(
            "make_report", bench.ROOT / "eval" / "make_report.py"
        )
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)

        def row(arm, k, tokens):
            rate = {"k": k, "n": 10, "rate": k / 10}
            summary = {
                "accuracy": {
                    "run1": rate,
                    "over_runs": {"mean": k / 10, "min": k / 10, "max": k / 10},
                },
                "questions": 10,
                "runs": 1,
                "prompt_tokens": {"median": tokens},
                "needs_chain": {"run1": rate},
                "negatives": {"strict": rate, "lenient": rate},
                "ttft_ms_median": 1.0,
            }
            return {
                "arm": arm,
                "arm_name": arm,
                "summary": summary,
                "dataset": "D1",
                "split": "test",
                "model": "m",
                "constrained": True,
                "machine": {"chip": "M", "memory_gb": "16"},
                "timing": "unload-each-call",
            }

        rows = [row("B", 6, 2000), row("G", 9, 500), row("J", 5, 500)]
        assert report.verdict("D1", rows).startswith(
            "On engineering incident questions, B (B) answers more (6 of 10 against 5)"
        )
        assert "Arm J, the same prompt as free text, is the fair comparison" in report.table(rows)


def test_arms_k_and_l_and_status_table(bench_dataset, bench_sources, tmp_path):
    """D-067: K drops failing sentences and scores kept/abstain; L retries once and sums cost."""
    import importlib.util
    import json as _json

    ds = bench_dataset[0]
    aliases = {"pr-412": ["pr-412"], "team-payments": ["team-payments"]}
    calls = {"K": [], "L": []}

    def cite_for(prompt, nid):  # the reference written just before the record's id
        return re.search(rf"\[(N\w+)\]\s+[A-Z]\w*:{re.escape(nid)}(?![\w-])", prompt)[1]

    def make_gen(arm):
        def generator(prompt, schema=None):
            calls[arm].append(prompt)
            question = prompt.rsplit("Question: ", 1)[1]
            if "GraphQL" in question:
                body = {"abstain": True, "sentences": []}
            elif "caused INC-88" in question:
                n_inc, n_pr, n_cfg = (
                    cite_for(prompt, "INC-88"),
                    cite_for(prompt, "pr-412"),
                    cite_for(prompt, "cfg-jwt-ttl"),
                )
                bad = {"text": "Incident INC-88 caused PR pr-412.", "cites": [n_inc, n_pr]}
                good = {"text": "PR pr-412 modified Config cfg-jwt-ttl.", "cites": [n_pr, n_cfg]}
                # Uncited and wrong (PR 415 fixed it): not checkable, so never kept.
                uncited = {"text": "PR pr-415 caused Incident INC-88.", "cites": []}
                first = "Your previous answer had sentences" not in prompt
                sents = [bad, uncited, good] if (arm == "K" or first) else [good]
                body = {"abstain": False, "sentences": sents}
            else:
                n_team, n_svc = cite_for(prompt, "team-payments"), cite_for(prompt, "svc-checkout")
                body = {
                    "abstain": False,
                    "sentences": [
                        {
                            "text": "Team team-payments owns Service svc-checkout.",
                            "cites": [n_team, n_svc],
                        }
                    ],
                }
            return Generation(_json.dumps(body), "stub", 40, 8, 5.0, 12.0, 2.0)

        return generator

    paths_k = bench.run_arms(
        ds,
        "dev",
        ["K"],
        model="stub:1",
        runs=1,
        sources=bench_sources,
        aliases=aliases,
        generator=make_gen("K"),
        out=tmp_path,
        progress=lambda _: None,
    )
    paths_l = bench.run_arms(
        ds,
        "dev",
        ["L"],
        model="stub:1",
        runs=1,
        sources=bench_sources,
        aliases=aliases,
        generator=make_gen("L"),
        out=tmp_path,
        progress=lambda _: None,
    )
    k_rows, l_rows = bench.read_raw(paths_k["K"]), bench.read_raw(paths_l["L"])
    assert (k_rows[0]["score"], k_rows[0]["removed"], k_rows[0]["retries"]) == ("CORRECT", 2, 0)
    assert "pr-415" not in k_rows[0]["reply"]
    assert k_rows[0]["status_code"] == "partly_grounded" and k_rows[0]["answer_source"] == "model"
    assert (k_rows[2]["status_code"], k_rows[2]["score"]) == ("not_enough_information", "ABSTAIN")
    assert (l_rows[0]["retries"], l_rows[0]["removed"], l_rows[0]["status_code"]) == (
        1,
        0,
        "partly_grounded",
    )
    assert (l_rows[0]["prompt_tokens"], l_rows[0]["output_tokens"], l_rows[0]["total_ms"]) == (
        80,
        16,
        24.0,
    )

    questions = bench.load_questions(ds, "dev")
    env = {"dataset": "T", "model": "stub:1", "machine": {"chip": "M", "memory_gb": "16"}}
    bench.write_summaries({**paths_k, **paths_l}, questions, env, "dev", tmp_path)
    spec = importlib.util.spec_from_file_location(
        "make_report", bench.ROOT / "eval" / "make_report.py"
    )
    report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(report)
    rendered = report.table(report.load(tmp_path))
    assert "| Arm | Confirmed | Likely | Couldn't establish | Which one did you mean? |" in rendered
    assert (
        "| K: RelatePack app (ask) | 1 (1 correct) | 1 (1 correct) | 1 (1 correct) | 0 (0 correct) |"
        in rendered
    )
    assert (
        "| L: RelatePack app with one retry | 1 (1 correct) | 1 (1 correct) | 1 (1 correct) | 0 (0 correct) |"
        in rendered
    )
