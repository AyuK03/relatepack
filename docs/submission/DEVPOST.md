# Devpost draft: RelatePack

Paste each section into the matching Devpost field. Numbers are
copied from the generated README; re-check them against the README before submitting.

## Tagline

A small local model answers from a Relate graph, shows the path it used, and every sentence is checked.

## Inspiration

Small models running on a laptop are private, cheap and fast. Their weak spot is trust: when a 3B
model explains why something happened, nothing tells you which sentences are grounded in your own
data. We wanted answers that come with their evidence and a check, with no cloud call and no second
model acting as judge.

## What it does

RelatePack turns a question into a short, cited prompt built from a local Relate graph, lets a small
local model answer from it, and then checks every sentence of the answer against the graph.

- **Find.** Relate, embedded in the process, finds the entities a question names (exact names first,
  then Relate's own hybrid search), and the shortest paths that connect them, under the question's
  rules: a cause may not come after its effect, and an effect spreads in a fixed direction (from a
  changed config to the services that read it, and so on).
- **Pack.** The proof paths go in first, then the best nearby facts, up to a token budget. The same
  question on the same graph always gives the same prompt, and its hash proves it.
- **Check.** Each sentence is checked against the facts in the prompt: cited entities, relationship
  type and direction, time order, values and supersession. Unsupported sentences can be dropped
  before anyone reads them.

## How we built it (what connects to what)

- **Relate in three storage modes.** A folder of markdown notes (the D1 engineering vault: services,
  configs, PRs, incidents, decision records and teams) is opened by Relate and cloned into one
  committed `.rl` file. Relate's documentation graph (D2, about 4,300 nodes and 9,500 links) is built
  into its own `.rl`. Each answer is checked in a fresh in-memory Relate database holding exactly
  the facts the model saw.
- **Relate features used.** A uniqueness constraint on entity ids, a full-text index, a vector index,
  Relate's own hybrid search (`SEARCH ... COMBINE` fused with WRRF), `ALL SHORTEST` path search inside
  a bounded neighbourhood, and one-hop expansion queries, all pinned by tests on the exact Relate
  version.
- **Everything local.** Python 3.11, the Relate embedded library, Ollama with Qwen 2.5 3B and 7B, and
  `nomic-embed-text` for the baselines' search. No API key anywhere.
- **Agent access.** An MCP server exposes `ask`, `compile_context` and `verify_citations`, and
  `relatepack serve` provides an OpenAI-compatible HTTP endpoint so a coding agent or chat app can
  ask the graph and check its own answer.

## Results (measured, not hoped for)

We built a benchmark with frozen questions, five baselines that all run inside Relate, three repeat
runs, and scoring by gold entity ids with no model as judge. Raw replies are committed.

On 32 frozen test questions about Relate's documentation, with Qwen 2.5 3B: Relate's own hybrid
search answered 20 correctly, against 8 for RelatePack. RelatePack's prompts were about a quarter of
the size (613 against 2,529 tokens at the median) and it started answering sooner (0.5 s against
1.9 s), and every RelatePack answer comes with its path and a per-sentence check. Every method
declined all five unanswerable questions. With Qwen 2.5 7B the picture holds: hybrid search 20 of
32, RelatePack 6 of 32, with RelatePack's prompts again about a quarter of the size and its first
token about five times sooner (1.1 s against 5.8 s, with the model reloaded before every call so no
method reuses another's cached prompt). The README shows every arm, and says which method commit
produced each number.

## Challenges we ran into

- Reworded questions defeat exact-name lookups, so RelatePack's starting points come from Relate's
  hybrid search when no name matches.
- A path search with a condition on each link was over a thousand times slower on a 4,000-node graph;
  we rewrote it so Relate still does the search and every question compiles in under a second.
- Keeping the benchmark fair: questions frozen by hash before any run, rules fixed in advance,
  tuning on a dev split only, and the test split run once per model.

## What we learned

On documentation lookups, a good hybrid search is hard to beat on raw accuracy. RelatePack's value is
the checked, cited, small prompt, and we report that trade-off as measured rather than hide it.

## What's next

Results on the engineering vault (D1), where questions need chains of causes, fixes and policies;
and a static explorer.

## Additional info answers

| Field | Answer |
| --- | --- |
| Public GitHub repo URL | `https://github.com/AyuK03/relatepack` |
| Relate mode | Single file (also a markdown directory as the source, and in-memory for checks) |
| Path to the persistent store | `data/eng_vault.rl` |
| Why this mode | The notes are readable markdown kept in git; Relate opens the folder as a graph and `relate clone` turns it into one portable file that judges can open and query read-only in milliseconds, with no server or import step. |

RelatePack is an independent project built on Relate by Neo4j; it is not affiliated with or endorsed
by Neo4j.
