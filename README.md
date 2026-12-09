# RelatePack

**Checked explanations and prevention points from a small local model.**

A local Relate graph does the reasoning, a 3B-8B model writes the answer, and every claim is checked against the graph. The model reads a small, cited prompt, about 500 tokens instead of about 5,000 (a target until measured).

[![CI](https://github.com/AyuK03/relatepack/actions/workflows/ci.yml/badge.svg)](https://github.com/AyuK03/relatepack/actions/workflows/ci.yml)

**Status:** work in progress. `compile` and `verify` work end to end on a small synthetic graph ([try it](#setup-and-run)). Prevention points are planned. The rest describes the design in [docs/SPEC.md](docs/SPEC.md); the [module table](docs/PLAN.md#modules) shows what is built. Built for the Relate by Neo4j Hackathon.

RelatePack is an independent project built on Relate by Neo4j; it is not affiliated with or endorsed by Neo4j.

## The idea in one picture

```mermaid
flowchart LR
  Q["Question"] --> A
  subgraph R["Runs on Relate (embedded)"]
    A["Find anchors"] --> E["Find bridges<br/>and expand"]
    V["Check claims<br/>in Cypher"]
  end
  E --> P["Proof core,<br/>budget fill"]
  E -.-> X["Prevention points<br/>(planned)"]
  X -.-> P
  P --> I["Prompt IR<br/>with hash"]
  I --> M["Local model"]
  M --> V
  V --> D["Verdict per sentence"]
  classDef relate stroke-width:3px;
  class A,E,V relate;
```

RelatePack finds the entities a question names, then the graph paths that connect them, and packs those facts into a small cited prompt. The same question on the same graph always gives the same prompt, with a hash to prove it. After the model answers, each claim is checked against the facts in the prompt, with no second model. The dotted step, finding the links that would have prevented the effect, is planned.

## 60-second tour

| Time | Do this | What it shows |
| --- | --- | --- |
| 0–15 s | Open the live explorer (coming soon) | The same question: flat chunks ([measured] tokens) beside the RelatePack prompt ([measured] tokens), with the graph |
| 15–40 s | `uv run relatepack demo` (coming soon) | Offline compile, an answer (live with Ollama, precomputed without it) and the verifier's verdicts |
| 40–60 s | Read the results table below the tour (coming soon) | Accuracy, tokens, time to first token and traps for every arm, generated from committed results |

## Use case

Local models are cheap, private and fast, but they fail on multi-hop questions: the facts that connect a symptom to its cause rarely share its words, and the text that does share them bloats the prompt. RelatePack moves the reasoning into a knowledge graph. An embedded, local-first compiler built on Relate finds the chain that explains what happened and, as planned, the links whose removal would have prevented it. A small model puts that into words, and a verifier checks its claims against the same graph without another model.

The measured evidence is compression: how few prompt tokens the model needs, and what that does to accuracy and speed. Engineering incidents are the demo domain, not the product.

Who it is for:

- **Local AI developers and agent builders:** compact, cited context for small models, with far fewer prompt tokens.
- **Backend and platform engineers:** root causes and policy questions answered from local notes, with the path shown and checked.
- **Privacy-sensitive teams:** graph-backed answers that run fully offline, with no cloud calls and no database server.

## How it uses Relate

- **Mode:** single file, `data/eng_vault.rl`, cloned from a Relate markdown-vault store in `data/vault/`.
- **Why this mode:** people edit readable Markdown in Git or Obsidian, and Relate opens that folder as a graph directly. `relate clone` turns it into one portable, durable file that judges can open and query in milliseconds. In-memory databases hold only the test graph, ablations and the verifier's copy of each prompt's facts, never the store.
- **What the graph models:** services, configs, PRs, incidents, ADRs and teams, and the dependencies, reads, changes, causes, policies and supersessions that connect them.

### What is in the graph

Every node also has the label `:Entity` and a unique `id`.

```mermaid
flowchart LR
  TEAM["Team"] -->|"OWNS"| SVC["Service"]
  INC["Incident"] -->|"AFFECTED"| SVC
  INC -->|"CAUSED_BY"| PR["PR"]
  INC -->|"CAUSED_BY"| CFG["Config"]
  INC -->|"RESOLVED_BY"| PR
  PR -->|"MODIFIED"| SVC
  PR -->|"MODIFIED"| CFG
  SVC -->|"DEPENDS_ON"| SVC
  SVC -->|"READS"| CFG
  ADR["ADR"] -->|"GOVERNS"| SVC
  ADR -->|"GOVERNS"| CFG
  ADR -->|"SUPERSEDES"| ADR
```

### Relate in every stage

| Stage | Relate feature | Why |
| --- | --- | --- |
| Load | Embedded library: `relate.connect(path, read_only=True)`, or `:memory:` for the seed graph | No server, and a compile cannot change the store |
| Classify | `CALL db.labels()`, `CALL db.relationshipTypes()` | A question can only target labels, and follow types, that the store has |
| Resolve anchors | Unique constraint on `:Entity(id)`, then a full-text index (`SEARCH ... FULLTEXT INDEX`) | Exact, indexed lookups across all labels; a question that describes an entity instead of naming it still finds it, and a tie is reported, not guessed |
| Find bridges | `ALL SHORTEST` over a quantified path pattern with inline predicates, inside the nodes near both ends | Relate searches around changes that came too late, so it finds the longer valid path, and stays fast around hubs |
| Expand | One hop at a time from the nodes found so far, sorted before `LIMIT` | The candidate graph is the same on every run, in milliseconds even on D2 |
| Verify | A separate `:memory:` database per compilation, and a quantified pattern with a direction for each type | Each claim is checked against exactly the facts the model saw |

## Setup and run

Requirements: Python 3.11 and [uv](https://docs.astral.sh/uv/). On Windows, if Smart App Control blocks Python, run everything in WSL.

Compile a question, answer it and check the answer. This needs no model, key or network after `uv sync`:

```bash
uv sync
uv run relatepack compile "Why did checkout-api return 504s after PR 412?" --store fixture --max-tokens 450 --answer answer.txt
uv run relatepack verify --answer answer.txt --compilation compilation.json
```

- `compile` prints the prompt and writes `compilation.json`: the prompt, its hash, the packed edges, the citation aliases, the intent and the search statistics. `--store` also takes the path of a Relate store whose nodes have the label `:Entity` and an `id`.
- `fixture` is the small synthetic graph in [tests/fixtures/seed.cypher](tests/fixtures/seed.cypher), loaded into memory.
- The default answer is a stub that states the proof as cited sentences. It shows that the pipeline works, not how well a model answers.
- `verify` prints a verdict for each sentence and a grounding score, and exits with 1 if a sentence is unsupported or contradicted. `--gate drop` also prints the answer without those sentences; `--gate flag` marks them instead.

Other questions to try: "Did PR 415 fix INC-88?", "Which PR caused INC-88?", and "Did PR 420 cause INC-88?", which has no grounded path.

To see a wrong claim fail, reverse the direction of a relationship:

```bash
echo "jwt_ttl [N950] modified pr-412 [N570]." > answer.txt
uv run relatepack verify --answer answer.txt --compilation compilation.json
```

Run the checks:

```bash
uv run pytest
uv run ruff check .
```

`--answerer ollama` sends the prompt to a local model instead of the stub; [.env.example](.env.example) has the settings. It has not been tried with a real model yet.

## Where the data lives

- `tests/fixtures/seed.cypher`: the synthetic seed graph used by the commands above and by the tests.
- `data/external/d2/graph.cypher`: D2, the Relate documentation graph, published by the Relate project under Apache-2.0 (pinned copy, [details](data/external/d2/README.md)). Build it into `data/d2_docs.rl` with `uv run python -m relatepack.d2 build`, then use `--store data/d2_docs.rl`.
- `data/eng_vault.rl`: the committed Relate store (not built yet).

## Results

TODO: generated from `eval/results`, never typed by hand.

## How it works in detail

- **[Pipeline](docs/ARCHITECTURE.md#pipeline):** everything up to the prompt runs in one process, with no model.
- **[Packing](docs/ARCHITECTURE.md#packing):** the paths that prove the connection go in first and are never cut. The rest of the budget goes to the best facts next to them.
- **[Verifier](docs/ARCHITECTURE.md#verifier):** a sentence is SUPPORTED only if it passes every check that applies to it.
- **[Benchmark](docs/ARCHITECTURE.md#benchmark):** the same model answers the same questions from each context below, scored without an LLM judge. It has not run yet.
- **[Correctness](docs/ARCHITECTURE.md#how-we-know-its-right):** each path search is checked against an independent one, on random graphs, on every commit.

### Verifier checks

Only relationships, values and dates are checked. Other words in a SUPPORTED sentence are not.

| Check | What it verifies | Verdict on failure |
| --- | --- | --- |
| ID exists | Every cited reference is in the prompt, and belongs to the entity named | CONTRADICTED |
| Relation type and direction | A path with the stated relationship types and direction joins the cited nodes | UNSUPPORTED |
| Time order | The cited change is not later than the incident it is said to cause, or earlier than the one it is said to fix | CONTRADICTED |
| Values and numbers | Numbers, units and dates match the cited facts (1 hour is 3600s) | CONTRADICTED |
| Supersession | A superseded policy or config is not described as current | CONTRADICTED |
| Coverage | A factual sentence has a citation | UNDETERMINED |
| Abstention | No cause is asserted when the prompt says `NO_GROUNDED_PATH` | UNSUPPORTED |

### Verifier results

Correct and wrong one-sentence answers, checked on the seed graph. We wrote them ourselves, for this verifier, so they show which kinds of error it catches, not how it does on a model's own answers. The table is generated by `uv run python eval/verifier_eval.py` from [eval/verifier_cases.yaml](eval/verifier_cases.yaml).

<!-- verifier-results:start -->
| Check | Wrong answers detected | Correct answers rejected | Correct answers left undetermined |
| --- | --- | --- | --- |
| ID exists | 4 of 4 (100%) | 0 of 3 (0%) | 0 |
| Relation type and direction | 7 of 7 (100%) | 0 of 8 (0%) | 1 |
| Time order | 3 of 3 (100%) | 0 of 4 (0%) | 0 |
| Values and numbers | 8 of 8 (100%) | 0 of 8 (0%) | 0 |
| Supersession | 4 of 4 (100%) | 0 of 4 (0%) | 1 |
| Coverage | 2 of 2 (100%) | 0 of 2 (0%) | 0 |
| Abstention | 3 of 3 (100%) | 0 of 2 (0%) | 0 |
| **All** | 31 of 31 (100%) | 0 of 31 (0%) | 2 |
<!-- verifier-results:end -->

### Benchmark arms

| Arm | Context given to the model |
| --- | --- |
| A | Vector top-8 chunks |
| B | Relate hybrid search (full-text plus vector), top-8 |
| C | Naive two-hop neighbourhood, cut to the same budget as RelatePack |
| D | Vector top-8 plus one-hop graph expansion |
| E | Every note (synthetic dataset only) |
| F | Text-to-Cypher with the same model (stretch goal) |
| G | RelatePack |
| H | RelatePack plus the verifier gate |
| I | None: the graph's own draft answer, without a model |
| J | RelatePack without constrained output |

## Project status

Compile, answer and verify work end to end on a small seed graph, and CI runs them on every push. All seven verifier checks run. Known problem: causal paths do not check direction yet, so a change to a service that only depends on the failing one can be offered as a cause. That fix, the real datasets, prevention points and the benchmark are next; [docs/PLAN.md](docs/PLAN.md) has every module, step and owner.

## How we built it

RelatePack was built with Cursor and Claude Code. The agents follow the rules in [AGENTS.md](AGENTS.md): documentation changes with the code, output is deterministic, and results are never typed by hand. What went wrong along the way, and the rule or test that now prevents it, is tracked in [docs/LESSONS.md](docs/LESSONS.md).

## Documentation

- [docs/SPEC.md](docs/SPEC.md): the full technical specification, the source of truth.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it works in detail, with diagrams.
- [docs/PLAN.md](docs/PLAN.md): the build plan, owners and current status.
- [docs/DECISIONS.md](docs/DECISIONS.md): decisions taken and open questions.
- [docs/LESSONS.md](docs/LESSONS.md): lessons learned and how each is prevented.
- [AGENTS.md](AGENTS.md): rules for coding agents working in this repo.
