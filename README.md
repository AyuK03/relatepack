# RelatePack

**A tenth of the prompt. Every claim checked.**

Compile small, cited, verifiable prompts from a local Relate graph, so 3B-8B local models answer multi-hop questions from about 500 tokens instead of about 5,000.

[![CI](https://github.com/AyuK03/relatepack/actions/workflows/ci.yml/badge.svg)](https://github.com/AyuK03/relatepack/actions/workflows/ci.yml)

**Status:** work in progress. Everything below describes the design in [docs/SPEC.md](docs/SPEC.md); the [project status](#project-status) table shows what is built. Built for the Relate by Neo4j Hackathon.

RelatePack is an independent project built on Relate by Neo4j; it is not affiliated with or endorsed by Neo4j.

## 60-second tour

| Time | Do this | What it shows |
| --- | --- | --- |
| 0–15 s | Open the live explorer (coming soon) | The same question: flat chunks ([measured] tokens) beside the RelatePack prompt ([measured] tokens), with the graph |
| 15–40 s | `uv run relatepack demo` (coming soon) | Offline compile, an answer (live with Ollama, precomputed without it) and the verifier's verdicts |
| 40–60 s | Read the results table below the tour (coming soon) | Accuracy, tokens, time to first token and traps for every arm, generated from committed results |

## How it works

### Pipeline

Stages 1 to 5 are pure Python over the embedded Relate store and produce the same prompt, byte for byte, for the same graph and budget. The model call in stage 6 is the only LLM step.

```mermaid
flowchart TD
  S[("Relate store<br/>data/eng_vault.rl<br/>1. Load")]
  Q["Question"] --> A["2. Resolve anchors"]
  Q -->|"intent, target"| P
  A --> E["3. Expand with Cypher"]
  E --> P["4. Pack to a token budget"]
  P --> G{"5. Gaps check<br/>valid paths found?"}
  G -->|no| N["NO_GROUNDED_PATH<br/>context-gaps report"]
  G -->|yes| IR["Prompt IR and SHA-256 hash"]
  IR --> M["6. Local model via Ollama<br/>the only LLM step"]
  M --> V["6. Typed verifier<br/>no LLM"]
  V --> R["Per-sentence verdicts"]
  S -.-> A
  S -.-> E
  S -.-> P
```

### Packing algorithm

The packed subgraph always stays connected to the anchors: the fill only adds edges next to what is already packed, starting from the proof core.

```mermaid
flowchart TD
  I["Classify the question<br/>intent and target"] --> S["Resolve 1 to 3 anchors, sorted"]
  S --> K{"One anchor and a target?"}
  K -->|no| B["Shortest bridge paths between anchor pairs<br/>max 4 hops, edge types and time rule of the intent"]
  K -->|yes| TC["Shortest paths to every target node<br/>same limits, ranked by length, time, id"]
  B --> C{"Anchors connected?"}
  C -->|no| N["Return NO_GROUNDED_PATH<br/>and gaps report"]
  C -->|yes| D["Deletion-minimal proof core"]
  TC --> TF{"Any valid candidate?"}
  TF -->|no| N
  TF -->|yes| T3["Proof core: paths to the top 3"]
  T3 --> O
  D --> O{"Proof core over budget?"}
  O -->|yes| W["Warn and return the whole proof core<br/>budget-floor rule"]
  O -->|no| F["Packed set starts as the proof core<br/>frontier holds adjacent edges, scored"]
  F --> L{"Frontier empty?"}
  L -->|no| PK["Take highest score<br/>ties by src_id, rel_type, dst_id"]
  PK --> T{"Violates the intent's time rule?"}
  T -->|yes| L
  T -->|no| U{"Over budget if added?"}
  U -->|yes| L
  U -->|no| AD["Add edge to packed set<br/>add edges next to its new node to frontier"]
  AD --> L
  L -->|yes| R["Render IR, proof edges first<br/>return IR, SHA-256 and stats"]
```

### Storage

```mermaid
flowchart LR
  ED["Edited in Git or Obsidian"] --> V["data/vault/<br/>Relate markdown-vault store"]
  V -->|relate clone| RL[("data/eng_vault.rl<br/>committed single file")]
  RL --> CLI["CLI"]
  RL --> MCP["MCP server"]
  RL --> BEN["Benchmark"]
  RL --> EXP["Static explorer<br/>precomputed compilations"]
  X["data/external/ fetch scripts"] --> DD2["D2 Relate docs graph"]
  X --> DD3["D3 relate-ideas vault"]
  DD2 --> BEN
  DD3 --> BEN
```

### D1 graph schema

Every node also carries the label `:Entity` with a unique `id`, so anchor lookups use an index.

```mermaid
flowchart LR
  PRN["PR"] -->|MODIFIED| CFG["Config"]
  PRN -->|MODIFIED| SVC["Service"]
  SVC -->|DEPENDS_ON| SVC
  SVC -->|READS| CFG
  INC["Incident"] -->|AFFECTED| SVC
  INC -->|CAUSED_BY| PRN
  INC -->|CAUSED_BY| CFG
  INC -->|RESOLVED_BY| PRN
  ADRN["ADR"] -->|GOVERNS| SVC
  ADRN -->|GOVERNS| CFG
  ADRN -->|SUPERSEDES| ADRN
  TEAM["Team"] -->|OWNS| SVC
```

### Verifier, for one sentence

Each check runs only when it applies to the sentence. A sentence that passes every check that applies is SUPPORTED.

```mermaid
flowchart TD
  S["One answer sentence"] --> C1{"1. Every cited ID is in the IR?"}
  C1 -->|no| CON["CONTRADICTED"]
  C1 -->|yes| C2{"2. Relation type and direction match<br/>path of at most 3 hops?"}
  C2 -->|no| UNS["UNSUPPORTED"]
  C2 -->|yes| C3{"3. Time order<br/>cited change not after effect?"}
  C3 -->|no| CON
  C3 -->|yes| C4{"4. Values and numbers match<br/>after unit normalisation?"}
  C4 -->|no| CON
  C4 -->|yes| C5{"5. Supersession<br/>superseded node not called current?"}
  C5 -->|no| CON
  C5 -->|yes| C6{"6. Coverage<br/>factual sentence has a citation?"}
  C6 -->|no| UND["UNDETERMINED"]
  C6 -->|yes| C7{"7. Abstention<br/>no cause asserted when IR says NO_GROUNDED_PATH?"}
  C7 -->|no| UNS
  C7 -->|yes| SUP["SUPPORTED"]
```

### Benchmark

```mermaid
flowchart LR
  subgraph DATA["Datasets"]
    DS1["D1 synthetic vault"]
    DS2["D2 Relate docs graph"]
    DS3["D3 relate-ideas vault"]
    DS4["D4 MetaQA sample, optional"]
  end
  subgraph ARMS["Arms A to H"]
    ARA["A vector top-8"]
    ARB["B Relate hybrid search"]
    ARC["C naive two-hop dump"]
    ARD["D vector plus one hop"]
    ARE["E full context"]
    ARF["F text-to-Cypher, P1"]
    ARG["G RelatePack"]
    ARH["H RelatePack plus verifier gate"]
  end
  DATA --> ARMS
  ARMS --> RES["eval/results/*.json"]
  RES --> REP["eval/make_report.py"]
  REP --> TAB["README results tables"]
  REP --> PNG["docs/budget-curve.png"]
```

## Project status

The foundation (Phase 0) is done. The packer (Phase 2) is done: it turns a question's intent and a candidate graph into a budgeted, cited prompt. The CLI and a walking skeleton on a small seed graph are next. [docs/PLAN.md](docs/PLAN.md) has the steps, owners and current status. M1 and M2 are the two team members.

| # | Module | Priority | Status | Owner | Plan steps |
| --- | --- | --- | --- | --- | --- |
| 1 | Adapters (`src/relatepack/adapters/`) | P0 | Planned | M2 | P4.4 |
| 2 | Anchor resolver and expander (`src/relatepack/compiler.py`) | P0 | Planned | M1 | P5.0 to P5.2 |
| 3 | Packer (`src/relatepack/packer.py`, `intent.py`) | P0 | Done | M1 | P2.1 to P2.6 |
| 4 | Typed verifier (`src/relatepack/verifier.py`) | P0 | Planned | M1 | P6.0 to P6.2 |
| 5 | Baselines (`src/relatepack/baselines/`) | P0 | Planned | M2 | P8.1 |
| 6 | Benchmark (`eval/`) | P0 | Planned | M2 (weights: M1) | P8.0, P8.2, P8.3 |
| 7 | MCP server (`src/relatepack/mcp_server.py`) | P0 | Planned | M1 | P3.3, P6.3 |
| 8 | CLI (`src/relatepack/cli.py`) | P0 | Planned | M1 (`doctor`: M2) | P3.1, P3.2, P9.2 |
| 9 | Static explorer (`site/`) | P0 | Planned | M2 | P9.1 |
| 10 | Text-to-Cypher baseline (arm F) | P1 | Planned | Unassigned | P11.3 |
| 11 | Relate extension (`extension/`) | P1 | Planned | Unassigned | P11.1 |
| 12 | Re-compile loop | P1 | Planned | Unassigned | P11.2 |
| 13 | Agent skill and MCP config | P1 | Planned | M1 (config), unassigned (skill) | P3.3, P11.4 |
| 14 | Receipted model calls | P1 | Planned | Unassigned | P11.5 |
| 15 | Agent A/B test | P1 | Planned | Unassigned | P11.6 |
| 16 | `compare_baseline` and `simulate_ablation` MCP tools | P2 | Planned | Unassigned | After the hackathon |
| 17 | React and FastAPI inspector | P2 | Planned | Unassigned | After the hackathon |
| 18 | Snapshot diff | P2 | Planned | Unassigned | After the hackathon |
| 19 | Browser runtime | P2 | Planned | Unassigned | After the hackathon |

## Use case

Local models are cheap, private and fast, but they fail on multi-hop questions: the facts that connect a symptom to its cause rarely share its words, and the text that does share them bloats the prompt. RelatePack is prompt compression with a knowledge graph. An embedded, local-first context compiler built on Relate turns a question into a small, cited, deterministic prompt, and a claim verifier checks the model's answer against the same graph with no second LLM call. The compiler, its token budget and its measured effect on small local models are the product; the engineering incident data is one demo profile, not the subject.

## How it uses Relate

- **Mode:** single file, `data/eng_vault.rl`, cloned from a Relate markdown-vault store in `data/vault/`.
- **Why this mode:** people edit readable Markdown in Git or Obsidian, and Relate opens that folder as a graph directly. `relate clone` turns it into one portable, durable file that judges can open and query in milliseconds. An in-memory clone is used only for tests and ablations, never as the store.
- **What the graph models:** services, configs, PRs, incidents, ADRs and teams, and the dependencies, reads, changes, causes, policies and supersessions that connect them.

## Setup and run

Requirements: Python 3.11 and [uv](https://docs.astral.sh/uv/).

Install the Relate CLI:

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
```

Install Python dependencies and run the checks:

```bash
uv sync
uv run pytest
uv run ruff check .
```

To inspect the store directly in the Relate CLI (once `data/eng_vault.rl` exists):

```bash
relate query -d data/eng_vault.rl --read-only
```

Run: TODO

## Where the data lives

TODO

## Results

TODO: generated from `eval/results`, never typed by hand.

## How we built it

RelatePack was built with Cursor and Claude Code. The agents follow the rules in [AGENTS.md](AGENTS.md): documentation changes with the code, output is deterministic, and results are never typed by hand. What went wrong along the way, and the rule or test that now prevents it, is tracked in [docs/LESSONS.md](docs/LESSONS.md).

## Documentation

- [docs/SPEC.md](docs/SPEC.md): the full technical specification, the source of truth.
- [docs/PLAN.md](docs/PLAN.md): the build plan, owners and current status.
- [docs/DECISIONS.md](docs/DECISIONS.md): decisions taken and open questions.
- [docs/LESSONS.md](docs/LESSONS.md): lessons learned and how each is prevented.
- [AGENTS.md](AGENTS.md): rules for coding agents working in this repo.
