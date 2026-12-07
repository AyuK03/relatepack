# Decision log

Every decision or changed assumption gets a row. Open questions come from the "Open questions for the team" section of [SPEC.md](SPEC.md); when one is settled, change its status to Decided, record the date and the choice, and update the spec.

| ID | Date | Status | Decision | Why |
| --- | --- | --- | --- | --- |
| D-001 | 2026-12-07 | Decided | Pin Python 3.11 (`.python-version`, `requires-python = ">=3.11"`). | `relate-db` supports 3.9+, MCP SDK 2.x needs 3.10+, and Relate extensions need 3.11+; one pin covers all three. |
| D-002 | 2026-12-07 | Decided | Pin `relate-db==1.5.0`. | Current release on 7 Dec 2026; pinning on day 1 guards against Cypher dialect drift, and every template is tested against it. |
| D-003 | 2026-12-07 | Decided | Single-file mode: `data/eng_vault.rl`, cloned with `relate clone` from a Relate markdown-vault store in `data/vault/`. | People edit readable Markdown in Git or Obsidian; judges and the compiler get one portable, committed file. In-memory stores are only for tests and ablations. Vault-to-`.rl` cloning is still to verify on the pinned version. |
| D-004 | 2026-12-07 | Decided | Static GitHub Pages explorer instead of the React and FastAPI inspector for the hackathon; the inspector moves to P2. | Needs no model, no server and never sleeps; precomputed compilations and verifier results are enough for judges. |
| D-005 | 2026-12-07 | Decided | Dev tooling: `pytest` and `ruff` in the `dev` dependency group (versions locked in `uv.lock`); ruff line length 100; CI runs `uv sync`, `ruff check` and `pytest` with no secrets. | One lint and test setup shared by agents, contributors and the cold-start CI badge. |
| Q-001 | 2026-12-07 | Open | Baseline count in the pitch. Options: say "five baselines" (A–E, P0), or "six" only if text-to-Cypher (F) ships; fill [n] in "How we differ" from what actually ran. | Claims must match what ran. |
| Q-002 | 2026-12-07 | Open | Time-order rule inside shortest paths. Options: `SHORTEST k` plus a Python filter, or a Python shortest path over the candidate edges. | A time filter across edges cannot go in a single Cypher pattern. |
| Q-003 | 2026-12-07 | Open | Embedding model for the anchor fallback and arm A. Options: any one small local model, pinned by name and file hash in `MANIFEST.json`. | Determinism needs a pinned model. |
| Q-004 | 2026-12-07 | Open | D2 licence. Options: commit a copy of `relatedb.ai/docs/graph.cypher` if the terms allow, otherwise commit only the fetch script. | Licence not yet confirmed. |
| Q-005 | 2026-12-07 | Open | D4 (MetaQA). Options: keep if the licence is clear, drop if unclear (it is optional). | Licence not yet checked. |
| Q-006 | 2026-12-07 | Open | Team size. Options: four people as planned; with fewer, cut D3 and the extension first and move question writing to whoever did least on D1. | The plan assumes four people. |
| Q-007 | 2026-12-07 | Open | Reference hardware. Options: choose the one laptop used for every TTFT number and state it in the results. | TTFT numbers are only comparable on fixed hardware. |
| Q-008 | 2026-12-07 | Open | Question author. Options: confirm who writes the questions and that they have not seen the trap list. | Questions must come from a non-author who has not seen the traps. |
