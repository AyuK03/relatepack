# Build plan

**Deadline:** Fri 11 Dec 2026, 6:00 PM PST = Sat 12 Dec 2026, 7:30 AM IST. Nothing new after Friday evening IST; Saturday is buffer only.

[SPEC.md](SPEC.md) says what to build; this file says who builds it, in what order, and what is done. How a work session runs is in "Session protocol" in [AGENTS.md](../AGENTS.md#session-protocol).

## Team

| Member | Owns |
| --- | --- |
| Member 1 (M1) | Engine: graph model, packer, compiler, verifier, CLI and MCP. Also writes the benchmark questions, so never sees `data/traps/`. |
| Member 2 (M2) | Data and evaluation: store pipeline, D1 vault and traps, D2 and D3, baselines, benchmark runner, report and static explorer. |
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
| M1 | P2.5 packer test suite | P3.1 CLI | Nothing |
| M2 | P1.1 `open_store()` | P1.2 store build script | Needs access to the private GitHub repo (one collaborator on 8 Dec) |

## Milestones

Every step is built in full; milestones set the order, not a reduced scope. The quality bar is in [AGENTS.md](../AGENTS.md#mission-and-quality-bar).

| ID | Milestone | Owner | Target | Status | Reached when |
| --- | --- | --- | --- | --- | --- |
| MS1 | Walking skeleton | Both | Wed 9 evening | [ ] | Mini fixture vault, `relatepack compile`, IR with hash, a stub or local-model answer, `relatepack verify` and printed verdicts work end to end, and run in CI. Needs P1.1 to P1.3, P3.1, P2.2 to P2.4, P4.4, P5.1, P5.2 and P6.1, each in full, so these come before other work on Wed 9 |
| MS2 | Real data end to end | Both | Thu 10 midday | [ ] | The same path works on D1 and D2 with the real anchor resolver, packer and verifier. Needs P4.1, P4.2, P5.3 and P6.1 |
| MS3 | Measured | M2 | Thu 10 night | [ ] | Benchmark results are committed and the README tables are generated from them. Needs P8.2 and P8.3 |
| MS4 | Judge-ready | Both | Fri 11 afternoon | [ ] | Explorer is live; `JUDGES.md`, demo and fresh-clone check are done; video is recorded. Needs P9.1, P9.2, P10.1 and the video and fresh-clone parts of P10.2 |
| MS5 | Submitted | Both | Fri 11 evening IST | [ ] | Submission is confirmed on Devpost. Needs P10.2 |

## Phase overview

| Phase | Owner | Target day | Status |
| --- | --- | --- | --- |
| 0. Foundation | Both | Mon 7 to Tue 8 | [x] |
| 1. Data foundation | M2 | Tue 8 | [ ] |
| 2. Packer core | M1 | Tue 8 to Wed 9 | [~] |
| 3. CLI, doctor and MCP skeleton | M1 | Wed 9 | [ ] |
| 4. Datasets | M2 | Wed 9 | [ ] |
| 5. Compiler integration | M1 | Wed 9 to Thu 10 | [ ] |
| 6. Verifier and MCP tools | M1 | Thu 10 | [ ] |
| 7. Questions | M1 | Wed 9 evening to Thu 10 morning | [ ] |
| 8. Baselines and benchmark | M2 | Thu 10 | [ ] |
| 9. Judge experience | M2 explorer, M1 docs | Fri 11 | [ ] |
| 10. Submission | Both | Fri 11 evening IST | [ ] |
| 11. Stretch (P1) | Unassigned | Only when Phases 1 to 10 are done | [ ] |

## Phase 0: Foundation

Audited against the repo on 8 Dec 2026.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P0.1 | Both | None | Repo, licence, uv project, Python 3.11, `relate-db` 1.5.0 pinned; GitHub topics set | [x] | main | 2026-12-07 | `LICENSE` (MIT), `pyproject.toml`, `uv.lock`, `.python-version`; commits `58e12ed`, `e2e25bf`. Topics set manually; `relate` and `relate-neo4j-hackathon` confirmed on GitHub on 8 Dec. |
| P0.2 | Both | P0.1 | Spec, agent rules, README with diagrams, decision log and CI workflow | [x] | main | 2026-12-07 | `docs/SPEC.md`, `AGENTS.md`, `CLAUDE.md`, `.cursor/rules/docs-sync.mdc`, `.cursor/rules/relate-cypher.mdc`, `README.md` (six diagrams), `docs/DECISIONS.md`, `.github/workflows/ci.yml`; commit `e2e25bf`. CI passed on `dd0d2d7`. |
| P0.3 | Both | P0.1 | Dialect probes pass and findings are recorded | [x] | main | 2026-12-07 | `tests/test_relate_dialect.py`, `docs/relate-dialect-findings.md`; commit `99fc66a`. All pass locally. CI skips the three vault probes because it has no Relate CLI. |
| P0.4 | Both | P0.2 | Tagline in README, SPEC and AGENTS.md | [x] | main | 2026-12-08 | `README.md`, `docs/SPEC.md` (title and Positioning), `AGENTS.md`; commit `dd0d2d7`, D-009. |
| P0.5 | Both | P0.2 | Lessons log, query lint, "How we built it" and the pre-public review item | [x] | main | 2026-12-08 | `docs/LESSONS.md` (L-001 to L-012), `tests/test_query_lint.py`, `README.md`, `docs/SPEC.md` (compliance checklist). Commit `b90ec71`. |

## Phase 1: Data foundation

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P1.1 | M2 | None | `src/relatepack/store.py` has `open_store(path, read_only=True)`, which refuses missing paths; a test verifies the read-only option; every documented store command uses `--read-only` | [ ] | | |
| P1.2 | M2 | P1.1 | `scripts/build_store.py` (`--vault`, `--out`) opens the vault first with `--snapshot-format markdown`, clones with `--to-snapshot-format parquet`, creates the `:Entity(id)` constraint and writes `data/MANIFEST.json` (counts per label and type, SHA-256, `relate-db` and CLI versions, deterministic order, no timestamps). It is idempotent; if `.rl` bytes are not stable, it hashes a canonical sorted export instead. What is committed or ignored in the vault's `.relate/` folder is decided and logged | [ ] | | |
| P1.3 | M2 | P1.2 | `docs/DATA_GUIDE.md` covers layout, required properties, ISO 8601 times, map form for `MODIFIED {diff}` and `DEPENDS_ON {protocol}`, the plain `[[...]]` link each map-form type also needs, the first open rewriting notes, and two example notes. `tests/fixtures/mini_vault/` has an end-to-end build test (skipped without the Relate CLI) | [ ] | | |
| P1.4 | M2 | None | `data/traps/` is ignored by git except for a committed README; `eval/questions/README.md` defines the schema (`id`, `dataset`, `split`, `group`, `question`, `gold_node_ids`, `expects_abstain`, `notes`); `tests/test_questions_schema.py` checks it | [ ] | | |

## Phase 2: Packer core

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P2.1 | M1 | None | `src/relatepack/graph.py` has `Node`, `Edge` and `Subgraph` with deterministic ordering, with tests | [x] | m1/graph-model | 2026-12-08 |
| P2.2 | M1 | P2.1 | The time-order rule is enforced in Python over candidate edges; the decision is logged (next free ID, D-010 on 8 Dec) and Q-002 is closed; a comparison table is in the spec; bridges are found by BFS (max 4 hops) with `(src_id, rel_type, dst_id)` tie-breaks | [x] | m1/time-order-bridges | 2026-12-08 |
| P2.3 | M1 | P2.2 | `deletion_minimal` proof core; `NO_GROUNDED_PATH` with `gaps_report`; budget-floor rule | [x] | m1/proof-core | 2026-12-08 |
| P2.4 | M1 | P2.3 | Frontier fill with the v1.0 score and tie-breaks; `render()` writes the IR with stable `[Nxx]` aliases and a header (sha256, budget, used, proof_edges, fill_edges); compact TOON form; `PackResult` | [x] | m1/pack-render | 2026-12-08 |
| P2.5 | M1 | P2.4 | `tests/test_packer.py` covers connectedness, minimality, no path, budget floor, time order, determinism (repeated and shuffled input) and budget respected | [ ] | | |

## Phase 3: CLI, doctor and MCP skeleton

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P3.1 | M1 | None | `src/relatepack/cli.py` has `index`, `compile`, `verify`, `bench`, `report`, `doctor` and `demo`; unimplemented commands exit 2; the console script is `relatepack.cli:main` | [ ] | | |
| P3.2 | M1 | P3.1, P1.2 | `doctor` prints a pass/warn/fail table for Python 3.11, the `relate-db` pin, the Relate CLI, the store and MANIFEST hash, and Ollama with `RELATEPACK_MODEL` (localhost only) | [ ] | | |
| P3.3 | M1 | P1.1 | `src/relatepack/mcp_server.py` on MCP SDK 2.x, with names checked in the installed package: `compile_context` and `verify_citations` stubs, resources `relatepack://schema` and `relatepack://node/{id}`, in-memory client tests and `mcp_config.example.json` | [ ] | | |

## Phase 4: Datasets

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P4.1 | M2 | P1.2, P1.3, P1.4 | D1 is in `data/vault/`: about 50 notes and 8 services per the spec schema, with 15+ traps per the spec's trap table. The trap list exists only in `data/traps/` (local). `data/eng_vault.rl` and `data/MANIFEST.json` are built; the vault is committed after the first open | [ ] | | |
| P4.2 | M2 | P1.1 | D2 (Relate docs graph) has a fetch script in `data/external/` and loads into its own `.rl`; a copy is committed only if the licence allows (Q-004) | [ ] | | |
| P4.3 | M2 | P1.2 | D3 (relate-ideas vault, CC-BY-4.0) has a fetch script and a `.rl`. First dataset to cut | [ ] | | |
| P4.4 | M2 | P1.1 | `src/relatepack/adapters/` has `RelateStoreAdapter` (any `.rl`, schema found with `db.labels` and related procedures) and `RelateVaultAdapter`; `ObsidianAdapter` only if time allows | [ ] | | |

## Phase 5: Compiler integration

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P5.1 | M1 | P1.1, P1.2 | Anchor resolver: exact `:Entity(id)` and name match, then a hybrid-search fallback (`preview="hybrid-search"`) over node embeddings from `nomic-embed-text` via Ollama, pinned by tag and digest in `MANIFEST.json`; the decision is logged and Q-003 is closed. Without Ollama: exact match only, with a warning | [ ] | | |
| P5.2 | M1 | P5.1, P2.5, P4.4 | The expander uses only verified Cypher forms, sorted before every `LIMIT`; load, anchors, expand and pack are wired together | [ ] | | |
| P5.3 | M1 | P5.2, P3.1, P4.1, P4.2, P7.1 | `relatepack compile` works end to end on D1 and D2; a compile-twice hash test passes on real questions; compile time is measured | [ ] | | |

## Phase 6: Verifier and MCP tools

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P6.1 | M1 | P2.4, P3.1 | `src/relatepack/verifier.py` has the seven checks, verb classes in YAML, four verdicts, `grounding_score` and gate mode; `relatepack verify` works | [ ] | | |
| P6.2 | M1 | P6.1, P4.1 | A test set of about 30 answers with planted errors of each type; detection rate reported per check | [ ] | | |
| P6.3 | M1 | P3.3, P5.2, P6.1 | MCP `compile_context` and `verify_citations` are implemented and tested | [ ] | | |

## Phase 7: Questions

Written by M1, who did not build the data and has not seen the trap list.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P7.1 | M1 | P1.4, P4.1, P4.2 | At least 60 D1 questions (including trap-targeted ones and 8+ "not enough information") and 40 D2 questions, written from the notes without opening `data/traps/`; gold node IDs; 30% dev, 70% test | [ ] | | |
| P7.2 | M1 | P7.1 | Questions are committed, the commit hash is in `docs/DECISIONS.md`, and `eval/questions/` is never edited again. Frozen before any weight tuning | [ ] | | |

## Phase 8: Baselines and benchmark

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P8.1 | M2 | P4.1, P4.2, P5.1 | `src/relatepack/baselines/` has A vector top-8, B hybrid search top-8, C naive two-hop dump at the same budget, D vector plus one hop, and E full context (D1 only) | [ ] | | |
| P8.2 | M2 | P8.1, P5.3, P6.1, P7.2 | `eval/run_benchmark.py` runs arms A to E, G (RelatePack) and H (with verifier gate) on Ollama at temperature 0 with a fixed seed, 3 runs. It records `prompt_eval_count`, time to first token and compile time, and scores by gold ID with no LLM judge. One JSON file per dataset, model and arm is in `eval/results/`. The 3B model runs first, the 8B overnight. Hardware is recorded | [ ] | | |
| P8.3 | M2 | P8.2 | `eval/make_report.py` writes the README results tables and `docs/budget-curve.png` (150 to 1,200 tokens for arms B, C and G); all numbers come from the results files | [ ] | | |

## Phase 9: Judge experience

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P9.1 | M2 | P5.3, P6.2, P8.2 | `site/` is a static explorer with precomputed compilations for 10 questions: flat chunks versus IR, token counts, graph view, and the verifier on planted-error answers. A GitHub Pages workflow exists; the live page is confirmed in P10.1, once the repo is public | [ ] | | |
| P9.2 | M1 | P3.2, P5.3, P6.1, P8.3 | `relatepack demo` works offline (precomputed answers when Ollama is absent); `JUDGES.md` covers macOS, Linux and Windows; the README 60-second tour is filled from results; CI compiles and verifies on the committed store | [ ] | | |

## Phase 10: Submission

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P10.1 | Both | P9.1, P9.2 | Pre-public review done (`docs/LESSONS.md`, `AGENTS.md`, `CLAUDE.md`, rules); repo is public; topics, CI badge and the live explorer are confirmed | [ ] | | |
| P10.2 | Both | P10.1 | Video recorded (script in the spec); Devpost text has "How we differ" (\[n\] = baselines that actually ran) and the additional-info answers; fresh-clone test passes; submitted | [ ] | | |

## Phase 11: Stretch (P1)

Only when Phases 1 to 10 are done.

| ID | Owner | Depends on | Definition of done | Status | Branch | Date done |
| --- | --- | --- | --- | --- | --- | --- |
| P11.1 | Unassigned | Phases 1 to 10 | `relate run pack` extension | [ ] | | |
| P11.2 | Unassigned | Phases 1 to 10 | Re-compile loop | [ ] | | |
| P11.3 | Unassigned | Phases 1 to 10 | Text-to-Cypher arm F | [ ] | | |
| P11.4 | Unassigned | Phases 1 to 10 | `SKILL.md` | [ ] | | |
| P11.5 | Unassigned | Phases 1 to 10 | Receipted model calls | [ ] | | |
| P11.6 | Unassigned | Phases 1 to 10 | Agent A/B test | [ ] | | |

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
| 2026-12-08 | P0.1 to P0.5 | `76abdbf` | Plan created; Phase 0 audited against the repo and marked done. |
| 2026-12-08 | P2.1 | `0e23c1b` | Graph model added: `Node`, `Edge` and `Subgraph` with a fixed order, and tests. |
| 2026-12-08 | MS1 to MS5 | `8c943ea` | Milestones added. |
| 2026-12-08 | P2.2 | `5cff404` | Time-order rule and bridge search added, checked against brute force and Relate; D-010 logged, Q-002 closed. |
| 2026-12-08 | P2.3 | `ad28593` | Minimal proof core, `NO_GROUNDED_PATH` with a gaps report, and the budget-floor rule added. |
| 2026-12-08 | P2.4 | pending | Scored fill, text IR, TOON form, citation aliases and `PackResult` added; offline token counts; D-011, D-012 and L-013 logged. |
