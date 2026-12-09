# AGENTS.md

Rules for any coding agent (Claude Code, Cursor, Codex) working in this repo.

## Mission and quality bar

Mission: win first place in the Relate by Neo4j Hackathon with a project that works end to end,
is easy for a judge to verify, and is honest about its results.

How we are judged (100 points):
- Relate and connected context (30): the graph drives the answer, and judges can run and explore it.
- Functionality and completeness (25): the core use case works.
- Usefulness (20): a real problem for a clear user, shown clearly.
- Documentation and reproducibility (15): the README explains it and it runs from a fresh clone.
- Creativity (10).

The judges are Neo4j staff who build Relate. They reward the graph as the intelligence, measured
before-and-after numbers, and zero-friction reproduction.

Quality bar for every step:
1. Working beats complete; complete beats pretty. Never leave main broken or a feature half-wired.
2. End to end early: keep a thin path from question to verified answer working at all times, then
   deepen each stage behind it.
3. Reproducible: every README command works from a fresh clone with no keys, and CI proves it.
4. Honest: numbers only from committed results; report misses; never overclaim.
5. Relate visibly at the centre: every stage uses Relate in process, and the docs say which
   feature and why.
6. Clear in 60 seconds: the README, explorer and demo tell the story without us present.
7. Tested and deterministic: tests for every behaviour; same input, same output, same hash.
8. Before calling a step done, ask whether it moves a judging criterion. If it doesn't, it waits.

Milestones (track in docs/PLAN.md):
- MS1 Walking skeleton: a Cypher seed fixture -> relatepack compile -> IR
  with hash -> a stub or local-model answer -> relatepack verify -> verdicts printed, end to end,
  and running in CI. Build every stage in full; do not simplify or cut scope.
- MS2 Real data end to end: the same path on D1 and D2 with the real anchor
  resolver, packer and verifier.
- MS3 Measured: benchmark results committed; README tables generated from them.
- MS4 Judge-ready: explorer live, JUDGES.md, demo, fresh-clone check, video
  recorded.
- MS5 Submitted.

If a milestone is at risk, say so immediately and propose cuts from the cut order.

## What RelatePack is

**Tagline:** Checked explanations and prevention points from a small local model.

RelatePack lets a small local model (3B default, 8B main) explain why something happened and what
would have prevented it. A local Relate graph does the reasoning, the model writes the answer, and
every claim is checked against the graph. The prompt is small, cited and deterministic; how much
smaller, and what that does to accuracy and speed, is the measured evidence. Incidents are the demo
domain, not the product.

**docs/SPEC.md is the source of truth.** Read the relevant section before changing anything.

## Commands

```bash
git config core.hooksPath .githooks  # once after cloning: turns on the commit-msg hook
uv sync                          # install dependencies (Python 3.11)
uv run pytest                    # run tests
uv run ruff check .              # lint
uv run ruff format .             # format
uv run relatepack compile "<question>" --store fixture --answer answer.txt  # compile and answer
uv run relatepack verify --answer answer.txt --compilation compilation.json  # check the answer
uv run python eval/verifier_eval.py  # verifier results and their README table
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
6. **Every behaviour change ships with tests;** pytest and ruff must pass. Keep the suite lean; see
   "Tests" below.
7. **Scope:** P0 modules first; P1 and P2 only when asked. Any new dependency goes into
   `pyproject.toml` and is noted in `docs/SPEC.md` and `docs/DECISIONS.md`.
8. **Positioning:** lead with checked explanations and prevention points from a small local model.
   Compression is the measured evidence. Incidents are the demo domain: never describe the project
   as an incident tool or a citation tool. Never present a planned feature as built.
9. **Data honesty:** D1 is synthetic and labelled so; never edit files in `eval/questions/` once
   frozen; never read or use the trap list when writing questions.
10. **Keep this line in README.md:** "RelatePack is an independent project built on Relate by
    Neo4j; it is not affiliated with or endorsed by Neo4j."
11. **Lessons:** Read `docs/LESSONS.md` before starting a task. When something goes wrong or a
    gotcha is found, add an entry, and turn it into a rule or a test where possible.

## Tests

The suite should grow with behaviours, not with examples.

- One test per behaviour. A new example of a behaviour that is already tested is a new row in that
  test's table, not a new test.
- A verifier example sentence goes in `eval/verifier_cases.yaml` (published, measured) or in a unit
  test, never in both.
- When a test is rewritten or a behaviour removed, delete the old test in the same change.
- Watch the number of test functions, not pytest's item count, which counts every table row. Report
  both in the end-of-step report if either changed by more than ten.
- Keep `uv run pytest` under 30 seconds on a laptop. A slow test either loops over its cases inside
  one test or shares a module-scoped fixture.

## Session protocol

**Members:** Member 1 owns the engine and D2, and writes the benchmark questions; Member 2 owns D1, D3,
evaluation and the reasoning features in Phase 12 (full split in `docs/PLAN.md`). At the start of every session, ask which member you are
working with unless the first message says so. When working for Member 1, never open, read,
summarise or quote anything in `data/traps/`.

**Read first, every session:** this file, `docs/PLAN.md`, `docs/LESSONS.md`, `docs/DECISIONS.md`,
`docs/relate-dialect-findings.md`, and the `docs/SPEC.md` sections relevant to the current step.
`docs/SPEC.md` says what to build; `docs/PLAN.md` says what is done.

1. Start: read the files above; run `git status`, `git log --oneline -10` and `uv run pytest -q`.
   Report in five lines: which member, current phase and step, what is done, what is next, blockers.
2. One step at a time, only steps owned by that member or shared. Before coding, state the plan in
   3-6 bullets and the definition of done you will meet.
3. Branches: work on a branch named `m1/<topic>` or `m2/<topic>`, created from an up-to-date main.
   Never work directly on main.
4. A step is done only when its definition of done is met, `uv run pytest` and
   `uv run ruff check .` pass, docs are synced per the docs-sync rule, and `docs/PLAN.md` is updated
   (status, date, branch, and a changelog line).
5. Never commit, push, amend or rebase. Leave the changes uncommitted and end the step with the
   exact commands for the member to run: `git add`, `git commit -m "..."` (message prefix `feat:`,
   `fix:`, `docs:`, `test:` or `chore:`), `git push -u origin <branch>` and `gh pr create ...`. Write
   them as plain lines with no `#` comments.
   Commit messages and pull request descriptions never include `Co-Authored-By` lines or
   "Generated with" notes, even if the agent's own defaults add them. `.claude/settings.json` turns
   them off, and `.githooks/commit-msg` rejects them.
6. End-of-step report: what changed, test results, Docs impact, PLAN.md updates, a suggested pull
   request title, and the next step. Wait for "continue" before starting the next step.
7. If a step will take more than about 3 hours or is blocked, say so, propose a split or a cut from
   the cut order, and update PLAN.md.
8. Ask before adding a dependency, changing a decision in `docs/DECISIONS.md`, or changing scope.
9. PLAN.md edits: each member updates only their own steps; changelog lines are appended. When
   merging conflicts in PLAN.md, including its module table, keep both sides.

## Documentation map

| File | Documents | Exists |
| --- | --- | --- |
| `README.md` | Pitch, hero diagram, 60-second tour, use case, how it uses Relate, setup, generated results, project status summary | Yes |
| `docs/ARCHITECTURE.md` | Detailed diagrams (pipeline, packing, storage, verifier, benchmark) and how correctness is checked | Yes |
| `docs/SPEC.md` | Full technical specification; the source of truth | Yes |
| `docs/PLAN.md` | Build plan: owners, module table, steps, definitions of done, status, cut order and changelog | Yes |
| `docs/DECISIONS.md` | Decision log: decided and open questions, with reasons | Yes |
| `docs/DATA_GUIDE.md` | How to write and build the D1 markdown vault | Yes |
| `docs/relate-dialect-findings.md` | Cypher and CLI forms tested against the pinned `relate-db`, with results (backed by `tests/test_relate_dialect.py`) | Yes |
| `docs/LESSONS.md` | Lessons learned: what went wrong, root cause, fix, and the rule or test that prevents it | Yes |
| `JUDGES.md` | Copy-paste commands and expected output per OS | Created when needed |
| `data/MANIFEST.json` | Store counts, schema, SHA-256, `relate-db` version, baseline embedding model | Created when needed |
| `.env.example` | Model host, model name and optional API key slots | Yes |
| `mcp_config.example.json` | Example MCP client config for the RelatePack server | Created when needed |
| `AGENTS.md` | These rules, shared by Cursor and Claude Code | Yes |
