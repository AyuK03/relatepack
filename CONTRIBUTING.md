# Contributing to RelatePack

How the team builds RelatePack: the quality bar, the rules every change follows, and the workflow from
branch to merge. [docs/SPEC.md](docs/SPEC.md) says what to build; [docs/PLAN.md](docs/PLAN.md) says
who builds it and what is done.

## Mission and quality bar

RelatePack is built for the Relate by Neo4j Hackathon. It has to work end to end, be easy to verify,
and be honest about its results. The judging criteria shape every step:

| Criterion | Points | What it asks of us |
| --- | --- | --- |
| Relate and connected context | 30 | The graph drives the answer, and anyone can run and explore it |
| Functionality and completeness | 25 | The core use case works |
| Usefulness | 20 | A real problem for a clear user, shown clearly |
| Documentation and reproducibility | 15 | The README explains it, and it runs from a fresh clone |
| Creativity | 10 | |

Quality bar for every change:

1. **Working beats complete; complete beats polished.** Never leave `main` broken or a feature half
   wired.
2. **End to end early.** A path from question to verified answer always works; each stage deepens
   behind it.
3. **Reproducible.** Every README command works from a fresh clone with no keys, and CI proves it.
4. **Honest.** Numbers come only from committed results; misses are reported; nothing is overclaimed.
5. **Relate at the centre.** Every stage uses Relate in process, and the docs say which feature and
   why.
6. **Clear in 60 seconds.** The README, explorer and demo tell the story on their own. README.md and
   JUDGES.md use plain words and short sentences, explain each technical term the first time, and say
   what every number means ("7 of 10 answered correctly", not a bare "70%").
7. **Tested and deterministic.** Same input, same output, same hash.
8. **Worth it.** A step that moves no judging criterion waits.

Milestones are tracked in [docs/PLAN.md](docs/PLAN.md#milestones). Every step is built in full;
milestones set the order, not a reduced scope.

## What RelatePack is

**A small local model answers from a Relate graph, shows the path it used, and every sentence is checked.**

RelatePack lets a small local model (3B by default, 7B as the main model) answer from a local Relate
graph. The graph supplies the facts and the path that connects them, the model writes the answer,
and every sentence is checked against those facts. The prompt is small, cited and deterministic; its
size, and what that does to accuracy and speed, is measured and reported beside each other.
Incidents are the demo domain, not the product.

## Commands

```bash
git config core.hooksPath .githooks                                       # once per clone
uv sync                                                                   # install (Python 3.11)
uv run pytest                                                             # tests
uv run ruff check .                                                       # lint
uv run ruff format .                                                      # format
uv run relatepack compile "<question>" --store fixture --answer answer.txt
uv run relatepack verify --answer answer.txt --compilation compilation.json
uv run python eval/verifier_eval.py                                       # verifier results table
uv run python -m relatepack.d2 build                                      # build the D2 store
relate query -d data/eng_vault.rl --read-only                             # inspect the D1 store
```

## Golden rules

1. **Docs sync.** Every change updates every file it affects, in the same change (see
   [Docs sync](#docs-sync)).
2. **No hand-typed numbers.** Results come only from `eval/results/*.json` through generated
   tables; until then, use `[measured]` placeholders.
3. **Tested Relate syntax only.** Use only forms recorded as working in
   [docs/relate-dialect-findings.md](docs/relate-dialect-findings.md); for anything new, add a probe
   test first and record the result there (see [Cypher rules](#cypher-rules)).
4. **Determinism.** `ORDER BY` before every `LIMIT`; ties broken on `(src_id, rel_type, dst_id)`;
   anchors resolved through `:Entity(id)`; no unseeded randomness.
5. **Offline and zero-key.** Compile, verify, the explorer and MCP run with no network and no keys.
   Model steps are optional; keys come only from `.env` and are never committed.
6. **Every behaviour change ships with tests,** and pytest and ruff pass (see [Tests](#tests)).
7. **Scope.** P0 modules first; P1 and P2 only when agreed. A new dependency goes into
   `pyproject.toml` and is recorded in [docs/SPEC.md](docs/SPEC.md) and
   [docs/DECISIONS.md](docs/DECISIONS.md), after the team agrees.
8. **Positioning.** Lead with checked answers: a small local model answers from a Relate graph, shows
   the path it used, and every sentence is checked (D-057). Always give prompt size next to accuracy,
   never on its own, and never claim a smaller prompt or more right answers than the results show. Incidents are the demo domain: never describe the project as
   an incident tool or a citation tool. Never present a planned feature as built.
9. **Data honesty.** D1 is synthetic and labelled so. Files in `eval/questions/` are never edited
   once frozen. The trap list is never read or used when writing questions.
10. **Independence notice.** README.md keeps this line: "RelatePack is an independent project built
    on Relate by Neo4j; it is not affiliated with or endorsed by Neo4j."
11. **Lessons.** Read [docs/LESSONS.md](docs/LESSONS.md) before starting a task. When something goes
    wrong, add an entry and turn it into a rule or a test where possible.
12. **Professional and neutral.** The repository, its commit messages, pull requests and comments
    describe the work, not the tools used to produce it. No `Co-Authored-By` lines, "Generated with"
    notes or tool credits; `.githooks/commit-msg` rejects them.

## Docs sync

Every change ships with its documentation in the same pull request:

1. List what changed: behaviour, CLI commands or flags, schema, Cypher, data, benchmark, setup or
   dependencies.
2. Update every file it affects:
   - `README.md`: status summary, hero and schema diagrams, setup commands, "How it uses Relate",
     verifier and benchmark tables.
   - `docs/ARCHITECTURE.md`: any change to a flow that its diagrams show.
   - `docs/SPEC.md`: the matching section; move items from "to verify" to "verified".
   - `docs/PLAN.md`: module table, step status, date, branch, "Now / Next / Blocked" and a changelog
     line.
   - `docs/DECISIONS.md`: any new decision or changed assumption.
   - `docs/relate-dialect-findings.md`: any newly tested Cypher form.
   - `docs/LESSONS.md`: when a mistake was fixed or a gotcha found.
   - `JUDGES.md`, `.env.example`, `mcp_config.example.json`, `data/MANIFEST.json`: when commands,
     configuration or data change.
   - `tests/`: new or changed behaviour.
3. The pull request description lists each file updated and why, or says why none was needed.

Never leave a diagram, command or status that no longer matches the code.

## Cypher rules

- Use only forms recorded as working in
  [docs/relate-dialect-findings.md](docs/relate-dialect-findings.md). For a new form, add a probe to
  `tests/test_relate_dialect.py` that runs it against the pinned `relate-db`, then record the result
  (works or fails, with the exact error) in the findings.
- Sort on a stable key before every `LIMIT`; `tests/test_query_lint.py` fails otherwise.
- Break ties on `(src_id, rel_type, dst_id)`.
- Resolve anchors through `:Entity(id)`, never by scanning labels.
- Pass values as parameters (`$name`); never build a query from question text.

```cypher
// Wrong: LIMIT without ORDER BY returns an arbitrary subset, so the prompt hash changes
MATCH (s:Entity {id: $anchor})-[r]-(n:Entity) RETURN n.id AS id LIMIT 50;

// Right
MATCH (s:Entity {id: $anchor})-[r]-(n:Entity) RETURN n.id AS id, type(r) AS rel ORDER BY id, rel LIMIT 50;
```

## Tests

The suite grows with behaviours, not with examples.

- One test per behaviour. A new example of a behaviour that is already tested is a new row in that
  test's table, not a new test.
- A verifier example sentence goes in `eval/verifier_cases.yaml` (published and measured) or in a
  unit test, never in both.
- When a test is rewritten or a behaviour removed, the old test is deleted in the same change.
- Watch the number of test functions, not pytest's item count, which counts every table row. A pull
  request that changes either by more than ten says so.
- `uv run pytest` stays under 30 seconds on a laptop. A slow test loops over its cases inside one test
  or shares a module-scoped fixture.

## Workflow

**Members.** Member 1 owns the engine and D2, and writes the benchmark questions. Member 2 owns D1, D3,
evaluation and the reasoning features in Phase 12. The full split is in
[docs/PLAN.md](docs/PLAN.md). Member 1 never opens, reads or quotes anything in `data/traps/`, so the
questions are written without knowledge of the planted traps.

**Before starting,** read this file, [docs/PLAN.md](docs/PLAN.md), [docs/LESSONS.md](docs/LESSONS.md),
[docs/DECISIONS.md](docs/DECISIONS.md), [docs/relate-dialect-findings.md](docs/relate-dialect-findings.md)
and the parts of [docs/SPEC.md](docs/SPEC.md) that the step touches.

1. **One step at a time,** owned by the member doing it or shared. State the plan and the definition
   of done before starting.
2. **Branches** are named `m1/<topic>` or `m2/<topic>` and start from an up-to-date `main`. Nobody
   works on `main` directly.
3. **Done** means: the definition of done is met, `uv run pytest` and `uv run ruff check .` pass, the
   docs are synced, and [docs/PLAN.md](docs/PLAN.md) is updated (status, date, branch, changelog line).
4. **Commits and pull requests.** Commit messages start with `feat:`, `fix:`, `docs:`, `test:` or
   `chore:`. Pushed history is never rewritten; the two exceptions are recorded as D-023 and D-037 in
   [docs/DECISIONS.md](docs/DECISIONS.md). Every change reaches `main` through a pull request.
5. **Ask first** before adding a dependency, changing a recorded decision, or changing scope.
6. **If a step is blocked** or much larger than expected, say so in [docs/PLAN.md](docs/PLAN.md) and
   propose a split.
7. **PLAN.md edits:** each member updates only their own steps; changelog lines are appended. When
   resolving a conflict in PLAN.md, including its module table, keep both sides.

## Documentation map

| File | Documents |
| --- | --- |
| [README.md](README.md) | Pitch, 60-second tour, how it uses Relate, setup, results |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Detailed diagrams and how correctness is checked |
| [docs/SPEC.md](docs/SPEC.md) | Full technical specification; the source of truth |
| [docs/PLAN.md](docs/PLAN.md) | Owners, modules, steps, definitions of done, status and changelog |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Decisions and open questions, with reasons |
| [docs/DATA_GUIDE.md](docs/DATA_GUIDE.md) | How to write and build the D1 markdown vault |
| [docs/relate-dialect-findings.md](docs/relate-dialect-findings.md) | Cypher and CLI forms tested against the pinned `relate-db` |
| [docs/LESSONS.md](docs/LESSONS.md) | What went wrong, why, and what now prevents it |
| [JUDGES.md](JUDGES.md) | Copy-paste commands and expected output per OS |
| `data/MANIFEST.json` | Store counts, content hash and versions |
| [.env.example](.env.example) | Model host, model name and an optional hosted-model key |
| [mcp_config.example.json](mcp_config.example.json) | Example MCP client configuration |
| `CONTRIBUTING.md` | This file |
