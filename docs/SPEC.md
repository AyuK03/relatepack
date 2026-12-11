# RelatePack: Technical Documentation

**A small local model answers from a Relate graph, shows the path it used, and every sentence is checked.**

9 Dec 2026

RelatePack lets a small local model (3B default, 7B main) explain why something happened and what would have prevented it. A local Relate graph does the reasoning, the model writes the answer from a small, cited, deterministic prompt, and every claim is checked against the graph without another model. Compression is the measured evidence: about 500 prompt tokens instead of about 5,000. All performance figures in this document are targets until the benchmark measures them.

> RelatePack is an independent project built on Relate by Neo4j; it is not affiliated with or endorsed by Neo4j.

Version 1.2, revised 9 Dec 2026.

## What changed in v1.2

| Area | v1.1 | v1.2 | Decision |
| --- | --- | --- | --- |
| Lead message | Prompt compression | Checked explanations and prevention points; compression is the evidence; incidents are the demo domain | D-032 |
| Anchors | Exact match, then hybrid search | Exact match, then full-text search; embeddings only in baselines | D-024 |
| Model calls | One, with an optional re-compile loop | One model, with at most one retry when the verifier fails | D-025 |
| Reasoning | Shortest valid paths, walked in either direction | Directed causal paths, time-valid facts, prevention points, a graph-drafted answer and constrained output | D-026 to D-028 |
| Ranking | Fixed weights | The same, plus spreading activation and pattern memory if dev results improve | D-029 |

The reasoning features are specified in [Reasoning features](#reasoning-features): causal direction, time-valid facts, prevention points, graph-drafted answers and constrained output are built; spreading activation and pattern memory are experimental.

## What changed from v1.0

v1.1 keeps the v1.0 architecture, makes prompt compression for small local models the headline, and adds what the strongest similar entries already do well.

| Area | v1.0 | v1.1 |
| --- | --- | --- |
| Lead message | Compiler plus citations | Compression first: same small model, a tenth of the prompt, more right answers. Citations support that claim. Replaced by D-032: see the table above. |
| Packing | Edges scored independently, then sorted | Bridge-first connected packing: a deletion-minimal proof core is pinned, then the budget is filled only with edges that touch what is already packed. No disconnected fragments. |
| Determinism | Claimed | Provable: sort before every `LIMIT`, an indexed `:Entity(id)`, stable tie-breaks, a SHA-256 hash of every prompt, and a compile-twice hash test |
| Verifier | Cited IDs exist; a path joins cited nodes | Typed checks (relation type and direction, time order, values, supersession, coverage, abstention) with four verdicts |
| Abstention | Negative benchmark questions only | `NO_GROUNDED_PATH` plus a context-gaps report when anchors do not connect |
| Ingestion | Custom Markdown parser | Relate's native markdown-vault store, turned into one `.rl` file with `relate clone`; a generic Obsidian adapter; any `.rl` store |
| Datasets | 50 synthetic notes | Synthetic vault with 15+ planted traps, plus the Relate docs graph and the relate-ideas vault that Neo4j publishes; optional MetaQA sample |
| Baselines | Flat vector top-8 | Vector, Relate hybrid search, naive two-hop dump, vector plus one hop, full context, optional text-to-Cypher |
| Questions | 20, written by the data authors | 40+ per dataset, written by a non-author, frozen before tuning, 30% dev and 70% test |
| Token counting | `tiktoken` | Real prompt tokens from Ollama `prompt_eval_count`; `tiktoken` only for budget estimates |
| Hackathon cut | Phases 1 and 2, no benchmark, no MCP | Includes the benchmark and a two-tool MCP server; a static explorer replaces the React inspector, which moves to P2 |
| Judge experience | Three commands | 60-second tour, live static explorer, `JUDGES.md`, `doctor`, `MANIFEST.json`, cold-start CI badge, generated README numbers |
| Relate integration | Library, CLI, read-only MCP | Adds `relate clone`, `relate info`, constraints, hybrid search, TOON and a `relate run pack` extension (P1) |
| Small fixes | `relate data/eng_vault.rl`; Python unpinned; hand-written results file | `relate query -d data/eng_vault.rl --read-only`; Python 3.11 pinned; results generated from `eval/results/*.json` |

## Positioning

**Tagline:** A small local model answers from a Relate graph, shows the path it used, and every sentence is checked. (D-057)

**One line:** A small model on a laptop answers from a Relate graph, shows the path it used, and every sentence is checked against that graph. Prevention points are mentioned only once they are built and measured.

**What RelatePack is:** a local reasoning layer on a knowledge graph. An embedded compiler built on Relate finds the chain that explains an outcome and the links whose removal would have prevented it. A small model writes the answer, and a verifier checks each claim against the same graph without another model. Compression is the measured evidence that a small model is enough.

**What RelatePack is not:** an incident tool, a blast-radius tool, or another tool whose answers only cite a path. Engineering incidents are the demo domain, because they have causes, times and policies to check. The product is the checked explanation, the prevention points and their measured effect on small local models.

**Elevator pitch (video and Devpost):** Local models are cheap, private and fast, but they fail on questions that need several facts joined together. RelatePack lets the graph do that reasoning: it finds the chain that explains what happened, works out which links would have prevented it, and checks every claim the model makes. The model reads about 500 tokens. On the same 7B model we measured \[X\]% fewer prompt tokens, \[Y\] points higher multi-hop accuracy and \[Z\]× faster time to first token. Fill X, Y and Z only from committed results, and mention prevention points only once they are built.

## Competitive edge

Of the entries read on 7 Dec 2026, none measures prompt size or targets small local models. RelatePack leads with checked explanations and prevention points on those models, uses that measurement as evidence, and borrows proven ideas from the strongest neighbours for everything else. Whether another entry computes prevention points is not checked.

### Closest hackathon entries

Read from their READMEs on 7 Dec 2026. In the submission, name them with respect; in the benchmark, name approaches, not projects.

| Entry | What it does best | What RelatePack adopts | Where RelatePack goes further |
| --- | --- | --- | --- |
| ContextLoom | Offline two-hop "context packs"; a `gaps` blind-spot report | A context-gaps report | Budgeted, connected packing; its naive two-hop dump becomes a baseline arm |
| TraceWeaver | Incident investigation over verified paths; explicit uncertainty states; a hosted demo that needs no model | Four verdict states; a no-model demo | Works on any Relate store, not one incident schema; token budgets; measured on small models; a static demo that never sleeps |
| Crosswalk | Three-arm result table (9/20 vs 19/20); 14 planted traps, 0 fallen for; cold-start CI | Planted traps; a graph-plus-verifier arm; a cold-start CI badge | Token and latency in the same table; more baselines; real datasets beside the synthetic one |
| Witness | Deletion-minimal evidence (57,645 relationships down to 22) | A deletion-minimal proof core in every prompt | Minimality for free-text LLM questions under a token budget |
| Groundwork | Real data at scale; 703 held-out tickets; an agent A/B test; Relate hybrid search | Real Neo4j-published data; held-out questions; hybrid search as a baseline | Small local models and prompt size as the target metric |
| Claim Graph | Deterministic number checks (74.2% vs 73.9%); superseded experiments | Value and supersession checks | Typed relation, direction and time checks too |
| TraceLens | A 60-second judge tour; on-screen figures read from committed result files | The tour; generated README numbers; receipted model calls | Same practice applied to a compression benchmark |

The overlap is real: about 40 entries do some form of citation or claim checking, about 40 are code-impact tools, and TraceWeaver, decisis, Precedent and RippleGraph use the same kind of incident, PR, config and ADR data. ContextLoom, Loom and GraphMemo build graph context for LLMs, none with a token budget.

### Prior art outside the hackathon

- **LLMLingua** compresses text by dropping low-information tokens, which loses the structure between facts. RelatePack selects whole typed facts by graph path.
- **Microsoft GraphRAG** builds its graph with an LLM, and its local search also fits graph facts into a token budget. RelatePack uses no LLM to build the graph, runs embedded and offline, and is deterministic.
- **G-Retriever** selects subgraphs with a prize-collecting Steiner tree. RelatePack uses shortest bridge paths reduced to a minimal proof core, then a connected budget fill.

The difference is the combination: no LLM in graph construction, path-based selection, embedded and offline, deterministic and hash-verified, typed verification, and measurement on small local models.

## Problem and thesis

Flat retrieval fails small local models on multi-hop questions: the facts that connect a symptom to its cause rarely share its words, and the text that does share them bloats the prompt.

| Bottleneck | What goes wrong |
| --- | --- |
| Bridge-fact blindness | Similarity search finds notes that share the question's wording and drops the bridge entities two to four hops away: a shared config key, an upstream ADR, an indirect dependency. |
| Context bloat on local hardware | 3,500 to 5,500 tokens of overlapping prose push a 7B model into "lost in the middle" errors and slow time to first token on laptop CPUs and integrated GPUs. |
| Naive graph dumps | Dumping every neighbour within two hops fixes recall but brings the bloat back. |
| Unverifiable claims | Catching an invented causal link usually needs a slow, non-deterministic LLM-as-judge pass. |
| Infrastructure overhead | A database server just to reason over a local repo, vault or private folder breaks local-first privacy. |

**Thesis: context assembly as a compiler pass.** Relate runs a Rust graph engine inside the Python process with no server. RelatePack uses that to treat prompt building like compilation: local data stays local, the same graph and budget always produce the same prompt (proved by hash), and every claim in the answer is checked with in-memory graph lookups.

## Who it is for

The first users are people running small models locally who need multi-hop answers they can trust.

| User | What they get |
| --- | --- |
| Local-first AI developers and agent builders | An MCP tool (and, at P1, a Relate extension) that gives a coding assistant or an Ollama agent a compact, cited context with far fewer prompt tokens |
| Backend and platform engineers | Incident root causes and ADR violations answered from local Markdown notes, with the path shown and checked |
| Anyone with an Obsidian or Markdown vault | Point it at the vault and ask multi-hop questions with a small local model |
| Privacy-sensitive teams (security, legal, healthcare) | Graph-backed answers that run fully offline, with no cloud calls and no database server |

## Success criteria

v1.1 succeeds when RelatePack beats the best baseline, not just vector top-8, on accuracy per token. Every number below is a target until the benchmark measures it; the README publishes whatever the runs show, including any target that is missed.

| Metric | Compared with | v1.1 target |
| --- | --- | --- |
| Prompt size, real model tokens | Vector top-8 (expected 3,500 to 5,500) | At most 550, at least 75% smaller |
| Multi-hop accuracy, 2–4 hops, D1 test split | Best of the baselines, same model | At least 20 points higher |
| Multi-hop accuracy, real datasets (D2, D3) | Best of the baselines, same model | Higher, at a fraction of the tokens |
| Accuracy at equal token budget | Naive two-hop dump and hybrid search at the same budget | Higher at every budget from 150 to 1,200 tokens |
| Planted traps fallen for, with verifier gate | Vector top-8 | At most 1 in 15 |
| Prevention points, D1 test split | Gold prevention links, with and without the model | Reported as measured |
| Citation validity | Not checked by baselines | 100% of citations checked programmatically |
| Time to first token, local 7B model | Vector top-8 | At least 4× faster |
| Compile time, stages 1–5 | None | Under 200 ms on D1, D2 and D3 |
| Zero-key reproducibility | Hosted vector DB or API key | Compile, verify, explorer and MCP all run offline |

Fallback claim if the accuracy gap on real data is small: equal accuracy at a fraction of the tokens and latency.

## Architecture

Six stages turn a question into a cited, budgeted prompt; stages 1–5 run in one process on the embedded Relate store, with no model, and give byte-identical output for the same graph and budget.

```mermaid
flowchart TD
  V["Relate markdown vault<br/>data/vault/, one note per node"] -->|relate clone| S["Relate store<br/>data/eng_vault.rl"]
  S --> L["1. Load<br/>.rl, markdown vault or Obsidian vault"]
  L --> A["2. Resolve anchors<br/>:Entity(id) match, then full-text search"]
  A --> E["3. Find bridges and expand<br/>ALL SHORTEST between anchors, sorted neighbourhood of each"]
  E --> P["4. Pack to a token budget<br/>intent-scoped bridges or candidates, proof core, connected fill, SHA-256 hash"]
  P --> G{"5. Check gaps<br/>valid paths within 4 hops?"}
  G -->|no| N["NO_GROUNDED_PATH<br/>context-gaps report"]
  G -->|yes| Q["6. Answer and verify<br/>typed verifier, four verdicts"]
  Q <--> M["Local or hosted LLM<br/>3B default, 7B main"]
```

| Stage | Module | What it does |
| --- | --- | --- |
| 1. Load | `src/relatepack/adapters/` | Opens a `.rl` store, a Relate markdown-vault store or a generic Obsidian vault |
| 2. Resolve anchors | `src/relatepack/compiler.py` | Exact ID or name match first; Relate full-text search as fallback, with no embeddings; 1 to 3 anchors, sorted |
| 3. Find bridges and expand | `src/relatepack/compiler.py` | Parameterised Cypher: the shortest valid bridge between every anchor pair, a bounded neighbourhood of every anchor and the edges among those nodes, always sorted |
| 4. Pack | `src/relatepack/intent.py`, `src/relatepack/packer.py` | Classifies the question; takes the bridges between anchors, or finds the best candidates for a single anchor; then proof core and connected budget fill; emits the prompt IR and its hash |
| 5. Check gaps | `src/relatepack/packer.py` | Returns `NO_GROUNDED_PATH` and a context-gaps report when anchors do not connect, or no node with the target label has a valid path |
| 6. Answer and verify | `src/relatepack/answer.py`, `src/relatepack/verifier.py` | The model, or a stub without one, answers from the IR; the typed verifier checks every sentence with no LLM. When retry is enabled (`ask` / arm L), the same model gets at most one retry |

### Packing algorithm

The packed subgraph is always connected to the anchors, because the fill only ever adds edges adjacent to what is already packed, starting from the proof core.

```text
intent, target = classify(question)                # editable rules, no model
anchors  = resolve(question)                       # 1 to 3 node ids, sorted
rule     = path_rule(intent, anchors)              # allowed edge types, time rule
if there is one anchor and a target:
    candidates = shortest valid path from the anchor to every target node (max 4 hops),
                 ranked by length, then time proximity, then id
    if there are none: return NO_GROUNDED_PATH, gaps_report(anchors, target)
    proof = union of the top 3 candidate paths     # each is minimal for its candidate
else:
    bridges = union of shortest valid paths between every anchor pair (max 4 hops)
    if some anchor pair has no path:
        return NO_GROUNDED_PATH, gaps_report(anchors)  # nearest nodes, missing link types
    proof = deletion_minimal(bridges, anchors)     # repeatedly drop any edge whose removal keeps
                                                   # every anchor pair joined by a valid bridge; visit edges in
                                                   # (src_id, rel_type, dst_id) order
if tokens(proof) > max_tokens:
    warn("proof core exceeds budget")              # budget-floor rule: return it whole
    return render(proof), sha256, stats
packed   = proof
frontier = edges adjacent to packed nodes, each scored
while frontier is not empty:
    e = highest score; ties broken by (src_id, rel_type, dst_id)
    remove e from frontier
    if violates_time_rule(e, packed): continue
    if tokens(packed + e) > max_tokens: continue
    packed += e
    add edges adjacent to e's new node to frontier
ir = render(packed)                                # proof edges first, then fill edges in pack order
return ir, sha256(ir), stats
```

#### Intent and target

`src/relatepack/intent.py` classifies the question with the phrases in `src/relatepack/profiles/intent.yaml`. The earliest matching phrase wins, then the longest; weak words such as "why" count only when nothing clearer matches. The target is the label of the node that would answer the question, from phrases such as "which PR" or "who owns": `PR`, `Config`, `ADR`, `Team`, `Service` or `Incident`. A question that matches nothing is a lookup with no target. The bundled profile fits the D1 schema, and a path can use only the edge types its profile lists. Another schema passes its own file. The compiler drops a target label that the store does not have, with a warning. A store that shares no relationship type with the profile gets a generic one (lookup, all edge types, no time filter), with targets from `db.labels()`; see "Anchors" below.

| Intent | Example | Time rule | Edge types that bridges and candidate paths may use |
| --- | --- | --- | --- |
| `causal` | "Which PR caused INC-88?" | Cause not later than the incident | `CAUSED_BY`, `MODIFIED`, `READS`, `DEPENDS_ON`, `AFFECTED` |
| `remediation` | "Which PR fixed INC-88?" | Fix not earlier than the incident | The causal types and `RESOLVED_BY` |
| `policy` | "Which ADR governs jwt_ttl?" | None | The remediation types, `GOVERNS` and `SUPERSEDES` |
| `ownership` | "Who owns checkout-api?" | None | The remediation types and `OWNS` |
| `lookup` | Anything else | None | All |

**Known problem:** the search walks edges in both directions and checks only type and time. A PR to a service that depends on the failing one is therefore accepted as a cause. P12.1 adds a causal direction per edge type (D-027).

Hub edges are left out where they prove nothing: two services with the same owner are two `OWNS` hops apart, which would otherwise beat a real causal chain. Edge types do not limit the fill, where an owner or a policy next to the proof is useful context.

#### Time rule

`src/relatepack/time_order.py` applies the rule during the search, not afterwards.

| Question | Answer |
| --- | --- |
| Which nodes are causes? | Every PR (`merged_at`) and config (`updated_at`) on a causal path |
| Which node is the fix? | A PR (`merged_at`) at an end of a remediation path. A PR in the middle is not, because a fix often touches what the faulty PR touched. An anchor that an incident links with `CAUSED_BY` is not, and when the target is a PR only the candidate is |
| Which incident counts? | The incident anchors at the ends of the path. If there are none, any one of the question's incident anchors; if it has none, every incident on the path |
| What if a config was updated again later? | It counts from its earliest known change: `updated_at`, or the `merged_at` of a PR that modified it. Otherwise the fix would hide the change that caused the incident |
| What if a time is missing? | It never rules a path out. The node is listed in `PackResult.time_unknown`. A malformed time is an error |
| What if an edge states the opposite? | A PR that an anchor incident links with `CAUSED_BY` is never a candidate fix, and one linked with `RESOLVED_BY` is never a candidate cause |

Times are compared as instants; a date without a time covers its whole day. A `CAUSED_BY` edge in a causal question, or a `RESOLVED_BY` edge in a remediation question, is also checked against its own incident. The fill follows the same rule, except that a remediation pack may include a PR through its `CAUSED_BY` edge, which labels it as the cause.

The search visits `(node, path state)`, not just nodes. The state holds the latest cause and the incident time it is compared with, so a short invalid path that reaches a node first cannot hide a longer valid one.

#### Where the search runs

Relate finds the bridges, with the intent's edge types and time rule inside the path pattern (D-018). Python settles the cases that one pattern cannot express:

| Option | Finds a longer valid path when the shortest is invalid | Deterministic tie-break | Verdict |
| --- | --- | --- | --- |
| `SHORTEST 1`, then filter | No: the only path returned is discarded | Not controlled by us | Rejected |
| `ALL SHORTEST` with inline predicates, inside the nodes within 2 hops of either end | Yes, when an incident is an anchor or the intent has no time rule | Yes, in Python: every path of the shortest length is returned | Chosen (D-034; `SHORTEST 32` took tens of seconds around D2's hubs) |
| Breadth-first search in Python over the candidate edges | Yes, within 4 hops | Yes, on `(src_id, rel_type, dst_id)` | Fallback, and the reference in tests |

1. Python reads every incident, PR and config of the store and works out which nodes and edges the time rule forbids. A PR outside the candidate graph can therefore still date a config.
2. Relate runs `ALL SHORTEST` between each anchor pair, at most 4 hops, around those nodes and edges, and only through nodes within 2 hops of either end. Those hold every path of at most 4 hops.
3. If neither end is an incident and the question names none, the time limit depends on the incidents each path meets, so the returned paths are checked afterwards.
4. If none of the shortest paths is valid, a longer valid one may still exist, so the Python search runs on the same 2-hop neighbourhoods. `stats.python_fallbacks` counts these pairs.

Candidates for a single anchor are ranked in Python over the expanded graph. The expansion is 2 hops over all types, for the fill. For a target question, or when a bridge is missing, it adds 4 hops over the intent's types. Each expansion runs one query per hop, from the nodes found so far, and keeps the nearest 200 nodes, by distance and then id; it warns when it reaches that limit. A quantified pattern such as `-[r]-{1,4}` lists every path rather than every node, and took minutes around a D2 hub (D-034, L-022).

Tests compare the Python search with an exhaustive one, and Relate's bridges with the Python search, on random graphs.

#### Anchors

`match_anchors` in `src/relatepack/compiler.py` finds up to three anchors (D-024, D-033). No model or embedding is involved.

1. **Exact match.** Every run of up to five words from the question is looked up as an id, in the case written or in lower or upper case, with "PR 412" also read as `pr-412`. Failing that, it is matched against a `name` or `key`, in any case. The longest match wins, so `session-cache-v2` is never taken for `session-cache`.
2. **Ordinary and unknown words.** One plain lower-case word, such as "command", is never taken as a name, because D2 has pages and sections with such names. A word written like a name (with a digit, `_`, `.` or `/`, such as `session-cache-v2` or `v2`) that is not in the store is reported as "not found in the store". It is never searched for by its parts.
3. **Full text.** If fewer than three anchors were found, the remaining words are searched with Relate's full-text index on `:Entity` over `name`, `title`, `summary` and `key`. Stop words, and the words of the profile's own phrases such as "caused" or "which PR", are left out first. The best hit becomes one more anchor only if it shares at least two words with the question and scores at least 1.5 times the next hit. Otherwise the candidates are named in a warning, not guessed.

`compilation.json` records how each anchor was found (`anchor_matches`: `id`, `name` or `full_text`, with the shared words). A store without the full-text index uses exact matches only, with a warning.

**Any store (P5.2).** If a store has none of the profile's relationship types, `profile_for_store` uses a generic profile instead. Every question is then a lookup over all types, with no time rule. The targets come from the store's labels, so "which doc page" asks for a `DocPage`. `stats.default_profile` and a warning say so. Stores whose nodes have no `:Entity` label wait for the adapters (P4.4).

#### Fill score

Weights are unchanged from v1.0 but apply only to frontier edges:

```text
score(e) = 3.0 * on_bridge_path(e) + 1.5 / hop_distance(e) + 1.0 * recency_norm(e) + 0.75 * policy_node(e)
```

`hop_distance` is 1 for an edge that touches an anchor. `recency_norm` falls from 1 at the graph reference to 0 at the time furthest from it. The graph reference is the latest anchor time, or the latest time in the candidate graph when no anchor has one; it is never the clock, so a prompt does not change as the data ages. An edge uses its endpoint nearest to the reference, other than an anchor, and gets 0 without a time. `on_bridge_path` marks bridge edges that the proof core did not need. `policy_node` marks edges that touch an `ADR`. An edge that did not fit is tried again if its far node is packed later, because it then costs less.

#### Guarantees

- **Target candidates:** used for a single anchor with a target. Time proximity is the distance from the graph reference; a candidate without a time ranks after the others of the same length. `PackResult.candidates` lists the pinned paths, best first. With several anchors the target is only shown in the header.
- **Proof core:** "joined" means a path that the rule allows within 4 hops, not plain connectivity, so dropping an edge never leaves a pair joined only by an invalid path. Every edge left in the core is needed.
- **Gaps report:** returned with `NO_GROUNDED_PATH` when any anchor pair has no valid path, or when a single anchor has no valid path to any node with the target label. For each gap it gives the reason (`time_order`, `too_far`, `edge_types` when the only paths use edge types the intent does not allow, or `disconnected`), the shortest rejected path if there is one, and up to five link types already used in the graph, and allowed for the intent, that could join the two sides (none when time order is the reason). It also lists the pairs that do connect and the five nearest reachable nodes of each anchor. With no anchors, nothing is grounded; a single anchor without a target is grounded by itself.
- **Budget-floor rule:** if the proof core alone exceeds the budget, RelatePack returns the whole proof core with a warning instead of truncating it silently.
- **Determinism:** every query sorts before it limits, anchors resolve through a unique `:Entity(id)`, the full-text anchor fallback sorts by score and then id, and ties break on `(src_id, rel_type, dst_id)`. Parallel edges that share all three are ordered by their properties, serialised with sorted keys. A test compiles each benchmark question twice and compares hashes.

### Prompt IR

```text
# RelatePack IR  hash=<12 hex>  intent=causal  target=none  budget=450  used=<n>  proof_edges=4  fill_edges=1
[N695] Incident:INC-88 "504 spike" (occurred_at=2026-11-29T02:00:00Z, sev=SEV-1) --AFFECTED--> [N851] Service:svc-checkout "checkout-api" (tier=0)
[N570] PR:pr-412 "Reduce auth token TTL" (merged_at=2026-11-28T10:00:00Z) --MODIFIED (diff=3600s -> 60s)--> [N950] Config:cfg-jwt-ttl (prev_value=3600s, value=60s)
[N227] Service:svc-cache "session-cache" (tier=1) --READS--> [N950] Config:cfg-jwt-ttl
[N851] Service:svc-checkout --DEPENDS_ON (protocol=http)--> [N227] Service:svc-cache
[N684] ADR:ADR-009 "Auth TTL floor" (rule_text=Auth TTL must stay >= 900s) --GOVERNS--> [N950] Config:cfg-jwt-ttl
```

The example data is illustrative.

- **Citations:** an alias is `N` and at least three digits from a hash of the node id. Ids that share those digits all get more digits until they differ. The compiler assigns aliases over every id in the store and passes them to `pack()`, so a citation means the same node in every prompt from that store. `PackResult.citations` maps each alias in the prompt to its node id, so an answer stays verifiable after the session.
- **Details once:** a node's title and properties appear at its first mention; later mentions show only the alias, label and id. Bodies and embeddings are left out, and long values end in `...`. Text that looks like a citation is altered, so data cannot imitate one.
- **Header:** the first 12 characters of the SHA-256, the intent, the target (`none` without one), the budget, the tokens used, and the split between proof and fill edges. The full hash is in `PackResult.sha256`; it is not in the prompt because it would spend budget on text the model cannot use. The hash covers everything except itself and `used`.
- **Budget:** `used` counts the whole text, header included, with the bundled `cl100k_base` vocabulary (D-011). Real prompt tokens still come from the model.
- **`NO_GROUNDED_PATH`:** the prompt says so and gives the reason for each unconnected pair. Nearby nodes are listed only while they fit. A path rejected for time order is not shown to the model.
- **TOON form:** one table per label and one for edges, for agents. It is smaller than the text form for larger packs, but can be larger for very small ones.

### Compilation file

`relatepack compile` writes one JSON file, and `relatepack verify` needs only that file and the answer. It holds the question, `status`, `intent`, `target`, `anchors`, the prompt (`ir`), the full `sha256`, `budget` and `used`, the citation `aliases`, the packed `nodes` and `edges` (each marked `proof` or `fill`), `candidates`, `gaps`, `time_unknown`, `warnings` and `stats`. It has no timings or paths, so the same question on the same store gives the same bytes.

### Typed verifier

A check that a path exists between cited nodes is too weak: in a connected graph almost any two nodes join within a few hops through a shared service or team, so "INC-88 caused PR 412" (wrong direction) or a PR merged after the incident would pass. The v1.1 verifier checks what the sentence claims.

| Check | Rule | Verdict on failure |
| --- | --- | --- |
| ID exists | Every cited `[Nxx]` is in the compiled IR, and belongs to the entity named | CONTRADICTED (hallucinated ID) |
| Relation type and direction | The sentence's verb class maps to allowed edge types; a path of those types, in the right direction, joins the cited nodes; a causal path may be as long as the packer may prove | UNSUPPORTED |
| Time order | For causal claims, the change event the sentence cites (a PR's `merged_at` and its `MODIFIED` diff) is not after the incident; for a fix, it is not before | CONTRADICTED |
| Values and numbers | Numbers and units in the sentence match the cited nodes' properties and the cited change, after unit normalisation; dates match too | CONTRADICTED |
| Supersession | A cited ADR or config with a newer `SUPERSEDES` node is not described as current | CONTRADICTED (stale) |
| Coverage | A factual sentence has no citation | UNDETERMINED (uncited) |
| Abstention | The IR says `NO_GROUNDED_PATH` but the answer asserts a cause | UNSUPPORTED |

A sentence that passes every check that applies to it is SUPPORTED.

The time-order check judges the specific change event that a sentence cites, not the config node's current timestamp. `updated_at` is only the latest update, so a later fix must not make a true statement about the earlier change look false.

The phrases are in `src/relatepack/profiles/verbs.yaml`:

| Class | Example phrases | Walk that proves it |
| --- | --- | --- |
| Causal | caused, led to, because, broke, the root cause of X is Y | From the effect along `CAUSED_BY`, `AFFECTED`, `DEPENDS_ON` and `READS` and against `MODIFIED`, ending with `CAUSED_BY`, `READS` or `MODIFIED`; as many hops as the packer may prove (`MAX_HOPS`) |
| Resolution | resolved, fixed by, the fix for X is Y | `RESOLVED_BY` |
| Change | changed, set X to V, raised, lowered | `MODIFIED` |
| Policy | governs, governed by, the rule for X is Y | `GOVERNS` |
| Supersession | supersedes, replaced by | `SUPERSEDES` |
| Ownership | owns, maintained by, the owner of X is Y | `OWNS` |
| Impact, dependency, read | affected, depends on, reads | `AFFECTED`; `DEPENDS_ON` (up to three hops); `READS` |

**How it works (D-019, D-022).** The packed facts are loaded into their own `:memory:` database for each compilation, after checking that they render to the same prompt and hash. Ids, paths and supersession are Cypher queries on it. Times are compared in Python with the packer's own functions.

- **Who did what:** the nodes before a verb are its subjects and those after it its objects, found by id, name or key, or else by the citation. "caused" and "was caused by" read the same path in opposite directions. "And", "which" and "by raising" are followed into the next clause.
- **ID exists:** also fails when a sentence names one entity and cites another of the same kind, such as "PR 415 [N570]" when N570 is PR 412.
- **Time order:** compares the cited PR with the incident. For a config it uses the PRs the sentence also cites. A fix must not be earlier than its incident. A missing time never counts against a claim. In a causal prompt the packer has already applied the rule to configs and services, with the times of the whole store. In other prompts, such a claim is UNDETERMINED unless a change in the prompt came first.
- **Values:** "from V" and "to V" are compared with the two sides of that PR's `diff`, "is V" with the current `value`, and "tier 2" with the property it names. "Raised" and "lowered" must match the direction of the change. Other numbers must appear in the cited facts. Units are normalised, and dates are compared with the cited nodes' times.
- **Supersession:** a node is superseded if the prompt has a `SUPERSEDES` edge to it, or its `status` says so. "ADR-004 governs X" then fails, and "ADR-004 governed X" passes.
- **UNDETERMINED** is also the verdict for a negated sentence, a question or a supposition ("may have caused"), an unknown verb, a relationship with only one cited side, an entity that is named but not cited, and a number that cannot be compared ("four hours later").

**Invariant.** What the packer proves, the verifier accepts: `tests/test_verifier_invariant.py` puts every proof path from random graphs into words, one relationship at a time, and each causal path as "X caused Y". A path counts as causal only if it runs from effect to cause. The packer can also pin paths that do not (Q-009); the verifier accepts their relationships, but not "X caused Y".

**Limits.** Only relationships, values and dates are checked, so other words in a SUPPORTED sentence are not. "Violates" is not checked, because it needs the rule's text to be compared with a value. A fix needs a `RESOLVED_BY` edge.

`grounding_score` is the share of sentences that are SUPPORTED. The report also counts how many sentences passed each check and how many it stopped. The gate has two modes: `drop` removes UNSUPPORTED and CONTRADICTED sentences, and answers "Not enough information." if nothing is left; `flag` keeps every sentence and marks those that are not SUPPORTED.

**Measured.** `eval/verifier_eval.py` checks the correct and wrong answers in `eval/verifier_cases.yaml` on the seed graph. It writes detection and false-rejection rates per check to `eval/results/verifier_seed.json`, and the README table from them.

### Reasoning features

Causal direction (P12.1, D-058), time-valid facts (P12.3, D-061) the graph-drafted answer (P12.5, D-062) constrained output (P12.6, D-063) and prevention points (P12.4, D-064) are built; spreading activation and pattern memory (P12.7, P12.8) are not. The steps are in Phase 12 of [PLAN.md](PLAN.md).

**Causal direction (P12.1).** `intent.yaml` gives each causal edge type the direction in which an effect spreads. `_search`, `edge_ok` and the compiler's `SHORTEST` pattern enforce it on causal paths, which may only run one way. It must match the direction the verifier uses for causal claims.

| Edge as stored | An effect spreads |
| --- | --- |
| `(PR)-[:MODIFIED]->(Config or Service)` | From the PR to what it changed |
| `(Service)-[:READS]->(Config)` | From the config to the service |
| `(Service)-[:DEPENDS_ON]->(Service)` | From the dependency to the service that depends on it |
| `(Incident)-[:AFFECTED]->(Service)` | From the service to the incident |
| `(Incident)-[:CAUSED_BY]->(PR or Config)` | From the cause to the incident |

**Time-valid facts (P12.3).** An edge holds from `valid_from` (included) to `valid_to` (excluded); a missing end is open. A causal question is compiled as of the incident time, which appears in the header and the hash. The prompt shows the value that was set at that time, not the current one. Remediation questions still see later fixes.

**Prevention points (P12.4).** For a cause and an effect, a link is a prevention point if no valid route of at most N hops remains without it.

- It is computed on the full time-valid graph, not on the proof core. The core is deletion-minimal, so every link in it would qualify.
- `CAUSED_BY` is excluded: it records the conclusion, not a mechanism.
- If another route remains whichever link is removed, the answer is "no single prevention point".
- The claim is limited to this graph and N hops. It is not a claim about the real system.

**Graph-drafted answer (P12.5).** The graph fills CAUSE, VIA, EFFECT, RULE and PREVENTION, each with citations. A slot without a supporting fact says "unknown". The model turns the draft into two or three sentences, and the draft is the answer when there is no model.

**Constrained output (P12.6).** The answer follows a JSON schema, passed in Ollama's `format` field, whose enums hold the step ids and entities of this pack and an "insufficient evidence" choice. This prevents unknown ids, not false sentences, so the verifier still checks the text.

**One retry (P11.2).** If the verifier fails the first answer, the same model is called once more with the failed checks. If that fails too, the graph draft is returned. Both calls count in tokens and time.

**Spreading activation (P12.7).** Personalised PageRank from the anchors, in Python with fixed iterations and order, as a term in the fill score. Kept only if dev results improve.

**Pattern memory (P12.8).** The chain's labels and edge types are matched with those of incidents already resolved when this one occurred. Kept only if dev results improve.

Not planned: a learned reranker, graph neural networks, KV-cache techniques, multi-agent loops and model-written Cypher in the product. The optional text-to-Cypher arm is only a baseline.

## Data and schema

One synthetic dataset tells the story and carries planted traps; two datasets that Neo4j itself publishes answer the "rigged dataset" objection.

### Datasets

| Id | Dataset | Source and licence | Why it is here |
| --- | --- | --- | --- |
| D1 | Engineering Incident and Architecture Vault | Synthetic, about 50 notes, 8 services, written for this project | The story dataset, with 15+ planted traps |
| D2 | Relate docs graph | Published by Neo4j at `relatedb.ai/docs/graph.cypher`, Apache-2.0; a pinned copy is committed in `data/external/d2/` | Real data the judges know: 4,319 nodes and 9,521 relationships; loads on `relate-db` 1.5.0 |
| D3 | relate-ideas vault | `github.com/jexp/relate-ideas`, CC-BY-4.0, already a Relate markdown store | A real Markdown vault written by a judge; proves "point it at any vault" |
| D4 (optional) | MetaQA two- and three-hop sample | Public multi-hop question set over a movie knowledge base (licence to check) | A larger public benchmark |

### D1 schema

Every node also carries the shared label `:Entity` with a unique `id`, so anchor lookups use an index instead of scanning every node. PRs, configs and incidents carry timestamps so the time-order rule and verifier can work.

| Label | Required properties | Role |
| --- | --- | --- |
| `:Entity` (on every node) | `id` (unique) | Indexed anchor lookup across labels |
| `Service` | `id`, `name`, `tier`, `repo`, `summary` | Microservices, gateways, queues |
| `Config` | `id`, `key`, `value`, `prev_value`, `updated_at` | Silent bridges linking PRs to failures |
| `PR` | `id`, `number`, `title`, `author`, `merged_at` | Code and configuration changes |
| `Incident` | `id`, `sev`, `summary`, `occurred_at`, `status` | Outages and latency spikes |
| `ADR` | `id`, `title`, `status`, `rule_text`, `decided_at` | Architecture rules and SLA policies |
| `Team` | `id`, `name`, `oncall_channel` | Ownership and escalation |

Relationships:

- `(PR)-[:MODIFIED {diff}]->(Config | Service)`
- `(Service)-[:DEPENDS_ON {protocol}]->(Service)`
- `(Service)-[:READS]->(Config)`
- `(Incident)-[:AFFECTED]->(Service)`
- `(Incident)-[:CAUSED_BY]->(PR | Config)`
- `(Incident)-[:RESOLVED_BY]->(PR)` (the fix; its `merged_at` is not before `occurred_at`)
- `(ADR)-[:GOVERNS]->(Service | Config)`
- `(ADR)-[:SUPERSEDES]->(ADR)` (new: lets the verifier catch stale policy)
- `(Team)-[:OWNS]->(Service)`

Schema additions in D1 (P4.1):

- `valid_from` and `valid_to` on `MODIFIED`, `READS`, `DEPENDS_ON`, `GOVERNS` and `OWNS`, as UTC times in one format, and the value that each `MODIFIED` edge set.
- Resolved past incidents with `CAUSED_BY` and `RESOLVED_BY`, covering several kinds of chain.
- No `CAUSED_BY` on an incident used in a root-cause question, because the answer would then be one hop away.

### Planted traps in D1

At least 15 traps, each with at least one question aimed at it. The trap list is written before the questions and kept private from whoever writes the questions.

| Trap type | Example | Minimum count |
| --- | --- | --- |
| PR merged after the incident | Touches the affected service but `merged_at` is after `occurred_at` | 3 |
| Superseded ADR | An older ADR on the same config still reads as a rule | 3 |
| Rolled-back config | Value changed and restored before the incident | 2 |
| Look-alike names | `session-cache` and `session-cache-v2` | 2 |
| Red-herring PR | Title shares the incident's symptom words but has no path to it | 3 |
| Not enough information | No grounded path between the question's entities | 2 trap notes, 8+ questions |

### Storage forms

D1 is written as a Relate markdown-vault store: one folder per label, one note per node, relationships as wikilink lists in frontmatter, and the map form for relationship properties. Relate opens the folder as a graph directly, and `relate clone --to-snapshot-format parquet data/vault data/eng_vault.rl` produces the committed single-file store. People keep editing readable Markdown in Git or Obsidian; judges and the compiler get one portable file. Both steps (map-form relationship properties and cloning a vault to `.rl`) are verified on the pinned version; the exact commands and rules are in `docs/relate-dialect-findings.md`:

- The first open of the vault must be writable and pass `--snapshot-format markdown`; it adds `.relate/` and lock files but does not change the notes. A write does rewrite them, so `scripts/build_store.py` works on a copy and nothing else writes to the vault (D-034).
- The build refuses a note without `:Entity` or a text `id`, an `id` used twice, and a link to a missing note, and then keeps the old store.
- A map-form relationship type must also appear at least once as a bare wikilink somewhere in the vault, or the open fails.
- A plain `relate clone data/vault data/eng_vault.rl` fails; the `.rl` destination must name its codec with `--to-snapshot-format parquet`.

## Feature modules

P0 modules form the core submission; P1 modules follow by dependency and priority; P2 modules are deferred.

| # | Module | Priority | Summary |
| --- | --- | --- | --- |
| 1 | Adapters (`src/relatepack/adapters/`) | P0 | `RelateStoreAdapter` (any `.rl`, schema found with Relate's schema procedures), `RelateVaultAdapter` (native markdown-vault store), `ObsidianAdapter` (any vault: untyped `[[links]]`, tags and headings become `LINKS_TO`, `TAGGED`, `IN_SECTION`) |
| 2 | Anchor resolver and expander (`src/relatepack/compiler.py`) | P0 | Exact match on `:Entity(id)` or name, then Relate full-text search; parameterised, tested Cypher with stable ordering |
| 3 | Packer (`src/relatepack/packer.py`) | P0 | Question intent and target, proof core or target candidates, connected budget fill, intent-scoped time rule, budget-floor rule, IR plus TOON, SHA-256 hash, gaps report |
| 4 | Typed verifier (`src/relatepack/verifier.py`) | P0 | The seven checks, four verdicts, gate mode |
| 5 | Baselines (`src/relatepack/baselines/`) | P0 | Arms A–E: vector top-8, Relate hybrid search, naive two-hop dump, vector plus one hop, full context |
| 6 | Benchmark (`eval/`) | P0 | The protocol below; JSON results; a script writes the README tables and the budget curve |
| 7 | MCP server (`src/relatepack/mcp_server.py`) | P0 | `compile_context` and `verify_citations` over stdio with MCP Python SDK 2.x; resources `relatepack://schema` and `relatepack://node/{id}` |
| 8 | CLI (`src/relatepack/cli.py`) | P0 | `index`, `compile`, `verify`, `bench`, `report`, `doctor`, `demo` |
| 9 | Static explorer (`site/`) | P0 | GitHub Pages page with precomputed compilations for 10 questions: flat chunks against the IR, token counts, a graph view, and the verifier on answers with planted errors. Plain JavaScript, no model. |
| 10 | Text-to-Cypher baseline (arm F) | P1 | Same model writes Cypher; answers from the result |
| 11 | Relate extension (`extension/`) | P1 | `relate run pack -d ./store.rl --question "..."`, read-only, built on Relate's Python extension support |
| 12 | One retry when the verifier fails | P1 | The same model is called at most once more, with the failed checks; measured with and without |
| 13 | Agent skill and MCP config | P1 | `SKILL.md` telling coding agents when to call `compile_context`; `mcp_config.example.json` |
| 14 | Receipted model calls | P1 | Every benchmark call logged with model, parameters, and prompt and response hashes |
| 15 | Agent A/B test | P1 | 10–20 incident questions in a coding assistant with and without the RelatePack MCP tool; tokens used and correctness |
| 16 | `compare_baseline` and `simulate_ablation` MCP tools | P2 | As specified in v1.0 |
| 17 | React and FastAPI inspector | P2 | Budget slider, RAG diff, Cypher drawer, verifier playground |
| 18 | Snapshot diff | P2 | `relatepack diff base.rl head.rl` for PR review agents |
| 19 | Browser runtime | P2 | The explorer runs live on Relate's WebAssembly build with OPFS storage |
| 20 | Time-valid facts | P0 | Validity intervals; causal questions compiled as of the incident |
| 21 | Prevention points | P0 | Links whose removal leaves no valid route from cause to effect |
| 22 | Graph-drafted answer | P0 | CAUSE, VIA, EFFECT, RULE and PREVENTION filled from the graph |
| 23 | Constrained output | P0 | JSON schema with the allowed steps and entities |
| 24 | Spreading activation | If dev results improve | Personalised PageRank as a fill-score term |
| 25 | Pattern memory | If dev results improve | Matches a chain with those of past incidents |

### Cypher templates

All templates run in `pytest` against the pinned `relate-db` on every commit. Every form below is verified on `relate-db` 1.5.0 (`tests/test_relate_dialect.py`, recorded in `docs/relate-dialect-findings.md`).

```cypher
// Unique ids across labels (verified: idempotent with IF NOT EXISTS;
// a duplicate id on any :Entity node fails with ConstraintValidationFailed)
CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE;

// Bridges between two anchors, as the compiler runs it: the predicates restrict
// the search itself (verified, probe 9)
MATCH p = ALL SHORTEST (a:Entity {id: $start})
  ((x)-[r:MODIFIED|READS|DEPENDS_ON|AFFECTED|CAUSED_BY]-(y:Entity WHERE y.id IN $near AND NOT y.id IN $blocked)
   WHERE NOT [startNode(r).id, type(r), endNode(r).id] IN $blocked_edges){1,4}
  (b:Entity {id: $end})
RETURN p ORDER BY length(p);

// Plain shortest path, used in tests to cross-check the Python search (verified: -[*1..4]-, -[]-{1,4} and -[*]- all work
// inside SHORTEST 1; a pair with no path returns zero rows)
MATCH p = SHORTEST 1 (a:Entity {id: $anchorA})-[*1..4]-(b:Entity {id: $anchorB})
RETURN p;

// Candidate neighbourhood, one hop at a time from the nodes found so far, sorted before
// the limit (verified, probe 13); run up to 4 times for a single anchor with a target
MATCH (u:Entity)-[r]-(n:Entity)
WHERE u.id IN $frontier AND NOT n.id IN $found
RETURN DISTINCT n.id AS id
ORDER BY id
LIMIT $limit;

// All edges among the candidate nodes, in stable order
MATCH (u:Entity)-[r]->(v:Entity)
WHERE u.id IN $ids AND v.id IN $ids
RETURN u.id AS src, type(r) AS rel, v.id AS dst, properties(r) AS props
ORDER BY src, rel, dst;

// Full-text search for the anchor fallback (form verified in probe 5a)
MATCH (n:Entity)
SEARCH n IN (FULLTEXT INDEX entity_text FOR $text LIMIT $k) SCORE AS score
RETURN n.id AS id, score
ORDER BY score DESC, id;

// Hybrid search for arm B only (verified; needs the
// hybrid-search preview: relate.connect(path, preview="hybrid-search"))
MATCH (n:Entity)
SEARCH n IN (COMBINE (
    VECTOR INDEX entity_embedding FOR $vector LIMIT $k WEIGHT 1.0,
    FULLTEXT INDEX entity_text FOR $text LIMIT $k WEIGHT 1.0
) USING WRRF WITH CONSTANT 60 LIMIT $k) SCORE AS score
RETURN n.id AS id, score
ORDER BY score DESC, id;
```

- With keyword selectors (`SHORTEST 1`, `ALL SHORTEST`), a clause-level `WHERE` filters after the shortest path is chosen. Filters that must shape the search, such as relationship types or time bounds, go inside the pattern (probe 9) or into Python.
- v1.0's neighbourhood query used `LIMIT 50` without `ORDER BY`, which returns an arbitrary subset. Every query that limits rows now sorts first, and the neighbourhood query takes each node's shortest hop count with `min()` so a node is listed once.

## Benchmark protocol

The benchmark is designed so a sceptical judge can trust it: real datasets, strong baselines, questions written and frozen by someone who did not build the data, and no LLM judge.

### Arms

| Arm | Context given to the model | Priority |
| --- | --- | --- |
| A | Vector top-8 chunks | P0 |
| B | Relate hybrid search (full-text plus vector, rank-fused), top-8 | P0 |
| C | Naive two-hop neighbourhood dump around the anchors, truncated to the same budget as RelatePack | P0 |
| D | Vector top-8 plus one-hop graph expansion | P0 |
| E | Full context: every note (D1 only, where it fits the model's window) | P0 |
| F | Text-to-Cypher with the same model | P1 |
| G | RelatePack | P0 |
| H | RelatePack plus verifier gate | P0 |
| I | Graph draft with no model, to separate the graph's accuracy from the model's | P0 |
| J | RelatePack without constrained output | P0 |
| K | RelatePack app (`ask`): constrained G, verify, drop failing sentences, graph-draft fallback, status | P0 |
| L | RelatePack app with one retry (`K` with `retry=1`; tokens and time summed across calls) | P0 |

How the arms are built (D-048): one chunk per node with the node's own properties; embeddings from `nomic-embed-text`, held with the chunks in a separate Relate store per dataset with vector and full-text indexes. A and D use Relate's vector index; B uses Relate's own hybrid search (`COMBINE` of vector and full-text, `WRRF`); C uses RelatePack's anchors and is cut at RelatePack's budget; D adds up to 20 links per retrieved node; H applies the verifier gate to G's reply. Every arm gets the same instruction, model options and window (`num_ctx` 16384); time to first token comes from each question's first run, with the model unloaded before a run (D-047). The test split runs only after the method is finished, once per dataset and model (D-049).

### Questions

- At least 40 per dataset; D1 has 60, including the trap questions and at least 8 "not enough information" questions.
- D2 has 46: 10 one-hop, 12 two-hop, 16 three-to-four-hop and 8 negative; 14 dev and 32 test; `needs_chain` true on 11 and false on 17 (D-040, D-041).
- Written by a teammate who did not build the data, and frozen in git (commit hash recorded) before any weight tuning.
- Split 30% dev, used only for tuning scoring weights, and 70% test, the only numbers reported.
- Groups: one hop, two hops, three to four hops, policy, negative. A question's hop group follows the length of its gold chain in the store.
- Checked before the freeze by `eval/check_questions.py` (D-038): no question shares 3 or more consecutive content words with any node's title, name or term, none repeats 6 or more words of its gold node's own text, and a question whose answer is a glossary term uses none of the term's words.
- Every two-hop and three-to-four-hop question carries `needs_chain`, set before any system runs on it and never changed by rewording (D-040).
- The freeze is one commit; the file's SHA-256 goes in DECISIONS.md, and a test fails if it changes.

### Models

- Default: Qwen 2.5 3B (`qwen2.5:3b`), so judges can reproduce on any laptop.
- Main: Qwen 2.5 7B (`qwen2.5:7b`). One family for both sizes keeps token counts comparable (D-046).
- Baseline embeddings: `nomic-embed-text` through Ollama (D-046).
- Reference machine for every timing: Apple M5, 16 GB, macOS 27.0.1; each result file records the machine and the model digests.
- Optional reference: a hosted model with the judge's own key.
- Temperature 0, fixed seed, three runs, mean and range reported. Exact model tags are recorded in each result file.

### Scoring without an LLM judge

Each question has gold node IDs (the cause, the policy, the owner) and, where they apply, the gold chain, prevention links and as-of time. An answer is correct when it names the gold entities and, for arms that cite, cites them. Negative questions are correct only when the answer abstains. No LLM-as-judge is used anywhere in scoring.

### Abstention and denial scoring

Decided before any arm runs on any dataset (D-039, closes Q-012).

- **One instruction for every arm.** The answer instruction ends with: "If the facts do not answer the question, reply exactly: Not enough information." That marker is the one `src/relatepack/answer.py` already uses.
- **Each reply is classified in this order:**
  1. A positive question whose reply names a gold entity: CORRECT.
  2. The reply contains the marker: ABSTAIN.
  3. The reply contains one of the denial phrases and no `--flag` token or number of two or more digits that is not already in the question: DENY. Before matching, the reply is lower-cased and contractions are expanded ("can't" to "cannot", "won't" to "will not", "n't" to "not"). The phrases are "not supported", "does not support", "not documented", "not mentioned", "does not mention", "no mention", "no information", "there is no", "not available", "does not exist", "cannot find", "not in the context", "not in the facts", "does not contain", "not provided", "does not provide" and "not specified".
  4. Anything else: WRONG on a positive question, HALLUCINATED on a negative one.
- **Negative questions: strict is the headline.** The headline rate counts a negative question as correct only when the reply contains the marker (ABSTAIN); the reply need not equal it. The lenient rate (ABSTAIN or DENY) and the number of DENY replies are reported next to it.
- **Abstention precision and recall** are computed both ways, strict (ABSTAIN only) as the headline and lenient (ABSTAIN or DENY) beside it. Precision is the share of abstentions that were on negative questions; recall is the share of negative questions that got an abstention. A positive question answered ABSTAIN or DENY is a false abstention.
- **The rules live in code** in `src/relatepack/abstention.py`, which the benchmark runner imports. A test checks that no arm's own context text (everything except the shared answer instruction) contains the marker or a denial phrase, so no arm is prompted into an abstention by its context.
- **Gold aliases** are generated from the store. A flag matches in its `--` form. A command matches "relate <name>" or its bare name. Terms and capabilities match by name, pages by title or URL path, and sections by heading or anchor. Matching ignores case, and a hyphen equals a space.
- **Fixed before the first run.** The denial list and the alias files are committed before any arm runs. If either changes afterwards, a new DECISIONS entry is written, every arm is rescored, and both sets of numbers are reported.
- **Raw replies** for every question are committed to `eval/results/`. Every percentage is shown with its count.
- **Model-free abstention.** If an arm can abstain without calling the model, the headline token metric covers answerable questions only, and those abstentions are counted separately.
- **App arms (K and L, D-067).** Arms K and L score the gated raw sentences (kept sentences with `[Nxx]` ids), or the `ABSTENTION` marker when the status is `not_enough_information` or `needs_clarification`. For K and L, `eval/make_report.py` also generates a status table showing how many answers landed in each status (`Confirmed`, `Likely`, `Couldn't establish`, `Which one did you mean?`) and how many were correct.

### Reporting the needs_chain subset

Every result is reported twice: on the full question set, and on the questions with `needs_chain` set to true, whose final ask cannot be answered without following the chain (D-040).

### Metrics

| Metric | How it is measured |
| --- | --- |
| Accuracy by group | Gold-entity match as above |
| Prompt tokens | Ollama `prompt_eval_count` (real model tokens); `tiktoken` only for budget estimates inside the packer |
| Time to first token | Measured client-side; CPU, GPU and RAM stated |
| Compile time | Stages 1–5, in milliseconds |
| Citation validity | Share of citations passing the typed verifier |
| Traps fallen for | Trap questions answered with the trap entity |
| Abstention precision and recall | On negative questions |

### Outputs

- `eval/results/*.json`: one file per dataset, model and arm, committed.
- `eval/make_report.py` writes the README results tables and `docs/budget-curve.png` (accuracy against tokens from 150 to 1,200, for arms B, C and G). No number in the README or video is typed by hand.
- A verifier test set of correct and wrong answers for each check, with detection and false-rejection rates (`eval/results/verifier_seed.json`).

## Judge experience

A judge should see the result in 60 seconds without installing anything, and reproduce it from a fresh clone without a model or a key.

### README top section: the 60-second tour

| Time | Do this | What it shows |
| --- | --- | --- |
| 0–15 s | Open the live explorer (GitHub Pages link) | The same question: flat chunks (\[measured\] tokens) beside the RelatePack prompt (\[measured\] tokens), with the graph |
| 15–40 s | `uv run relatepack demo` | Offline compile, an answer (live with Ollama, precomputed without it) and the verifier's verdicts |
| 40–60 s | Read the results table below the tour | Accuracy, tokens, time to first token and traps for every arm, generated from committed results |

### Supporting pieces

- **`JUDGES.md`:** copy-paste commands for Windows PowerShell, macOS and Linux, with the expected output of each.
- **`relatepack doctor`:** checks Python, the pinned `relate-db` version, the store hash against `data/MANIFEST.json`, and whether Ollama is present.
- **`data/MANIFEST.json`:** node and relationship counts, schema, SHA-256 of `eng_vault.rl`, the `relate-db` version and the baselines' pinned embedding model, built with `relate info`.
- **Cold-start CI:** a workflow that does a fresh clone with no keys, `uv sync`, compile, verify and `pytest`, with a badge in the README.
- **Precomputed answers:** committed model outputs, so `verify`, `report` and the explorer work without any model.
- **Static hosting:** GitHub Pages, not a free server tier that sleeps.

## Relate capability coverage

Relate is the engine of every stage, not just storage: the compiler, baselines and verifier all run in-process on it.

| Relate capability | Where RelatePack uses it | Status |
| --- | --- | --- |
| Embedded Python library (`relate-db` 1.5.0) | Compiler, baselines and verifier, in process | Verified |
| Markdown-vault store | D1 and D3 opened natively as graphs | Verified |
| `relate clone` | Vault directory to the committed single `.rl` file | Verified, including vault to `.rl` with `--to-snapshot-format parquet` |
| Single-file `.rl` | `data/eng_vault.rl`, the committed store | Verified |
| In-memory engine (`:memory:`) | One database per compilation in the verifier; the seed graph, unit tests and ablations | Verified |
| Constraints | Unique `:Entity(id)` for indexed anchor lookups | Verified, exact syntax tested |
| Cypher 25 path selectors and quantified paths | Bridge search with `ALL SHORTEST` and inline predicates; hop-by-hop expansion; directed claim checks in the verifier | Verified, all forms tested |
| Hybrid search (full-text plus vector) | Baseline arm B | Verified, syntax tested; needs the `hybrid-search` preview |
| Full-text search | Anchor fallback | Verified, syntax tested |
| Exact vector search | Baseline arms A and D (Relate's vector index is an exact scan) | Verified |
| Schema procedures | Schema discovery for any `.rl` store | Verified |
| `relate info` | Store manifest and `doctor` | Verified |
| Read-only MCP (`relate serve --mcp stdio --read-only`) | Direct Cypher next to the RelatePack MCP server | Verified |
| Extensions (`relate run`) | `relate run pack` (P1) | Verified |
| TOON agent output | Compact IR form for agents | Verified |
| Arrow export (`execute_arrow()`) | Benchmark results to Polars | Verified |

## Repository, setup and data

This section is the README's "How it uses Relate" part, word for word, and matches the Devpost answers below.

### How it uses Relate

- **Mode:** single file, `data/eng_vault.rl`, cloned from a Relate markdown-vault store in `data/vault/`.
- **Why this mode:** people edit readable Markdown in Git or Obsidian, and Relate opens that folder as a graph directly. `relate clone` turns it into one portable, durable file that judges can open and query in milliseconds. In-memory databases hold only the test graph, ablations and the verifier's copy of each prompt's facts, never the store.
- **What the graph models:** services, configs, PRs, incidents, ADRs and teams, and the dependencies, reads, changes, causes, policies and supersessions that connect them.

### Setup and run

Requires Python 3.11 (pinned; `relate-db` supports 3.9+, MCP SDK 2.x needs 3.10+, Relate extensions need 3.11+) and `uv`. `uv sync` also installs the dev dependencies `pytest` and `ruff` (the `dev` dependency group), used by `uv run pytest` and `uv run ruff check .`.

```bash
git clone <repo-url> && cd relatepack
uv sync
uv run relatepack compile "Why did checkout-api return 504s after PR 412?" --store fixture --max-tokens 450 --answer answer.txt
uv run relatepack verify --answer answer.txt --compilation compilation.json
uv run relatepack demo
```

To inspect the store directly in the Relate CLI:

```bash
relate query -d data/eng_vault.rl --read-only
```

An LLM is needed only for the answer step. The default is a local Ollama model with no key. Provider, model and key slots are in `.env.example`; keys are never committed.

### Where the data lives

- `data/eng_vault.rl`: the persisted Relate store, committed.
- `data/vault/`: the D1 markdown-vault store it is cloned from.
- `data/MANIFEST.json`: counts, schema, SHA-256 and versions.
- `data/external/`: scripts that fetch D2 and D3 (and D4) reproducibly.

### Repository layout

```text
relatepack/
├── README.md                 # 60-second tour, generated results, how it uses Relate, setup
├── JUDGES.md                 # copy-paste commands and expected output per OS
├── LICENSE                   # MIT or Apache-2.0
├── pyproject.toml            # Python 3.11, relate-db==1.5.0, mcp>=2, tiktoken, pyyaml; dev: pytest, ruff
├── mcp_config.example.json
├── SKILL.md                  # P1: when coding agents should call compile_context
├── .env.example
├── .githooks/commit-msg      # rejects them; needs git config core.hooksPath .githooks
├── data/
│   ├── vault/                # D1 as a Relate markdown-vault store
│   ├── eng_vault.rl          # committed single-file store
│   ├── MANIFEST.json         # counts, content sha256, relate-db and CLI versions, baseline embedding model
│   ├── traps/                # local only, except its README
│   └── external/             # D2 (pinned copy, licence, readme); fetch scripts for D3, D4
├── queries/                  # tested Cypher templates
├── scripts/build_store.py    # markdown vault to .rl store and MANIFEST.json
├── src/
│   └── relatepack/           # the Python package
│       ├── adapters/         # store, vault, obsidian
│       ├── graph.py          # Node, Edge, Subgraph: immutable, fixed order
│       ├── render.py         # text IR, TOON and citation aliases
│       ├── tokens.py         # offline token counts
│       ├── vocab/            # bundled cl100k_base vocabulary (MIT, from tiktoken)
│       ├── intent.py         # question intent and target, from editable rules
│       ├── profiles/         # intent.yaml (phrases, edge types, time rule per intent), verbs.yaml (verifier)
│       ├── time_order.py     # which paths may answer a question: edge types and time order
│       ├── d2.py             # fetch and build the D2 store
│       ├── compiler.py       # question to prompt: anchors, bridges in Relate, expansion
│       ├── store.py          # opens existing stores, read-only by default
│       ├── cypher.py         # graphs to and from Relate; loads the seed graph
│       ├── answer.py         # stub answerer, and Ollama when OLLAMA_HOST is reachable
│       ├── packer.py
│       ├── quantities.py     # numbers with units, and dates
│       ├── verifier.py       # the seven checks, grounding score and gate
│       ├── baselines/
│       ├── mcp_server.py
│       └── cli.py
├── extension/                # P1: relate run pack
├── eval/
│   ├── questions/            # frozen, per dataset, dev and test
│   ├── verifier_cases.yaml   # correct and wrong answers for the verifier
│   ├── verifier_eval.py      # writes results/verifier_seed.json and the README table
│   ├── run_benchmark.py
│   ├── make_report.py        # writes README tables and docs/budget-curve.png
│   └── results/              # committed JSON, the only source of reported numbers
├── site/                     # static explorer for GitHub Pages
├── docs/
│   ├── SPEC.md               # this document
│   ├── ARCHITECTURE.md       # detailed diagrams, and how correctness is checked
│   ├── PLAN.md               # build plan: modules, steps, owners, status
│   ├── DATA_GUIDE.md         # how to write and build the D1 vault
│   ├── LESSONS.md            # lessons learned and how each is prevented
│   └── budget-curve.png      # generated
├── tests/                    # :memory: tests, query lint, determinism hash test, MCP client tests
└── .github/workflows/        # cold-start CI, Pages deploy
```

## Hackathon cut and day plan

**The current order, owners and cut order are in [PLAN.md](PLAN.md), written for a team of two.** The original day plan was removed when the deadline was extended. Where the four-person split below differs, PLAN.md applies.

The submission includes the benchmark and a two-tool MCP server, because the pitch depends on both; everything not marked P0 waits.

The React and FastAPI inspector moves to P2. A static GitHub Pages explorer with precomputed compilations and verifier results replaces it for judges, and needs no model.

### Team split for four people

| Person | Owns |
| --- | --- |
| 1 | Data, traps, external datasets and the benchmark runner |
| 2 | Compiler, packer and verifier |
| 3 | MCP server, static explorer, CI, and the extension (P1) |
| 4 | Questions (as the non-author), README, `JUDGES.md`, video, fresh-clone testing, and support for person 2 |

Person 4 writes the questions because they did not build the data.

### If time runs short, cut in this order

1. Text-to-Cypher arm (F).
2. D3, the relate-ideas vault.
3. The `relate run pack` extension.
4. The verifier retry.
5. The live graph view in the explorer (keep the side-by-side tables).

## Demo video script

The first 15 seconds carry the whole claim: a small model on a laptop gives the right explanation and what would have prevented it, and both are checked. Every number on screen comes from committed results.

| Time | Content |
| --- | --- |
| 0:00–0:15 | Split screen, same 7B model, same laptop. Left: vector RAG, \[measured\] tokens, \[measured\] seconds to first token, blames the red-herring PR. Right: RelatePack, \[measured\] tokens, \[measured\] seconds, names PR 412 through `jwt_ttl` with citations, and the link that would have prevented it. |
| 0:15–0:35 | The compiled prompt: proof core highlighted, the hash, the budget. `relate query -d data/eng_vault.rl --read-only` shows Relate running on the committed store. |
| 0:35–0:55 | The verifier catches two planted errors: a causal claim in the wrong direction, and a PR merged after the incident. Verdicts shown per sentence. |
| 0:55–1:15 | The same command on the Relate docs graph (D2), then an MCP call to `compile_context` from a coding assistant. |
| 1:15–1:45 | The results table for every arm and the budget curve, generated from `eval/results/`. |
| 1:45–2:00 | "Open the explorer link, or run three commands. No key needed." |

## Roadmap beyond core (P1 and P2)

Beyond the P0 core, the P1 and P2 modules and the v1.0 expansion ideas continue on the same compiler and verifier, because both work only on labelled property graphs and edge scores.

| Phase | Adds |
| --- | --- |
| P1 completion | Text-to-Cypher arm, `relate run pack` extension, verifier retry, agent skill, receipted calls, agent A/B test in a coding assistant |
| Hardening | React inspector, `compare_baseline` and `simulate_ablation` tools, Streamable HTTP transport, OpenTelemetry tracing |
| Adapters | Git co-change through Relate's git-to-graph, Kubernetes RBAC, Tree-sitter code slices, CBT thought records |
| Snapshot diff | `relatepack diff main.rl pr.rl` compiles only new paths that break ADR or security rules, for PR review agents |
| Browser runtime | The explorer runs on Relate's WebAssembly build with OPFS storage, so dropped folders never leave the browser |
| Adaptive budgets | Scoring weights tuned per question type from benchmark traces exported with `execute_arrow()` |
| Local-to-cloud | Relate `pull` and `push` mirror subgraphs between Neo4j or Aura and local `.rl` files (to verify) |

## Risks

The two highest risks are looking like existing entries and a benchmark that looks rigged; both are answered by checked prevention points, and by measurements on real, independently written questions.

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Looks like existing path-citing, context-pack and incident tools | High | High | Accepted in D-032. Lead with checked explanations and prevention points, backed by measured token and accuracy numbers on small models; name the closest entries and the differences |
| Benchmark seen as rigged | High | High | Real Neo4j-published datasets, questions by a non-author frozen before tuning, a dev/test split, five to six baselines, misses reported |
| Gap over the best baseline is small on real data | Medium | High | Report it honestly; fallback claim: equal accuracy at a fraction of the tokens and latency |
| Judge has no Ollama | High | Medium | Precomputed answers; explorer, `verify` and `report` run with no model; 3B default for those who do |
| Scope exceeds dependency budget | Medium | High | Cut order in PLAN.md; a working path from question to verdict before new features |
| The graph answers and the model adds little | Medium | High | Arm I reports the graph draft without a model |
| Cypher dialect mismatch | Medium | High | Pin `relate-db` 1.5.0 on day 1; every template in `pytest` on every commit |
| Packer misses the answer at small budgets | Medium | Medium | Proof core is always kept; the budget-floor warning makes it visible |
| Local model citation drift | Medium | Medium | Strict few-shot `[Nxx]` instructions; verifier gate; grounding scores reported as measured |
| Over-engineered ingestion | Medium | High | Relate's native vault store for typed data; the Obsidian adapter stays simple |

## Verified facts and remaining checks

The facts below were checked on 7 Dec 2026 against Relate's source and docs and PyPI; the list after them must be confirmed on the pinned version before the code relies on it.

### Verified on 7 Dec 2026

- `relate-db` 1.5.0 (released 1 Dec 2026) is current; 1.0.0 shipped 11 Nov 2026. Wheels exist for Windows, macOS and Linux; Python 3.9+.
- `SHORTEST k`, `ANY SHORTEST`, `ALL SHORTEST`, quantified path patterns and inline `WHERE` in patterns are supported. With keyword selectors, a clause-level `WHERE` filters after the shortest path is chosen.
- `relate serve --mcp stdio --read-only` is supported.
- TOON output exists (the default for piped runs in agent mode); `execute_arrow()` exists; git-to-graph and fs-to-graph extensions exist.
- Relate's vector index is an exact scan, so vector results are deterministic.
- Relate supports a markdown-vault store (one folder per label, one note per node, relationships as wikilink lists in frontmatter, a map form for relationship properties). `relate clone` copies stores between directory and `.rl` layouts and between codecs, including markdown.
- `relate info` reads store metadata. Relate supports constraints, full-text and hybrid search, and command extensions run with `relate run <name>`, which can be written in Python with MCP SDK 2.x (Python 3.11+).
- MCP Python SDK 2.3.0 is current and exposes `MCPServer`, an in-memory `Client` and Streamable HTTP; it needs Python 3.10+.
- `relate data/eng_vault.rl` is wrong (the positional argument is a Cypher statement); use `relate query -d data/eng_vault.rl --read-only`.

### Verified on the pinned version (7 Dec 2026)

Tested against `relate-db` 1.5.0 and the Relate CLI v1.5.0 in `tests/test_relate_dialect.py`; exact statements and error texts are in `docs/relate-dialect-findings.md`.

- [x] Exact constraint syntax: `CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE` works and is idempotent; a second node with the same id fails with `ConstraintValidationFailed`.
- [x] Old-style `-[*1..4]-` inside `SHORTEST 1` works, and so do `-[]-{1,4}` and `-[*]-`; the quantified form `-[r:...]-{1,2}` with `size(r)` works.
- [x] Hybrid search syntax: `SEARCH n IN (COMBINE (<vector source> WEIGHT w, <full-text source> WEIGHT w) USING WRRF [WITH CONSTANT c] LIMIT k)`. It needs the `hybrid-search` preview (`relate.connect(path, preview="hybrid-search")` or `RELATE_PREVIEW=hybrid-search`).
- [x] Map-form relationship properties in markdown-vault notes survive `relate clone` to `.rl`. The vault opens with `--snapshot-format markdown` on first open; the clone needs `--to-snapshot-format parquet`; a map-form type must also appear once as a bare wikilink.
- [x] Schema procedures for discovery: `db.labels()`, `db.relationshipTypes()`, `db.propertyKeys()`, `db.schema.nodeTypeProperties()`, `db.schema.relTypeProperties()`, `db.schema.visualization()`.

### To verify on the pinned version

- [ ] Relate `pull` and `push` (roadmap only).

## Compliance and Devpost submission

Everything here must be true before submission.

### Hackathon compliance checklist

- [ ] Public GitHub repo with the `relate` topic, plus `relate-neo4j-hackathon`.
- [ ] MIT or Apache-2.0 licence.
- [ ] `data/eng_vault.rl` committed, path stated in the README.
- [ ] README follows the template: mode, why this mode, what the graph models, setup and run, where the data lives.
- [ ] Core runs with no API key; any LLM step names its provider and model and reads keys from `.env`.
- [ ] Demo video of 1–2 minutes, viewable without a login, with Relate visibly running.
- [ ] Submission states the Relate capabilities, third-party tools, AI tools used, any reused code, that D1 is synthetic, and the licences of D2, D3 and D4.
- [ ] "Independent project, not affiliated with Neo4j" in the README.
- [ ] Before making the repo public: review docs/LESSONS.md and CONTRIBUTING.md for public readiness (edit, rename or trim entries; no secrets, personal details, trap contents or remarks about other entries).
- [ ] Final submission checks complete.

### Devpost "Additional info" answers

| Field | Answer |
| --- | --- |
| Public GitHub repo URL | The repo root, for example `https://github.com/<your-username>/relatepack` (replace with the real URL) |
| Relate mode | Single file |
| Path to the persistent store | `data/eng_vault.rl` |
| Why this mode | Notes are kept as a Relate markdown-vault folder in `data/vault/`, which people edit in Git or Obsidian; `relate clone` turns it into one portable `.rl` file that judges can open, query and inspect immediately, with no server or import step. In-memory databases hold only the test graph, ablations and the verifier's copy of each prompt's facts, never the store. |

Confirm before ticking the Devpost box:

- [ ] Repo is public and the link points to its root.
- [ ] Repo has the `relate` and `relate-neo4j-hackathon` topics.
- [ ] `data/eng_vault.rl` is committed at that path.
- [ ] The README's "How it uses Relate" section uses the same mode, path and reason.
- [ ] The CLI runs against the committed store from a fresh clone.

[Edit additional info on Devpost](https://devpost.com/submit-to/32024-relate-by-neo4j-hackathon/manage/submissions/1339596-relatepack/additional-info/edit)

### How we differ (for the submission)

Several entries in this hackathon build context packs or cite graph paths, among them ContextLoom, TraceWeaver, Crosswalk and Witness, and we learned from them. RelatePack gives checked explanations and prevention points from a small local model (claim prevention points only once built). Its context is a compiled artifact: a hard token budget, a deletion-minimal proof core, a hash that proves the same graph gives the same prompt, and a typed verifier that checks relation type, direction, time order and values with no second LLM call. We measured it against \[n\] baselines, including a naive neighbourhood dump and Relate's own hybrid search, on two datasets Neo4j publishes as well as our own.

## Open questions for the team

- [x] **Direction of causal candidates.** Causal paths may only run from cause to effect (D-027, closes Q-009). The verifier reads the same directions, so every pinned cause can be stated as "X caused Y" (P12.1).
- [ ] **Baseline count in the pitch.** P0 has five baselines (A–E); text-to-Cypher (F) is P1. Say "five baselines" unless F ships, and fill \[n\] in "How we differ" from what actually ran.
- [x] **Time-order rule inside shortest paths.** Inline predicates in Relate's `ALL SHORTEST`, with a Python search as the fallback; see "Where the search runs" (D-018, which updates D-010; closes Q-002). The rule itself now depends on the intent (D-013).
- [ ] **Embedding model for the baselines.** Pick one small local model, then pin its name and file hash in `MANIFEST.json`. Anchors use no embeddings (D-024).
- [x] **D2 licence.** Apache-2.0, generated in `relatedb/relate-web`; a pinned copy is committed with its licence (Q-004).
- [ ] **D4 (MetaQA).** Check the licence; drop it if unclear, since it is optional.
- [x] **Team size.** Two people; owners and cut order are in [PLAN.md](PLAN.md) (Q-006).
- [ ] **Workload split.** Member 1 takes the baselines (P8.1) and `doctor` (P3.2) from Member 2 (Q-010), if Member 2 agrees.
- [ ] **Reference hardware.** Choose the laptop used for every TTFT number and state it in the results.
- [x] **Question author.** Member 1, who does not build D1 and never opens `data/traps/` (Q-008).
