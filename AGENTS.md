# AGENTS.md

Rules for any coding agent (Claude Code, Cursor, Codex) working in this repo.

## What RelatePack is

**Tagline:** A tenth of the prompt. Every claim checked.

RelatePack is prompt compression for small local models. It compiles a question into a small,
cited, deterministic prompt from a local Relate graph, so a 3B-8B model can answer multi-hop
questions from about 500 tokens instead of about 5,000, then checks every claim against the graph.

**docs/SPEC.md is the source of truth.** Read the relevant section before changing anything.

## Commands

```bash
uv sync                          # install dependencies (Python 3.11)
uv run pytest                    # run tests
uv run ruff check .              # lint
uv run ruff format .             # format
relate query -d data/eng_vault.rl --read-only  # inspect the committed store in the Relate CLI
```

## Golden rules

1. **Docs sync:** follow `.cursor/rules/docs-sync.mdc` on every task.
2. **Never type performance numbers by hand.** Results come only from `eval/results/*.json` via
   `eval/make_report.py`; until then use `[measured]` placeholders.
3. **Relate syntax:** use only forms recorded as working in `docs/relate-dialect-findings.md`;
   for anything new, add a probe test first and record the result there.
4. **Determinism:** `ORDER BY` before every `LIMIT`; ties broken on `(src_id, rel_type, dst_id)`;
   anchors resolved through `:Entity(id)`; no unseeded randomness.
5. **Offline and zero-key:** compile, verify, explorer and MCP must run with no network and no
   keys. LLM steps are optional; keys come only from `.env` and are never committed.
6. **Every behaviour change ships with tests;** pytest and ruff must pass.
7. **Scope:** P0 modules first; P1 and P2 only when asked. Any new dependency goes into
   `pyproject.toml` and is noted in `docs/SPEC.md` and `docs/DECISIONS.md`.
8. **Positioning:** compression for small local models is the headline. Never describe the
   project as an incident tool or a citation tool.
9. **Data honesty:** D1 is synthetic and labelled so; never edit files in `eval/questions/` once
   frozen; never read or use the trap list when writing questions.
10. **Keep this line in README.md:** "RelatePack is an independent project built on Relate by
    Neo4j; it is not affiliated with or endorsed by Neo4j."
11. **Lessons:** Read `docs/LESSONS.md` before starting a task. When something goes wrong or a
    gotcha is found, add an entry, and turn it into a rule or a test where possible.

## Documentation map

| File | Documents | Exists |
| --- | --- | --- |
| `README.md` | Pitch, 60-second tour, diagrams, project status, how it uses Relate, setup, generated results | Yes |
| `docs/SPEC.md` | Full technical specification; the source of truth | Yes |
| `docs/DECISIONS.md` | Decision log: decided and open questions, with reasons | Yes |
| `docs/relate-dialect-findings.md` | Cypher and CLI forms tested against the pinned `relate-db`, with results (backed by `tests/test_relate_dialect.py`) | Yes |
| `docs/LESSONS.md` | Lessons learned: what went wrong, root cause, fix, and the rule or test that prevents it | Yes |
| `JUDGES.md` | Copy-paste commands and expected output per OS | Created when needed |
| `data/MANIFEST.json` | Store counts, schema, SHA-256, `relate-db` version, embedding model | Created when needed |
| `.env.example` | Model host, model name and optional API key slots | Yes |
| `mcp_config.example.json` | Example MCP client config for the RelatePack server | Created when needed |
| `AGENTS.md` | These rules, shared by Cursor and Claude Code | Yes |
