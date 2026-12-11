# Build plan

Steps are ordered by dependency, not by date.

[SPEC.md](SPEC.md) says what to build; this file says who builds it, in what order, and what is done. How the team works is in "Workflow" in [CONTRIBUTING.md](../CONTRIBUTING.md#workflow).

## Team

| Member | Owns |
| --- | --- |
| Member 1 (M1) | Owns every open step since 10 Dec (D-045): engine, data, evaluation, judge experience. Writes the main benchmark questions blind to `data/traps/` (Stage 1), then the trap probes after the Stage 1 freeze (Stage 2, D-044). |
| Member 2 (M2) | Built the store pipeline (Phase 1) and the D1 vault with its traps (P4.1). On 10 Dec handed every open task to M1 (D-045). |
| Both | Final docs, video and submission. |

## How to read this file

- **Status:** `[ ]` not started, `[~]` in progress, `[x]` done, `[!]` blocked, `[-]` cut.
- **Depends on** lists the steps that must be done first. "None" means the step can start now.
- A step is done only when its definition of done is met, tests and ruff pass, docs are synced and this file is updated.
- Each member updates only their own steps. Changelog lines are appended. In a merge conflict, keep both sides.
- A commit cannot contain its own hash, so write `pending` in the changelog and fill in the hash during the next step.

## Now / Next / Blocked

| Member | Now | Next | Blocked |
| --- | --- | --- | --- |
| M1 | Paused on 11 Dec; work handed to Member 2 for review and finishing (see "Handover to Member 2") | Confirm the D1 Stage 1 questions and their `needs_chain` labels | Nothing |
| M2 | Review, enhance and finish: the handover list below | D1 freeze, D1 dev rounds, Stage 2 traps, D1 test runs, submission | D1 runs wait for Member 1's confirmation of the D1 questions |

Member 2's clone was reset to the new history on 9 Dec (D-023).

## Handover to Member 2 (11 Dec)

Everything is on `main`; nothing is kept only on Member 1's machine except tool settings. Built files
that are not committed are rebuilt by: `uv run python -m relatepack.d2 build` (D2 store) and
`uv run python -m relatepack.baselines index D1` / `... index D2` (baseline indexes, needs Ollama).

**State.** D2 is frozen (D-043) and its test split has run once on both models (3B and 7B), verified
against the frozen method (D-055, D-065). RelatePack loses to hybrid search on D2 accuracy; the README
says so beside prompt size (D-057). Causal direction, time-valid facts, the graph draft, constrained
output and prevention points are built (D-058, D-061 to D-064). 468 tests pass.

**Pending, in order:**

1. **D1 questions.** Member 1 confirms the 42 Stage 1 questions and their `needs_chain` labels
   (`eval/questions/d1.jsonl`, D-059). Then freeze: add the file's SHA-256 to `FROZEN` in
   `src/relatepack/datasets.py` and a DECISIONS entry, as D-043 did.
2. **D1 dev tuning,** at most three rounds, one change each, on the dev split only (D-051's rules).
   Round 1 is D-060 (search hits in the prompt), already built. Run with `--constrained` (arm G) and
   arm J; report strict and lenient decline rates side by side, comparing J with the baselines (D-066).
   Run every benchmark from a git worktree at the frozen method commit, with sparse checkout
   excluding `data/traps/` and the built stores linked in (D-065).
3. **Stage 2, traps (D-044).** Only after the D1 Stage 1 freeze is pushed: a DECISIONS entry opens
   the traps citing that commit; then write the trap probes (P7.3) and the trap map (P7.4) with the
   same checks and split, and freeze them before any method runs on D1. Root-cause questions about
   the open incidents (inc-201 to inc-207) belong here.
4. **D1 method freeze and test run:** `eval/make_protocol.py D1`, record the method commit, run the
   D1 test split once per model (3B, then 7B), generate the report. Trap results are reported
   separately.
5. **Verifier on real answers (P6.4):** label a sample of 3B answers by hand before the verifier sees
   them; publish detection and false-rejection rates.
6. **Not built yet:** D3 (P4.3), the static explorer (P9.1), spreading activation and pattern memory
   (P12.7, P12.8, keep only if dev improves), the retry (P11.2) and the other stretch steps.
7. **Submission:** final README and JUDGES.md pass (the 60-second tour still mentions the explorer
   as planned); record the video from `docs/submission/VIDEO_SCRIPT.md`; paste
   `docs/submission/DEVPOST.md` into Devpost (re-check every number against the README); run a
   secrets check over the whole history; make the repo public and add the topics `relate` and
   `relate-neo4j-hackathon`.

**Known issues.** The 7B D2 table names method commit `913b9a8` (frozen method `bbb0504` plus the
timing rule, D-065). The budget curve is dev-only and 3B-only. `docs/submission/` holds typed numbers
copied from the README; re-check them before use. The 3B D2 table's arm D timing is marked as skewed
by caching (D-056). On a laptop, run one heavy job at a time, start Ollama with
`OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1`, and expect about 50 minutes per D2 test run on 7B.

## Milestones

Every step is built in full; milestones set the order, not a reduced scope. The quality bar is in [CONTRIBUTING.md](../CONTRIBUTING.md#mission-and-quality-bar).

| ID | Milestone | Owner | Status | Reached when |
| --- | --- | --- | --- | --- |
| MS1 | Walking skeleton | M1 | [x] 2026-12-08, CI passed on `d0a24c7` | Built on a Cypher seed fixture (P3.4), so it does not depend on M2. The fixture, `relatepack compile`, IR with hash, a stub or local-model answer, `relatepack verify` and printed verdicts work end to end, and run in CI. Needs Phase 2, P3.1, P3.4, P5.0, P6.0 (verifier v0), and the parts of P5.1 and P5.2 that run on the fixture; those two steps are finished on the built store for MS2. P6.1's full checks come after MS1 |
| MS2 | Real data end to end | Both | [ ] | The same path works on D1 and D2 with the real anchor resolver, packer and verifier. Needs P4.1, P4.2, P5.1 to P5.3 and P6.1 |
| MS3 | Measured | M1 | [ ] | Benchmark results are committed and the README tables are generated from them. Needs P12.3 to P12.6, a keep-or-drop decision on P12.7 and P12.8, P8.2 and P8.3 |
| MS4 | Judge-ready | Both | [ ] | Explorer is live; `JUDGES.md`, demo and fresh-clone check are done; video is recorded. Needs P9.1 to P9.3, P10.1 and the video and fresh-clone parts of P10.2 |
| MS5 | Submitted | Both | [ ] | Submission is confirmed on Devpost. Needs P10.2 |

## Phase overview

| Phase | Owner | Status |
| --- | --- | --- |
| 0. Foundation | Both | [x] |
| 1. Data foundation | M2 | [x] |
| 2. Packer core | M1 | [x] |
| 3. CLI, doctor and MCP skeleton | M1 | [~] |
| 4. Datasets | D1 M2 (built); D3, D2 and adapters M1 | [ ] |
| 5. Compiler integration | M1 | [~] |
| 6. Verifier and MCP tools | M1 | [~] |
| 7. Questions | M1 | [ ] |
| 8. Baselines and benchmark | M1 | [ ] |
| 9. Judge experience | M1 | [ ] |
| 10. Submission | Both | [ ] |
| 11. Stretch (P1) | Unassigned | [ ] |
| 12. Reasoning features (P12.1 first) | M1 | [ ] |

## Modules

The numbers and priorities match "Feature modules" in [SPEC.md](SPEC.md#feature-modules).

| # | Module | Priority | Status | Owner | Plan steps |
| --- | --- | --- | --- | --- | --- |
| 1 | Adapters (`src/relatepack/adapters/`) | P0 | Built | M1 | P4.4 |
| 2 | Anchor resolver and expander (`src/relatepack/compiler.py`) | P0 | In progress: exact anchors; works on the seed graph | M1 | P5.0 to P5.2 |
| 3 | Packer (`src/relatepack/packer.py`, `intent.py`) | P0 | Built; causal direction to fix | M1 | P2.1 to P2.6, P12.1 |
| 4 | Typed verifier (`src/relatepack/verifier.py`) | P0 | Done: seven checks, grounding score and gate; measured on the seed graph | M1 | P6.0 to P6.2 |
| 5 | Baselines (`src/relatepack/baselines/`) | P0 | Built: arms A to E, chunk index in Relate (D-048) | M1 | P8.1 |
| 6 | Benchmark (`eval/`) | P0 | Runner, aliases and report built; runs pending | M1 | P8.0, P8.2, P8.3 |
| 7 | MCP server (`src/relatepack/mcp_server.py`) | P0 | Built (`ask`, `compile_context`, `verify_citations`, resources) | M1 | P3.3, P6.3 |
| 8 | CLI (`src/relatepack/cli.py`) | P0 | Built (`ask`, `serve`, `compile`, `verify`, `d2`, `bench`, `report`, `doctor`, `demo`, `graph`) | M1 | P3.1, P3.2, P9.2 |
| 9 | Static explorer (`site/`) | P0 | Planned | M1 | P9.1 |
| 10 | Text-to-Cypher baseline (arm F) | P1 | Planned | Unassigned | P11.3 |
| 11 | Relate extension (`extension/`) | P1 | Planned | Unassigned | P11.1 |
| 12 | One retry when the verifier fails | P1 | Built in `ask` (`retry=1`) and arm L (D-067) | M1 | P11.2 |
| 13 | Agent skill and MCP config | P1 | `mcp_config.example.json` built; skill planned | M1 (config), unassigned (skill) | P3.3, P11.4 |
| 14 | Receipted model calls | P1 | Planned | Unassigned | P11.5 |
| 15 | Agent A/B test | P1 | Planned | Unassigned | P11.6 |
| 16 | `compare_baseline` and `simulate_ablation` MCP tools | P2 | Planned | Unassigned | Deferred (P2) |
| 17 | React and FastAPI inspector | P2 | Planned | Unassigned | Deferred (P2) |
| 18 | Snapshot diff | P2 | Planned | Unassigned | Deferred (P2) |
| 19 | Browser runtime | P2 | Planned | Unassigned | Deferred (P2) |
| 20 | Time-valid facts | P0 | Built (D-061) | M1 | P12.3 |
| 21 | Prevention points | P0 | Built (D-064) | M1 | P12.4 |
| 22 | Graph-drafted answer | P0 | Built (D-062) | M1 | P12.5 |
| 23 | Constrained output | P0 | Built (D-063) | M1 | P3.6, P12.6 |
| 24 | Spreading activation | If dev results improve | Planned | M1 | P12.7 |
| 25 | Pattern memory | If dev results improve | Planned | M1 | P12.8 |

## Phase 0: Foundation

Audited against the repo on 8 Dec 2026.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P0.1 | Both | None | Repo, licence, uv project, Python 3.11, `relate-db` 1.5.0 pinned; GitHub topics set | [x] | main | 2026-12-07 | `LICENSE` (MIT), `pyproject.toml`, `uv.lock`, `.python-version`; commits `58e12ed`, `48d5005`. Topics set manually; `relate` and `relate-neo4j-hackathon` confirmed on GitHub on 8 Dec. |
| P0.2 | Both | P0.1 | Spec, contributor rules, README with diagrams, decision log and CI workflow | [x] | main | 2026-12-07 | `docs/SPEC.md`, `CONTRIBUTING.md`, `README.md` (six diagrams), `docs/DECISIONS.md`, `.github/workflows/ci.yml`; commit `48d5005`. CI passed on `02b0729`. |
| P0.3 | Both | P0.1 | Dialect probes pass and findings are recorded | [x] | main | 2026-12-07 | `tests/test_relate_dialect.py`, `docs/relate-dialect-findings.md`; commit `6dab340`. All pass locally. CI runs the vault probes too since 9 Dec. |
| P0.4 | Both | P0.2 | Tagline in README, SPEC and CONTRIBUTING.md | [x] | main | 2026-12-08 | `README.md`, `docs/SPEC.md` (title and Positioning), `CONTRIBUTING.md`; commit `02b0729`, D-009. |
| P0.5 | Both | P0.2 | Lessons log, query lint, "How we work" and the pre-public review item | [x] | main | 2026-12-08 | `docs/LESSONS.md` (L-001 to L-012), `tests/test_query_lint.py`, `README.md`, `docs/SPEC.md` (compliance checklist). Commit `ce4f4fe`. |

## Phase 1: Data foundation

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P1.1 | M2 | None | `src/relatepack/store.py` has `open_store(path, read_only=True)`, which refuses missing paths; a test verifies the read-only option; every documented store command uses `--read-only` | [x] | m2/open-store | 2026-12-09 |
| P1.2 | M2 | P1.1 | `scripts/build_store.py` (`--vault`, `--out`) opens the vault first with `--snapshot-format markdown`, clones with `--to-snapshot-format parquet`, creates the `:Entity(id)` constraint and writes `data/MANIFEST.json` (counts per label and type, SHA-256, `relate-db` and CLI versions, deterministic order, no timestamps). It is idempotent; if `.rl` bytes are not stable, it hashes a canonical sorted export instead. What is committed or ignored in the vault's `.relate/` folder is decided and logged | [x] | m2/open-store | 2026-12-09 |
| P1.3 | M2 | P1.2 | `docs/DATA_GUIDE.md` covers layout, required properties, ISO 8601 times, map form for `MODIFIED {diff}` and `DEPENDS_ON {protocol}`, the plain `[[...]]` link each map-form type also needs, the first open rewriting notes, and two example notes. `tests/fixtures/mini_vault/` has an end-to-end build test (skipped without the Relate CLI) | [x] | m2/open-store | 2026-12-09 |
| P1.4 | M2 | None | `data/traps/` is ignored by git except for a committed README; `eval/questions/README.md` defines the schema (`id`, `dataset`, `split`, `group`, `question`, `gold_node_ids`, `expects_abstain`, `notes`); `tests/test_questions_schema.py` checks it. **Addition (9 Dec):** the schema also has `gold_chain`, `gold_prevention`, `gold_rule` and `as_of`, empty where they do not apply; `data/traps/*` is already in `.gitignore`, its README is not written | [x] | m2/open-store | 2026-12-09 |

## Phase 2: Packer core

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P2.1 | M1 | None | `src/relatepack/graph.py` has `Node`, `Edge` and `Subgraph` with deterministic ordering, with tests | [x] | m1/graph-model | 2026-12-08 |
| P2.2 | M1 | P2.1 | The time-order rule is enforced in Python over candidate edges; the decision is logged (next free ID, D-010 on 8 Dec) and Q-002 is closed; a comparison table is in the spec; bridges are found by BFS (max 4 hops) with `(src_id, rel_type, dst_id)` tie-breaks | [x] | m1/time-order-bridges | 2026-12-08 |
| P2.3 | M1 | P2.2 | `deletion_minimal` proof core; `NO_GROUNDED_PATH` with `gaps_report`; budget-floor rule | [x] | m1/proof-core | 2026-12-08 |
| P2.4 | M1 | P2.3 | Frontier fill with the v1.0 score and tie-breaks; `render()` writes the IR with stable `[Nxx]` aliases and a header (sha256, budget, used, proof_edges, fill_edges); compact TOON form; `PackResult` | [x] | m1/pack-render | 2026-12-08 |
| P2.5 | M1 | P2.4 | `tests/test_packer.py` covers connectedness, minimality, no path, budget floor, time order, determinism (repeated and shuffled input) and budget respected | [x] | m1/packer-intent | 2026-12-08 |
| P2.6 | M1 | P2.4 | Packer revision. `src/relatepack/intent.py` classifies intent and target from `profiles/intent.yaml`, and both are in the IR header; the time rule and the allowed edge types depend on the intent; the visited state is (node, path state); single-anchor questions with a target pin the top 3 candidates; recency uses a graph reference; aliases are unique across the store. Tests cover a shorter invalid path, a hub shortcut, candidates and 5,000 ids | [x] | m1/packer-intent | 2026-12-08 |

## Phase 3: CLI, doctor and MCP skeleton

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P3.1 | M1 | None | `src/relatepack/cli.py` has `index`, `compile`, `verify`, `bench`, `report`, `doctor` and `demo`; unimplemented commands exit 2; the console script is `relatepack.cli:main` | [x] | m1/skeleton | 2026-12-08 |
| P3.2 | M1 (from M2) | P3.1, P1.2 | `doctor` prints a pass/warn/fail table for Python 3.11, the `relate-db` pin, the Relate CLI, the store and MANIFEST hash, and Ollama with `RELATEPACK_MODEL` (localhost only) | [x] | m1/benchmark | 2026-12-10 |
| P3.3 | M1 | P1.1 | `src/relatepack/mcp_server.py` on MCP SDK 2.x, with names checked in the installed package: `compile_context` and `verify_citations` stubs, resources `relatepack://schema` and `relatepack://node/{id}`, in-memory client tests and `mcp_config.example.json` | [x] | m1/benchmark | 2026-12-10 |
| P3.4 | M1 | None | `tests/fixtures/seed.cypher` is a small D1-schema graph (every label and relationship type, including `RESOLVED_BY`) that loads into an in-memory Relate database. MS1 runs on it, in CI, without the vault or the built store | [x] | m1/skeleton | 2026-12-08 |
| P3.5 | Both | None | Ollama is installed on both machines, with the 3B and 7B models pulled, and the baselines' embedding model on the benchmark machine; exact tags and digests are recorded for P8.2 | [ ] | | |
| P3.6 | M1 (from M2) | P3.5 | The Ollama client in `src/relatepack/answer.py`, which M1 built with the stub in the skeleton, also returns the model's own token counts and timings, and is tried with the real 3B model | [x] | m1/benchmark | 2026-12-10 |

## Phase 4: Datasets

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P4.1 | M2 | P1.2, P1.3, P1.4 | D1 is in `data/vault/`: about 50 notes and 8 services per the spec schema, with 15+ traps per the spec's trap table. The trap list is in `data/traps/`, committed on `m2/d1-vault` and kept off Member 1's disk until Stage 2 (D-044). `data/eng_vault.rl` and `data/MANIFEST.json` are built; the vault is committed after the first open. **Schema addition (8 Dec, from P2.6):** resolved incidents link to their fix with `(Incident)-[:RESOLVED_BY]->(PR)`, where the PR's `merged_at` is not before `occurred_at`. **Schema addition (9 Dec, for Phase 12):** validity intervals, the value each `MODIFIED` edge set, resolved past incidents, and no `CAUSED_BY` on incidents used in root-cause questions; see "Data and schema" in the spec. New trap types: expired dependency, redundant route, and the same pattern with a different cause | [x] | m2/d1-vault | 2026-12-09 |
| P4.2 | M1 | P1.1 | D2 (Relate docs graph) has a fetch script (`python -m relatepack.d2 fetch`, pinned by SHA-256) and loads into its own `.rl` (`build`); the licence allows a copy, which is committed in `data/external/d2/` with its licence (Q-004, D-035) | [x] | m1/d2-docs-graph | 2026-12-09 |
| P4.3 | M1 (from M2) | P1.2 | D3 (relate-ideas vault, CC-BY-4.0) has a fetch script and a `.rl`. First dataset to cut | [ ] | | |
| P4.4 | M1 | P1.1 | `src/relatepack/adapters/` has `RelateStoreAdapter` (any `.rl`, schema found with `db.labels` and related procedures) and `RelateVaultAdapter`; `ObsidianAdapter` only if time allows. Built as `src/relatepack/adapters.py`: `open_source` takes a store or a vault folder; `schema` reads labels and types. No Obsidian adapter: a vault is already markdown | [x] | m1/night | 2026-12-11 |

## Phase 5: Compiler integration

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P5.0 | M1 | P2.6, P3.4 | Relate-native constrained bridge search: the intent's edge types and time rule are applied inside the Cypher path search (max 4 hops, sorted), not after it. Every new form is probed first and recorded in `docs/relate-dialect-findings.md`. Tests compare it with the Python search on random graphs; which one the compiler uses is logged as a decision that updates D-010 | [x] | m1/skeleton | 2026-12-08 |
| P5.1 | M1 | P1.1, P1.2 | Anchor resolver: exact `:Entity(id)` and name match, then Relate full-text search, sorted by score and id, with no embeddings (D-024). A weak or tied full-text match is reported, not guessed. It works without Ollama. Done on the fixture: exact id, name and key match, then full-text (D-033); P1.2 now builds the `entity_text` index | [~] | m1/skeleton | |
| P5.2 | M1 | P5.0, P5.1, P2.5, P2.6, P4.4 | The expander uses only verified Cypher forms, sorted before every `LIMIT`; load, classify, anchors, expand and pack are wired together; aliases are made from every id in the store; a single anchor with a target expands 4 hops, not 2, so that every candidate is in the graph; target labels are inferred from the store's labels via `db.labels()`; a store without a profile gets a default one (lookup, all edge types, no time filter). Done on the fixture: everything except the adapter (P4.4); the generic profile and targets from `db.labels()` are built (D-033). The 4-hop expansion is slow around hubs (see the dialect findings, probe 9): measure it on D2 | [~] | m1/skeleton | |
| P5.3 | M1 | P5.2, P3.1, P4.1, P4.2, P7.1 | `relatepack compile` works end to end on D1 and D2; a compile-twice hash test passes on real questions; compile time is measured | [ ] | | |

## Phase 6: Verifier and MCP tools

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P6.0 | M1 | P2.6 | The verifier works on per-compilation in-memory Relate graphs: the packed facts of each compilation are loaded into their own `:memory:` database, and the checks are Cypher queries on it. Verifier v0 (`src/relatepack/verifier.py`) checks that each cited alias exists and that a typed, correctly directed path joins the cited nodes, with a verdict per sentence; the supersession query comes with P6.1. Compilations cannot affect each other. The "in-memory" wording in README.md and SPEC.md is updated to include this use | [x] | m1/skeleton | 2026-12-08 |
| P6.1 | M1 | P2.4, P3.1, P6.0 | `src/relatepack/verifier.py` has the seven checks, verb classes in YAML, four verdicts, `grounding_score` and gate mode; `relatepack verify` works | [x] | m1/verifier | 2026-12-09 |
| P6.2 | M1 | P6.1 | At least 20 correct and 20 wrong answers on the seed graph, covering every check; `eval/verifier_eval.py` writes detection and false-rejection rates per check to `eval/results/verifier_seed.json`, and the README table from them. An invariant test shows that the verifier accepts what the packer proves | [x] | m1/verifier | 2026-12-09 |
| P6.4 | M1 | P3.5, P5.3, P6.2 | The verifier on real model answers: a sample of the 3B model's answers to dev questions is labelled by hand, sentence by sentence, before the verifier sees it. Its false-rejection and detection rates on these answers go to `eval/results/verifier_real.json`, beside the seed-graph table, through a generated README table. The gate deletes what it rejects, so this is the number that matters | [ ] | | |
| P6.3 | M1 | P3.3, P5.2, P6.1 | MCP `compile_context` and `verify_citations` are implemented and tested | [x] | m1/benchmark | 2026-12-10 |

## Phase 7: Questions

P7.1 and P7.2 are done by M1, who did not build the data and has not seen the trap list. Since M2's handover (D-045), M1 also does P7.3 and P7.4, in two stages (D-044): Stage 1 writes and freezes the main D1 questions with `data/traps/` kept off M1's disk by sparse checkout; Stage 2 opens the traps only after that freeze is pushed and the reasoning features are built, then writes and freezes the trap probes before any method runs on D1.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P7.1 | M1 | P1.4, P4.1, P4.2 | At least 60 D1 questions (including trap-targeted ones and 8+ "not enough information") and 46 D2 questions, written from the notes without opening `data/traps/`; gold node IDs; 30% dev, 70% test. Includes prevention questions, with some whose answer is "no single prevention point" | [ ] | | |
| P7.2 | M1 | P7.1 | Questions are committed, the commit hash is in `docs/DECISIONS.md`, and `eval/questions/` is never edited again. Frozen before any weight tuning. D2 frozen (D-043); D1 and D3 to follow | [~] | m1/d2-questions | |
| P7.3 | M1 (from M2) | P1.4, P4.1 | Trap-probe set: at least one probe question per planted trap, kept apart from the benchmark questions, never used for tuning, and reported separately as written by the data author. M2 wrote first probes in `data/traps/`; M1 finishes them from the trap map in Stage 2 (D-044) | [~] | | |
| P7.4 | M1 (from M2) | P7.2, P7.3 | Trap map, made only after the freeze: which frozen questions and probes meet which trap, and the trap entity that counts as falling for it. The questions are not changed. P8.2 uses it to score traps | [ ] | | |

## Phase 8: Baselines and benchmark

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P8.0 | M1 | P5.3, P7.2, P12.7, P12.8 | Scoring weights are tuned on the dev split only, then frozen: the weights and the commit hash are in `docs/DECISIONS.md` before any test-split run, and they do not change afterwards | [ ] | | |
| P8.1 | M1 (from M2) | P4.1, P4.2, P5.1 | `src/relatepack/baselines/` has A vector top-8, B hybrid search top-8, C naive two-hop dump at the same budget, D vector plus one hop, and E full context (D1 only). Built (D-048); D1 index waits for D1 questions | [~] | m1/benchmark | |
| P8.2 | M1 (from M2) | P3.5, P12.6, P8.0, P8.1, P5.3, P6.1, P7.2, P7.4 | `eval/run_benchmark.py` runs arms A to E, G (RelatePack) and H (with verifier gate) on Ollama at temperature 0 with a fixed seed, 3 runs. It records `prompt_eval_count`, time to first token and compile time, and scores by gold ID with no LLM judge. One JSON file per dataset, model and arm is in `eval/results/`. The 3B model runs first, the 7B overnight. Hardware is recorded. **Addition (9 Dec):** arms I (graph draft, no model) and J (no constrained output); if P11.2 is built, results with and without the retry | [ ] | | |
| P8.3 | M1 (from M2) | P8.2 | `eval/make_report.py` writes the README results tables and `docs/budget-curve.png` (150 to 1,200 tokens for arms B, C and G); all numbers come from the results files | [~] | m1/benchmark | |

## Phase 9: Judge experience

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P9.1 | M1 (from M2) | P5.3, P6.2, P8.2 | `site/` is a static explorer with precomputed compilations for 10 questions: flat chunks versus IR, token counts, graph view, and the verifier on planted-error answers. A GitHub Pages workflow exists; the live page is confirmed in P10.1, once the repo is public | [ ] | | |
| P9.2 | M1 | P3.2, P5.3, P6.1, P8.3 | `relatepack demo` works offline (precomputed answers when Ollama is absent); the README 60-second tour is filled from results; CI compiles and verifies on the committed store | [~] | m1/benchmark | |
| P9.3 | M1 (from M2) | P9.2 | `JUDGES.md` covers macOS, Linux and Windows, with copy-paste commands and the expected output of each (moved from P9.2) | [x] | m1/benchmark | 2026-12-10 |

## Phase 10: Submission

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P10.1 | Both | P9.1, P9.2, P9.3 | Pre-public review done (`docs/LESSONS.md`, `CONTRIBUTING.md`); repo is public; topics, CI badge and the live explorer are confirmed | [ ] | | |
| P10.2 | Both | P10.1 | Video recorded (script in the spec); Devpost text has "How we differ" (\[n\] = baselines that actually ran) and the additional-info answers; fresh-clone test passes; submitted | [ ] | | |

## Phase 11: Stretch (P1)

Only when Phases 1 to 10 are done.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P11.1 | Unassigned | Phases 1 to 10 | `relate run pack` extension | [ ] | | |
| P11.2 | M1 (from M2) | Phases 1 to 10 | One retry: when the verifier fails an answer, the same model is called at most once more, with the failed checks. A second failure returns the graph draft. Tests prove there is never a third call; both calls count in tokens and time (D-025) | [ ] | | |
| P11.3 | Unassigned | Phases 1 to 10 | Text-to-Cypher arm F | [ ] | | |
| P11.4 | Unassigned | Phases 1 to 10 | `SKILL.md` | [ ] | | |
| P11.5 | Unassigned | Phases 1 to 10 | Receipted model calls | [ ] | | |
| P11.6 | Unassigned | Phases 1 to 10 | Agent A/B test | [ ] | | |

## Phase 12: Reasoning features

Numbered last, but not done last: P12.1 comes before any other feature work, and P12.3 to P12.6 come before the benchmark. M1 builds these features since M2's handover (D-045), before the traps are opened (Stage 2, D-044), so the whole method is fixed before anyone on the team sees them. M1 runs the dev comparison for P12.7 and P12.8 and makes the keep-or-drop decision (D-030). The design is under "Reasoning features" in [SPEC.md](SPEC.md#reasoning-features).

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P12.1 | M1 (from M2) | P2.6 | Causal direction per edge type in `intent.yaml`, enforced in `_search`, `edge_ok` and the compiler's `SHORTEST` pattern, and consistent with the verifier. A test shows that a PR to a service that only depends on the failing one is not a cause, and that a PR to a dependency still is. The brute-force and Relate comparisons cover direction. Settles Q-009, with M1's agreement | [x] | m1/night | 2026-12-11 |
| P12.2 | M1 (from M2) | P3.5 | Probes are recorded: how Relate returns dates and validity intervals on edges, including from a vault, and how Ollama handles enums, abstention and cut-off output on the 3B model | [ ] | | |
| P12.3 | M1 (from M2) | P12.1, P12.2, P3.4 | Time-valid facts, compiled as of the incident. Tests reject expired links and changes rolled back before the incident, show the value at that time, and still find the later fix | [x] | m1/night | 2026-12-11 |
| P12.4 | M1 (from M2) | P12.3 | Prevention points on the full time-valid graph, without `CAUSED_BY`. Results match brute force on random graphs, and a redundant route gives "no single prevention point" | [x] | m1/night | 2026-12-11 |
| P12.5 | M1 (from M2) | P12.4 | Graph-drafted answer: every filled slot cites graph facts, a missing one says "unknown", and it works without a model | [x] | m1/night | 2026-12-11 |
| P12.6 | M1 (from M2) | P12.2, P12.5, P3.6, P6.1 | Constrained output: answers use only the pack's steps and entities or abstain; output that does not parse falls back to the draft; the verifier checks the sentences | [x] | m1/night | 2026-12-11 |
| P12.7 | M1 (from M2) | P12.6, P5.3, P7.2 | Spreading activation is deterministic and compared on the dev split; kept only if results improve, and the decision is logged either way | [ ] | | |
| P12.8 | M1 (from M2) | P12.6, P5.3, P7.2, P4.1 | Pattern memory uses only incidents resolved before the one asked about, and is compared on the dev split; kept only if results improve, and the decision is logged either way | [ ] | | |

## Cut order

Cut from the top first:

1. Phase 11.
2. D3 (P4.3).
3. Arm D.
4. `ObsidianAdapter`.
5. The explorer's live graph view (keep the tables).
6. D2 questions reduced to 30.

## Changelog

| Date | Step | Commit | What changed |
| --- | --- | --- | --- |
| 2026-12-08 | P0.1 to P0.5 | `130b0b8` | Plan created; Phase 0 audited against the repo and marked done. |
| 2026-12-08 | P2.1 | `643bb7b` | Graph model added: `Node`, `Edge` and `Subgraph` with a fixed order, and tests. |
| 2026-12-08 | MS1 to MS5 | `b19d179` | Milestones added. |
| 2026-12-08 | P2.2 | `f194c33` | Time-order rule and bridge search added, checked against brute force and Relate; D-010 logged, Q-002 closed. |
| 2026-12-08 | P2.3 | `8345d8a` | Minimal proof core, `NO_GROUNDED_PATH` with a gaps report, and the budget-floor rule added. |
| 2026-12-08 | P2.4 | `9deb57c` | Scored fill, text IR, TOON form, citation aliases and `PackResult` added; offline token counts; D-011, D-012 and L-013 logged. |
| 2026-12-08 | P2.5, P2.6 | `18b0897` | Question intent and target, intent-scoped time rule and edge types, target candidates, graph-relative recency and store-wide aliases added, with the combined packer test suite; D-013 to D-017 logged. |
| 2026-12-08 | MS1, P3.4, P3.5, P5.0, P6.0, P7.3, P7.4, P8.0 | `18b0897` | Steps added. MS1 now runs on a Cypher seed fixture and does not depend on M2. `RESOLVED_BY` added to the D1 schema and noted under P4.1. |
| 2026-12-08 | P3.2, P5.2, P9.2, P9.3 | `6916960` | `doctor` (P3.2) and `JUDGES.md` (now P9.3) moved to M2; target labels from `db.labels()` and a default profile noted under P5.2; L-014 logged. |
| 2026-12-08 | MS1, P3.1, P3.4, P5.0, P5.1, P5.2, P6.0 | `d0a24c7` | Walking skeleton on the seed fixture: bridge search in Relate, compiler, stub and Ollama answerers, verifier v0, `compile` and `verify` commands, end-to-end tests and a CI step; D-018 to D-020 and L-015 logged. MS1 uses verifier v0; P6.1 comes after it. Agents no longer commit. |
| 2026-12-09 | MS1, README | `d06cd14` | MS1 reached: CI passed. README shortened for judges; detailed diagrams and the correctness checks moved to `docs/ARCHITECTURE.md`, and the module table to this file; D-021 logged. |
| 2026-12-09 | P6.1, P6.2 | `782fad8` | Verifier completed: time order, values, supersession, grounding score and gate. A causal claim may now be as long as the packer may prove. Answer set, generated results table and the packer-verifier invariant test added; D-022, Q-009 and L-016 logged. P6.2 runs on the seed graph, so it no longer waits for P4.1. |
| 2026-12-09 | History | `371aefd` | Attribution lines removed from the whole history and commit hashes in this file updated; commit-msg hook added; D-023 logged, L-017 updated. |
| 2026-12-09 | Plan | `9a29def` | Note for Member 2 on re-cloning after the history rewrite. |
| 2026-12-09 | P3.5, P3.6, P5.0, P5.1, P11.2, Phase 12 | `d78a1db` | New direction (D-024 to D-029 and D-032): Phase 12 and P3.6 added; anchors use full-text search; P11.2 is now one retry; dates removed after the deadline was extended. Additions noted for M2 under P1.4, P4.1 and P8.2. `data/traps/*` is ignored. L-018 to L-020 logged. |
| 2026-12-09 | P3.6, P11.2, Phase 12 | `d78a1db` | Assigned to M2, with dev checks by M1 (D-030). |
| 2026-12-09 | P3.2, P4.2, P4.3, P4.4, P9.3 | `d78a1db` | Moved from M2 to M1 so that the open steps are split equally. |
| 2026-12-09 | P3.2, P4.3, P9.3 | `d78a1db` | Moved back to M2, because M1 has already done the six steps of Phase 2 (D-031). |
| 2026-12-09 | P3.6, P12.1, modules | `d78a1db` | Merged main. M2's decisions are now D-024 to D-032 and lessons L-018 to L-020. P3.6 is reduced to what `answer.py` lacks. |
| 2026-12-09 | Plan | `c9c085e` | Merged main after the history rewrite. M2's headline decision is now D-032, because main uses D-023. M2's clone was reset to the new history. |
| 2026-12-09 | P1.1 | `6dfe971` | Added `.gitattributes` for LF line endings, `src/relatepack/store.py` (`open_store`), and `tests/test_store.py`; wired `cli.open_source` to `open_store`. |
| 2026-12-09 | P1.2, P1.3, P1.4 | `6dfe971` | Built `scripts/build_store.py`, `docs/DATA_GUIDE.md`, `tests/fixtures/mini_vault/`, `tests/test_build_store.py`, `data/traps/README.md`, `eval/questions/README.md`, and `tests/test_questions_schema.py`; CI installs the Relate CLI. D-036, Q-011 and L-023 to L-025 logged (renumbered twice after main). P1.4 stays open until it has the fields that PR #10 adds. |
| 2026-12-09 | P1.4, Phase 1 | `fad6bf9` | Merged main. P1.4 done: the question schema has `gold_chain`, `gold_prevention`, `gold_rule` and `as_of`, and rejects unknown fields. Phase 1 is complete. |
| 2026-12-09 | P5.1, P5.2 | `f9846fa` | Full-text anchors with a strict rule for weak, tied and unknown names; generic profile for other schemas; `anchor_matches` in the compilation; full-text index in the seed fixture; probe 12; D-033 and L-021 logged. |
| 2026-12-09 | Plan | `4dbc1fd` | Merged main (PR #13). M2's new decision is D-034 and its lessons L-022 to L-024; renumbered to D-036, Q-011 and L-023 to L-025 in the next merge, because main uses D-034, Q-010 and L-022. |
| 2026-12-09 | P4.2 | `e8ebabe` | D2 committed with its licence and built by `python -m relatepack.d2`; it loads on `relate-db` 1.5.0. Expansion and bridge search rewritten after a D2 compile took 257 s (now about 0.1 s); stricter anchors for ordinary words; Q-004 decided; D-034, D-035 and L-022 logged. |
| 2026-12-09 | P6.4, Q-009, Q-010 | `4575302` | P6.4 added (verifier on real model answers); Q-009 closed with D-027, on condition that the verifier reads the same directions; Q-010 proposes a workload split; README and ARCHITECTURE show prevention points as planned. |
| 2026-12-09 | Plan | `4929a3b` | Merged main into `m2/open-store` (Member 1, with Member 2's agreement): Member 2's D-034, Q-010 and L-022 renumbered to D-036, Q-011 and L-025. |
| 2026-12-09 | P1.2, P7.1 | `b6c9fb5` | The store build creates the full-text index the anchors need, with a test. `tests/test_question_gold_ids.py` checks that every gold id, chain step and prevention link in `eval/questions/` exists in its dataset's store. |
| 2026-12-09 | Tests | `a363400` | Duplicate verifier rows removed (the published case set covers them), the later-fix test collapsed into one loop, the smoke test deleted: 425 items to 392, 215 functions to 214. CONTRIBUTING.md has a Tests section to keep the suite lean. |
| 2026-12-10 | History | pending | Tool names and tool-only configuration removed from every commit; `AGENTS.md` is now `CONTRIBUTING.md`, rewritten as a team document with the docs-sync and Cypher rules; commit hashes in this file updated; D-037 logged. |
| 2026-12-10 | README | pending | README rewritten for judges: pitch, quick start with real output, how it uses Relate, D2 commands, data table, verifier results, benchmark arms, status table and licence. |
| 2026-12-10 | P7.1 | pending | 40 D2 questions in `eval/questions/d2.jsonl`, every gold id and chain step checked against the built D2 store; groups follow the chain's hop count; Q-012 opened on scoring negative questions. Not frozen yet. |
| 2026-12-10 | P7.1, Q-012 | pending | Question checks (`eval/check_questions.py`, D-038) added, and eight D2 questions reworded to pass; `needs_chain` added to the format and the questions (D-040, values proposed for confirmation); scoring of abstentions and denials decided (D-039, closes Q-012); eval README with the drafting disclosure. Not frozen yet. |
| 2026-12-10 | P7.1 | pending | Six needs_chain questions added to D2 (d2-041 to d2-046, D-041): 46 questions, 10 one-hop, 12 two-hop, 16 three-to-four-hop, 8 negative; 14 dev, 32 test; needs_chain 11 true, 17 false. All 46 pass the question checks and the gold-id test. Not frozen yet. |
| 2026-12-10 | P7.1, P7.2, D-039 | pending | Counts table generated by `eval/check_questions.py` and tested; five D2 questions reworded after a stricter check (D-042), so the freeze waits for Member 1; strict abstention headline and expanded denial matching (D-039) in `src/relatepack/abstention.py`, with a test that no arm's context primes an abstention; slow D2 bridge search found (L-026). |
| 2026-12-10 | P7.2 | `8215275` | D2 questions frozen: SHA-256 in D-043, `tests/test_frozen_questions.py` fails if the file changes. |
| 2026-12-10 | Plan, D-044, D-045 | pending | Member 2 handed over every open step; owners updated. D1 traps pinned (tree `ba8ed2f5`) and handled in two stages. |
| 2026-12-09 | P4.1 | `2ff93a9` | Built D1 vault (`data/vault/`), `data/eng_vault.rl`, `data/MANIFEST.json`, `data/vault_SOURCES.md`, and `tests/test_d1_vault.py`: 100 notes (the plan said about 50), committed without `.relate/` (Q-010 is still open). |
| 2026-12-09 | P7.3 | `2ff93a9` | probes written; kept in `data/traps/` until P7.2, then committed. |
| 2026-12-10 | P4.1 | pending | Merged `m2/d1-vault` into `m1/d1-merge` with a normal merge, keeping Member 2's history; PLAN and DATA_GUIDE conflicts resolved keeping both sides; trap files stay hidden by sparse checkout (D-044). |
| 2026-12-10 | P5.2, P5.3 | pending | Slow D2 bridge search fixed (L-026): all 46 D2 questions compile in under 2 s (median 0.07 s, slowest 0.22 s), Relate's bridges match the Python search on 41 pairs, and every Python fallback is a warning. 20 of 46 D2 questions find no anchor; measured in the dev pilot. |
| 2026-12-10 | P3.5, D-046 | pending | Models chosen: Qwen 2.5 3B and 7B (one family, comparable token counts) and `nomic-embed-text` for baseline embeddings; reference machine Apple M5, 16 GB, macOS 27.0.1. Ollama installed with Homebrew. "8B" replaced by "7B" in the docs. Q-003 and Q-007 closed. |
| 2026-12-10 | P3.6, P8.1, P8.2, P8.3 | pending | Benchmark built: the Ollama client streams and returns the model's token counts and time to first token; one shared answer instruction; baselines A to E inside Relate (D-048); D2 aliases generated (D-039); `eval/run_benchmark.py` with frozen-file and protocol guards, raw replies and resume; `eval/make_report.py` writes README tables. Timing rules D-047; test runs wait for P12.5 and P12.6 (D-049). |
| 2026-12-10 | Ops | pending | Heavy jobs made laptop-friendly: the baseline index caches embeddings batch by batch (16 at a time, 2 s pauses) and resumes after a stop; the benchmark pauses 1 s between model calls and resumes; Ollama runs with one model and one request at a time. |
| 2026-12-10 | P3.2, P3.3, P6.3, P9.2, P9.3, P8.3 | pending | `relatepack doctor`, `demo` and `graph`; MCP server with `compile_context`, `verify_citations` and two resources; JUDGES.md; `requirements.txt` from `uv.lock`; README in the official template; D2 tuning rounds 1 and 2 (D-050 to D-052) and the dev budget curve (`docs/budget-curve.svg`). |
| 2026-12-10 | Audit | pending | Repo audit fixes: a cut-off model stream is an error, not a 0-token answer; a half-written raw line no longer stops a resume; the three unimplemented commands are gone; `polars` removed; one vector query for arms A and D; budget runs left out of the main tables; command line and MCP use the benchmark's search (D-053). |
| 2026-12-10 | P8.2 | pending | D2 test split run once on the 3B model under the frozen protocol (D-055); raw replies and summaries committed, README tables generated. |
| 2026-12-11 | P12.1, D-056 to D-058 | pending | Causal direction built and shared with the verifier (D-058); timing rule with no cross-arm caching (D-056); headline that holds and generated result sentence (D-057). |
| 2026-12-11 | P4.4 | pending | Adapters: `--store` takes a Relate store or a markdown vault folder, which is built into a temporary store and never written; the vault build moved to `src/relatepack/vault.py`, with `scripts/build_store.py` kept as its command. |
| 2026-12-11 | P7.1 | pending | D1 Stage 1: 42 questions drawn blind by `eval/draw_d1_questions.py` (D-059); all pass the D-038 checks and the gold-id test; disclosure in the eval README. Waiting for Member 1's confirmation; not frozen. |
| 2026-12-11 | D1 method | pending | Top search hits join the prompt when search found the anchors (D-060), built and tested; evaluated on D1 dev once the D1 questions are frozen. Video script and Devpost draft kept local, outside git. |
| 2026-12-11 | P12.3 | pending | Time-valid facts (D-061): causal questions compiled as of the incident; expired links and rolled-back changes excluded; `as_of` in header and hash. Quick-start hash in README and JUDGES.md updated. |
| 2026-12-11 | P12.5 | pending | Graph-drafted answer and arm I (D-062): no model, the best candidate first, every sentence checkable. |
| 2026-12-11 | P12.6 | pending | Constrained output and arm J (D-063), tested against a stand-in server; the real-model check waits for the 7B run to finish. |
| 2026-12-11 | P12.4 | pending | Prevention points (D-064) in the compilation file and `compile` output; matches brute force; a redundant route gives none. |
| 2026-12-11 | P8.2 | pending | D2 test split run once on the 7B model (D-056 timing), verified against the frozen method: 576 of 576 prompt hashes equal the 3B run's (D-065). Local commits `26ebe92`, `da3a75b` and `f38ebb1` carry partial copies of the 7B raw files, staged while the run was writing; all 18 are exact byte prefixes of the final files, so nothing in them disagrees with the committed results. History is not rewritten. |
| 2026-12-11 | Handover | pending | Work paused and handed to Member 2: pending list under "Handover to Member 2"; video script and Devpost draft moved into `docs/submission/`; a stray empty file `57344` removed. |
| 2026-12-11 | P8.2, D-067 | pending | Refactored `answer_compilation` in `src/relatepack/ask.py`, added benchmark arms K and L in `src/relatepack/bench.py` and the status table in `eval/make_report.py` (D-067). |
