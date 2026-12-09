# Architecture

How RelatePack works, in diagrams. [SPEC.md](SPEC.md) has the exact rules, and [PLAN.md](PLAN.md) has what is built. Parts marked "(planned)" do not exist yet. Thick borders mark steps that run on Relate.

## Pipeline

The compiler turns a question into a prompt with no model involved, and the model's answer is then checked against that prompt's facts.

```mermaid
flowchart LR
  Q["Question"] --> C["Classify intent<br/>and target"]
  C --> A["Find anchors"]
  S[("Relate store")] --> A
  A --> B["Find bridges<br/>with SHORTEST"]
  B --> E["Expand neighbourhood"]
  E --> P["Pack to budget"]
  E -.-> X["Prevention points<br/>(planned)"]
  X -.-> P
  P --> G{"Valid path?"}
  G -->|"yes"| I["Prompt IR<br/>with hash"]
  G -->|"no"| N["NO_GROUNDED_PATH<br/>with gaps report"]
  I --> M["Model or stub"]
  N --> M
  M --> V["Check claims<br/>in Cypher"]
  V --> D["Verdict per sentence"]
  classDef relate stroke-width:3px;
  class S,A,B,E,V relate;
```

- **Prevention points** (planned, D-026): the links without which no valid route leads from the cause to the effect, found on the full time-valid graph.
- **Anchors** are exact matches on an id, name or key, then one more from Relate's full-text index when the question describes an entity instead of naming it. A weak or tied text match is reported, not guessed, and a name that is not in the store is never matched by its parts.
- **Bridges:** the intent's edge types and time rule are inside the Cypher path pattern. A Python search takes over when Relate's paths do not settle the answer, and the compiler counts how often; see [Where the search runs](SPEC.md#where-the-search-runs).

## Packing

### Proof core selection

The proof core is the smallest set of facts that still connects the question's entities, or the paths to the best candidates when the question names one entity and asks for another.

```mermaid
flowchart TD
  S["Anchors, intent, target"] --> K{"One anchor<br/>with target?"}
  K -->|"no"| B["Shortest valid bridges"]
  K -->|"yes"| T["Rank target paths"]
  B --> C{"All anchors joined?"}
  T --> F{"Any valid path?"}
  C -->|"no"| N["NO_GROUNDED_PATH<br/>with gaps report"]
  F -->|"no"| N
  C -->|"yes"| D["Drop unneeded edges"]
  F -->|"yes"| H["Keep best candidates"]
  D --> O["Proof core"]
  H --> O
```

### Budget fill

The fill adds the best-scoring facts next to what is already packed, so the prompt never contains a disconnected fragment.

```mermaid
flowchart TD
  O["Proof core"] --> X{"Over budget?"}
  X -->|"yes"| W["Keep whole<br/>and warn"]
  X -->|"no"| Q["Score adjacent edges"]
  Q --> L{"Any edge left?"}
  L -->|"yes"| P["Take the best"]
  P --> T{"Time, budget<br/>both OK?"}
  T -->|"no"| L
  T -->|"yes"| A["Add edge"]
  A --> Q
  L -->|"no"| R["Render and hash"]
  W --> R
```

The score, tie-breaks and guarantees are in [Packing algorithm](SPEC.md#packing-algorithm).

## Storage

A question is compiled from a read-only Relate store, and its answer is checked in a separate in-memory store that holds only the facts in the prompt.

```mermaid
flowchart LR
  V["Markdown vault<br/>(planned)"] -->|"relate clone"| S[("Single-file store<br/>(planned)")]
  X["External datasets<br/>(planned)"] --> Y[("Dataset stores<br/>(planned)")]
  F["Seed script"] --> M[("In-memory store")]
  S --> C["Compiler"]
  Y --> C
  M --> C
  C --> J["Compilation file"]
  J --> K[("Verifier store<br/>in memory")]
  classDef relate stroke-width:3px;
  class S,Y,M,K relate;
```

## Verifier

Each sentence of an answer goes through the checks in turn, and the first one that fails decides its verdict.

```mermaid
flowchart TD
  S["Answer sentence"] --> C{"Has a citation?"}
  C -->|"no"| A{"Rightly abstains?"}
  A -->|"yes"| SUP["SUPPORTED"]
  A -->|"no"| UND["UNDETERMINED"]
  A -->|"claims anyway"| UNS["UNSUPPORTED"]
  C -->|"yes"| I{"Citations in prompt?"}
  I -->|"no"| CON["CONTRADICTED"]
  I -->|"yes"| P{"Stated path exists?"}
  P -->|"claim unclear"| UND
  P -->|"no"| UNS
  P -->|"yes"| T{"Time order holds?"}
  T -->|"no"| CON
  T -->|"yes"| V{"Values match?"}
  V -->|"no"| CON
  V -->|"yes"| U{"Still current?"}
  U -->|"no"| CON
  U -->|"yes"| SUP
  classDef relate stroke-width:3px;
  class I,P,U relate;
```

- **Abstaining** is right only when the prompt says `NO_GROUNDED_PATH`. Such a prompt holds no facts, so any claim made from it is UNSUPPORTED.
- **Unclear claims** are negated sentences, questions and suppositions, sentences with no known verb, and relationships with only one cited side.
- **One node's value or date**, such as "jwt_ttl is 900s", needs no path.

The rules for each check are in [Typed verifier](SPEC.md#typed-verifier).

## Benchmark

Every arm gives the same model a different context for the same questions, and every published table and chart is generated from the result files (all planned).

```mermaid
flowchart LR
  D["Datasets"] --> Q["Frozen questions"]
  Q --> B["Baseline contexts"]
  Q --> R["RelatePack contexts"]
  B --> M["Same local model"]
  R --> M
  M --> S["Score by entity"]
  S --> J["Result files"]
  J --> T["README tables"]
  J --> C["Budget curve"]
```

The arms are listed in the [README](../README.md#benchmark-arms), and the protocol is in [Benchmark protocol](SPEC.md#benchmark-protocol).

## How we know it's right

Each path search is checked against an independent one, on seeded random graphs, on every commit:

| Check | Compared with | Test |
| --- | --- | --- |
| Python bridge search, with both time rules | An exhaustive search over every simple path, with the time rule written a second time | `tests/test_bridges.py` |
| Python path lengths, without a time rule | Relate's `SHORTEST 1` | `tests/test_bridges.py` |
| Relate's constrained `ALL SHORTEST`, as the compiler uses it | The Python search: same paths, same tie-breaks, same missing pairs | `tests/test_compiler.py` |
| Relate's `SHORTEST k` on its own | An exhaustive search | `tests/test_relate_dialect.py` |

- **Same prompt every time:** the end-to-end tests compile each question twice and compare the files byte for byte, also from a new process and from a store on disk.
- **Packer and verifier agree:** every proof path that the packer finds on random graphs is put into words, and the verifier must accept it (`tests/test_verifier_invariant.py`).
- **Same facts:** before checking an answer, the verifier renders the facts again and compares the prompt and hash.
- **What this does not show:** how well a model answers. That is what the benchmark measures, and it has not run yet.
