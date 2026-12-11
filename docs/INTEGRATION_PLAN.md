# Integration plan: one call, a general result, every interface

Status: W1 to W7 and the retry hook are built and tested (`src/relatepack/ask.py`, `serve.py`,
`tests/test_ask.py`); W8 to W10 are open. Each work item below says which. Work items are ordered by
dependency, not by date; when each is built is the team's decision. Accepted design choices get a
DECISIONS entry before the code that depends on them.

## 1. Goal

Today RelatePack is used in three steps with two files in between: `compile` writes
`compilation.json`, a model writes `answer.txt`, then `verify` reads both. That is fine for
debugging and for the benchmark, but nobody can plug it into a chat app or another program.

The goal: **one call takes a question and returns one checked answer in a general shape**, the same
for any graph and any question, available from the command line, Python, HTTP, any chat app and
MCP. The model writes the answer in its own words; RelatePack chooses what the model reads and
checks every sentence it writes.

**The target stays small local models** (Qwen 2.5 3B and 7B, D-046), running on a laptop with no
key or network. Each part of this plan follows from their limits:

| Small-model limit | What the plan does about it |
| --- | --- |
| Small context window; long prompts are slow on a laptop | Compile sends a few hundred tokens of selected facts, not pages of text |
| They state things the facts do not support | Every sentence is checked; failures are removed before anyone sees them |
| They are unreliable at calling tools (MCP) | RelatePack runs the whole flow itself; chat apps reach it as a model server, so no tool calling is needed |
| They misread links (direction, time order) | The verifier names the mistake; the retry hook can give one more try |
| They may produce nothing usable | The graph's own draft answers instead |

Larger or hosted models work through the same interfaces, but they are not what this plan is tuned
for or measured on.

## 2. What exists today

| Part | Where | State |
| --- | --- | --- |
| Open any store or markdown vault | `adapters.open_source` | Exists (P4.4) |
| Intents, targets, direction rules per schema | `profiles/intent.yaml`, `profiles/verbs.yaml`, `intent.load_profile` | Exists; a generic profile is used when a store has none of the profile's relationship types |
| Compile: anchors, proof paths, ranked fill, gaps, prevention points, compact prompt | `compiler.compile_question` | Exists |
| Model call | `answer.generate`, `answer.ollama_answer` | Exists; Ollama only |
| Answer without a model | `answer.graph_draft` (arm I), `answer.stub_answer` | Exists |
| Sentence checks with four verdicts and a gate | `verifier.verify` | Exists |
| MCP server with `compile_context` and `verify_citations` | `mcp_server.py` | Exists; opens the store on every call |
| `demo` command (compile, answer, verify at once, printed for people) | `cli.py` | Exists |

## 3. Review of the outside concerns

| Concern | Verdict | Handled by |
| --- | --- | --- |
| Intent classes only fit D1 | Partly true: the default profile is D1's, but other profiles load and a generic one exists | W9 (profile guide) |
| Anchor matching assumes our naming | Mostly outdated: exact, full-text and hybrid search; adapters open any store | Nothing new |
| Domain rules in verifier code | True: time fields per label, `CAUSED_BY`/`RESOLVED_BY`/`MODIFIED`, and supersession are in code | W8 |
| Tuned to the benchmark | Partly true: D2 is real data with blind, frozen questions, and the loss there is published | README sentence only |
| Required paths feel vault-specific | Weak: `--store` takes any store | W5 puts `ask` first in the README |
| Three steps and two files per question | True | W1, W5 |
| Model call outside the main flow | True | W1, W4 |
| No stable interface | Partly true: MCP exists; no single call, no HTTP, no Python entry point | W1, W6, W7 |
| No documented output format | True | W1 (JSON schema) |
| Store reopened on every call | True, minor | W7 (open once) |
| Four verdicts, no default policy | True | W2 (one status, drop by default) |

## 4. Principles

1. **The graph is internal memory.** End users see answers and the real sources behind them (a PR,
   an incident report, a decision record, a docs page), never graph structure: no nodes, links,
   relationship type names, aliases such as `[N01]`, Cypher or "checked against the graph". Graph
   detail lives only in `details`, for developers and the benchmark, and in the demo and README,
   where showing Relate at work is the point.
2. **Answer first.** The first sentences answer the question. Sources are one click away, never in
   the way.
3. **General output.** The result has no domain words. Incident, PR or ADR appear only as data from
   the graph, never as field names or fixed templates.
4. **The model writes, the graph decides what stands.** The model is free in wording and layout.
   Every sentence it writes is checked; what fails is removed. Explanation, related facts, what is
   missing and sources come from the graph, not from the model.
5. **Never fill gaps with guesses.** When the graph cannot answer, say what is known, what is
   missing and what would settle it.
6. **"Caused" only with a causal path.** Without a `CAUSED_BY` path the wording is "most strongly
   linked", and the status says so.
7. **No new dependencies without agreement.** The HTTP server uses the standard library.
8. **The benchmark is untouched.** The measured path (compile, answer, verify) does not change; the
   new parts sit on top of it. Any change to the method itself (W8) must leave frozen D2 results
   identical.

## 5. The workflow

```
question
   │
1. Understand   intent and anchors, from the profile (generic profile if none fits)
2. Compile      the small prompt: proof paths first, then ranked nearby facts up to the budget,
                written compactly (tables, each node once, short aliases); gaps recorded aside
3. Answer       one model call; the model writes from those facts only
4. Verify       every sentence checked: link type, direction, time order, values, supersession
                unsupported or contradicted sentences are removed
   [retry slot: an optional corrective retry; off by default, tuned by the team]
5. Result       one general result (section 7)
   │
CLI · Python · POST /ask · chat apps (OpenAI-compatible proxy) · MCP
```

### What compaction means

Compile never sends the whole graph. It finds the anchors the question names, adds the shortest
valid paths between them (kept whatever the budget), then fills the rest of the budget (450 tokens
by default) with the best-ranked nearby facts, and writes them as compact tables with each node
once. Everything else is left out.

Measured on D2 with the 3B model: RelatePack's median prompt is about 610 tokens against about
2,500 for Relate hybrid search top-8, but answers 25% correctly against 62%. **The weak point is
choosing the right facts, not the model call.** Improving selection is the main lever for accuracy
and is tracked separately from this plan (D1 dev rounds, D-051's rules).

### What the retry slot is for

It is for a model that misreads facts it was given: a link stated backwards, the wrong change
named, a fix placed before the incident. The verifier names the mistake and the model may try once
more with the same prompt. It cannot fix a fact that compile left out. The slot is built as a hook,
off by default; whether to enable it, and how, is the team's call. In the benchmark it would be its
own arm.

## 6. Where the information comes from

RelatePack does not create the knowledge; it assumes a Relate graph already exists and only reads
it. Today the graphs come from:

| Graph | Made by | How |
| --- | --- | --- |
| D1, engineering vault | The team, by hand | Markdown notes with typed links (`data/vault/`, synthetic), turned into `data/eng_vault.rl` by `relatepack.vault` with the Relate CLI |
| D2, Relate docs | The Relate project | Their published `graph.cypher`, loaded by `relatepack.d2`, which adds only the `:Entity` label, ids, names and the full-text index |
| Anyone else's | The user | Any `.rl` store, or a folder of Relate markdown notes, opened by `adapters.open_source` |

So for a real team, someone has to write or generate the notes and their links. Without that,
RelatePack has nothing to answer from. Ways to fill it, none built:

| Way | What it gives | Concern |
| --- | --- | --- |
| Hand-written notes (as D1) | Exact, typed links | Effort; goes stale |
| Importers from systems of record: Git history (Relate's git-to-graph extension), the GitHub API (PRs, issues, reviews), an incident tool's export, an ADR folder | Real links from real records (PR changed file, incident references PR, ADR names a config) | One importer per source; each needs a profile mapping; links are only as good as the records |
| A model reading free text and proposing links | Coverage of prose (postmortems, docs) | Its links are guesses, which is what RelatePack exists to avoid; at most as proposals a person accepts, and marked as such |

Recommended direction, for the team to decide: importers from systems of record first, since their
links are facts, starting with Git and PRs (the git-to-graph extension already exists in Relate);
model-proposed links only as reviewed suggestions. This is tracked as W10.

## 7. The result

One object, the same for every interface. `ask` returns it; the CLI prints it; HTTP and MCP send it
as JSON; the chat proxy renders it.

| Field | Type | Holds | Comes from |
| --- | --- | --- | --- |
| `question` | string | The question as asked | Input |
| `answer` | string | The model's answer, only the sentences that passed; or the graph draft if none did | Model, verifier, `graph_draft` |
| `status` | object | `{"code": "grounded", "label": "Confirmed"}`; codes and labels in section 8 | Section 8 |
| `explanation` | list of strings | How the answer connects, as plain sentences: "PR #412 changed the session token lifetime setting." | Proof paths, worded by the profile's phrases |
| `related` | list of strings | Nearby facts worth knowing, as plain sentences | Compiled fill facts |
| `missing` | list of strings | What the available records do not show, in plain words: "No change to this setting before the incident is recorded." | Gaps report |
| `choices` | list | Candidate names to pick from, only with `needs_clarification` | Anchor warnings |
| `extras` | object | Profile-defined sections in plain sentences, such as `prevention` when the profile defines prevention points; empty otherwise | Profile |
| `sources` | list | The records behind the answer, as a person knows them: title, kind (from the node's label, e.g. "Pull request"), and where it lives (note path or URL when the store has one) | Compilation, source notes |
| `details` | object | Everything graph-shaped: node ids, links and their types, `[Nxx]` aliases, verdicts per sentence, removed sentences with reasons, prompt and answer tokens, model, budget, compilation hash, `format` version | Verifier, compiler |

Rules:

- No field name names a domain concept. Profile-specific content lives under `extras`.
- Outside `details`, no field contains graph words: no node ids in place of names, no relationship
  type names, no aliases. Names come from the node's `name` or `title`; link wording comes from the
  profile's phrases (`verbs.yaml`), with a generic fallback ("is linked to") for unknown types.
- `details` keeps everything a developer or the benchmark needs; normal views hide it.

Who sees what:

| Audience | Sees |
| --- | --- |
| End user in a chat app or the `ask` command | Answer, status label, then on request: why, related, missing, sources. No graph. |
| Developer or API client | The same, plus `details` |
| Judges, demo video, README | The graph shown on purpose: Relate running on the store, the paths, the checks |
- The shape is versioned (`details.format`) and published as a JSON schema in
  `docs/schema/ask-result.json`, with a test that real results validate.

## 8. Status rules

The code is for programs; the label is what people see.

| Code | Label shown | When |
| --- | --- | --- |
| `needs_clarification` | "Which one did you mean?" | An anchor is ambiguous (two or more candidates and nothing decides) or no anchor is found for a question that needs one. `choices` lists the candidates. No model call is made. |
| `not_enough_information` | "Couldn't establish" | No grounded path joins the anchors, or every sentence was removed and the graph draft has nothing to say. `missing` is filled from the gaps report. |
| `partly_grounded` | "Likely" | Some sentences were removed, or the answer rests on an indirect link where the question asks for a cause. |
| `grounded` | "Confirmed" | Every kept sentence is SUPPORTED, nothing was removed, and the path type matches the question. |

The default gate is **drop**: removed sentences never reach `answer`; they are listed in `details`.
From a model, only SUPPORTED sentences are kept: an uncited or uncheckable sentence (UNDETERMINED) is
removed too, so a claim the model did not cite never reaches people (D-068).

## 9. Work items

Each item lists what it delivers, where, how it is checked and what it needs first.

### W1. `ask` and the result (built)

- **Delivers:** `relatepack.ask(question, store, *, model=None, endpoint=None, max_tokens=450,
  profile=None, retry=0, answerer=None, use_model=True, context=None) -> AskResult` in
  `relatepack.ask` (not re-exported from the package root, so the module and the function keep
  distinct names); `AskResult.to_json()`; the JSON schema. `Asker` keeps one store open for many
  questions; `AskWorker` runs an Asker on a thread of its own, because a Relate connection may only
  be used on the thread that opened it (servers answer on other threads).
- **Where:** `src/relatepack/ask.py`; `docs/schema/ask-result.json`.
- **Behaviour:** open the store, compile, answer (model if given and reachable, else graph draft),
  verify, drop failures, fill the result. Reuses existing functions; no engine logic is copied.
- **Checks:** a result on the seed fixture validates against the schema; a contradicted sentence is
  removed and listed in `details`; with no model the graph draft answers and the status is right.
- **Needs:** nothing.

### W2. Status and general sections (built)

- **Delivers:** the status rules of section 8; `explanation`, `related`, `missing` and `extras` as
  plain sentences worded from the profile's phrases; `sources` as records people know (title, kind,
  location); all graph detail moved into `details`.
- **Where:** `src/relatepack/ask.py` (or `result.py` if it grows).
- **Checks:** one test per status on the seed fixture; no D1 word appears in field names (test
  over the schema); outside `details`, no result contains a node id used as a name, a relationship
  type name or an alias such as `[N01]`.
- **Needs:** W1.

### W3. No-answer and clarification (built)

- **Delivers:** `not_enough_information` results that state what is known (`related`), what is
  missing (`missing`) and what would settle it; `needs_clarification` with `choices` instead of a
  guess.
- **Checks:** a look-alike name gives `needs_clarification`; a question with no grounded path gives
  `missing` entries taken from the gaps report.
- **Needs:** W2.

### W4. Any OpenAI-compatible model server (built)

- **Delivers:** besides Ollama's native API, a client for `/v1/chat/completions`, so the local
  runners people use for small models (llama.cpp, LM Studio, vLLM, Jan and Ollama's own `/v1`) all
  work. Settings `RELATEPACK_ENDPOINT` and `RELATEPACK_MODEL`; temperature 0 and a fixed seed where the server supports them.
- **Where:** `src/relatepack/answer.py`; `.env.example`.
- **Checks:** a test against a local fake server; the benchmark's Ollama path is unchanged.
- **Needs:** nothing (W1 uses it when present).

### W5. `relatepack ask` command (built)

- **Delivers:** `relatepack ask "question" --store X [--model M] [--endpoint URL] [--json]`. Prints
  the answer, the status label, then Why / Related / Missing / Sources; `--json` prints the result.
- **Where:** `src/relatepack/cli.py`; README and JUDGES.md show `ask` first, the three-step path
  second, as the way to look inside.
- **Checks:** one end-to-end CLI test on the fixture; `--json` output validates.
- **Needs:** W1, W2.

### W6. `relatepack serve`: HTTP and chat apps (built, except `--stream-flag`)

- **Delivers:** a local server on the standard library (`http.server`):
  - `POST /ask` returns the result.
  - `POST /v1/chat/completions` and `GET /v1/models` make RelatePack look like a model server, so
    any chat app with a custom base URL can use it. The model is listed as `relatepack-<model>`.
  - The last user message is the question; earlier turns supply follow-up context (the previous
    turn's anchors are carried forward when the new message names none).
  - The chat app's side requests (titles, tags, follow-up suggestions, autocomplete) are passed
    straight to the upstream model, untouched.
  - The reply text is the answer, then the status label, then a collapsed block in markdown (Why,
    Related, Missing, Sources) in plain words, with no graph terms. The full result, `details`
    included, is attached in the response for apps that read it.
  - Default: wait for the full answer, verify, then send (as one stream chunk if the app asked for
    streaming). Option `--stream-flag`: stream the model's text as it comes, then append a
    plain note on any sentence the records do not support; such sentences can then only be flagged,
    not hidden.
  - The store is opened once at start.
  - Not built: `--stream-flag`. Every reply is checked whole before it is sent.
- **Where:** new `src/relatepack/serve.py`; `cli.py`.
- **Checks:** a test client against the server: `/ask` validates; a chat request returns the answer
  with the status label and no graph terms; a title request is passed through unchanged;
  streaming default sends one chunk.
- **Needs:** W1, W2, W4.

### W7. MCP `ask` tool (built)

- **Delivers:** an `ask` tool on the existing server returning the result; the store opened once at
  start; `compile_context` and `verify_citations` kept for agents that want the parts.
- **Where:** `src/relatepack/mcp_server.py`; `mcp_config.example.json`.
- **Checks:** a tool call on the fixture returns a valid result.
- **Needs:** W1.

### W8. Domain rules into the profile (method change; open)

- **Delivers:** the profile names the time property per label, the cause and fix relationship
  types, the change relationship (`MODIFIED`), the policy label and the supersession rule. The
  verifier and time-order code read them; the D1 profile holds today's values.
- **Where:** `profiles/intent.yaml` or a new `profiles/schema.yaml`; `time_order.py`, `verifier.py`,
  `intent.py`.
- **Checks:** every existing test passes unchanged; frozen D2 results rescore identically; a small
  second fixture with different label and property names works with its own profile.
- **Needs:** nothing, but it changes the method: it needs a DECISIONS entry and must be settled
  before the D1 method freeze.

### W9. Profile guide (open)

- **Delivers:** "Use it on your own graph" in the README, and a short guide: install, point `--store`
  at a vault or `.rl`, what the generic profile does, how to write a profile, one worked example.
- **Where:** `docs/PROFILE_GUIDE.md`; README section.
- **Needs:** W8 for the full list of profile fields.

### Retry hook (built; policy open)

- **Delivers:** a parameter on `ask` (`retry=0` by default) and the point in the flow where a
  corrective retry would run. Policy, prompt wording and limits are the team's decision; as a
  benchmark arm it is reported beside the single-pass arm.
- **Needs:** W1.

### W10. Importers (open)

- **Delivers:** a way to fill a graph from systems of record instead of hand-written notes (section
  6): first Git history and pull requests, each source mapped to labels and links by a profile, and
  written as Relate notes or loaded into a store, so everything above works unchanged.
- **Where:** to decide; Relate's git-to-graph extension is the first thing to try.
- **Checks:** an import of a small public repository gives a store that `ask` answers from, and a
  rerun gives the same content hash.
- **Needs:** W8 (profile fields for the imported schema). Scope and sources are the team's decision.

## 10. Dependency order

| Item | Needs |
| --- | --- |
| W1 `ask` and the result | none |
| W4 OpenAI-compatible client | none |
| W8 domain rules into the profile | none (method change) |
| W2 status and sections | W1 |
| W7 MCP `ask` | W1 |
| Retry hook | W1 |
| W3 no-answer and clarification | W2 |
| W5 `ask` command | W1, W2 |
| W6 `serve` | W1, W2, W4 |
| W9 profile guide | W8 |
| W10 importers | W8 |

## 11. Benchmark safety

- `ask`, `serve` and MCP `ask` call the same compile, answer and verify functions the benchmark
  uses; they add nothing to the prompt and change no defaults.
- W8 is the only method change. It must rescore frozen D2 results identically, and it is settled
  before any D1 method freeze.
- The retry hook is off by default; a retry run is a separate, labelled arm.
- Nothing here reads `data/traps/`.

## 12. Tests

Few and meaningful, in line with CONTRIBUTING's rules on a lean suite: about one test per
behaviour listed under "Checks" above, all on the seed fixture or tiny in-memory graphs, none
needing a model or network (fake servers stand in).

## 13. Not in this plan

- Open-ended agent loops where the model queries the graph by itself: unreliable with small models
  and not repeatable.
- Open WebUI Pipelines: the proxy covers every chat app. An Open WebUI filter is a possible thin
  wrapper over `POST /ask` if the team wants it; check whether its `outlet` edits change what the
  user sees in a streamed reply before relying on it to remove sentences.
- Publishing to PyPI, HTTP frameworks, a warm multi-store service: the team decides.
- Domain-specific workflows (incident investigation, change impact) as fixed templates: the
  general result covers them; a profile may add intents such as `impact` and `extras` sections.

## Found while testing

Checked end to end with the real `qwen2.5:3b` on Ollama 0.40.21 (CPU, in WSL): `ask` through Ollama's API and
through the OpenAI-compatible API, the retry, D1 with hybrid search, `relatepack serve` with the model as
upstream (chat, streaming, a title request passed through), and the MCP server under a real stdio client.

- With the free-text prompt, the 3B model copied the prompt's fact lines (`Incident:INC-88 --RESOLVED_BY-->
  PR:pr-415`), so graph syntax reached people, as D-063 had found. `ask` now uses arm G's constrained
  output by default (JSON sentences that may cite only the prompt's references; a server that refuses the
  format is asked again without it), and any fact line that still gets through is reworded. After this,
  every fixture answer was a plain, checked sentence.
- Records found by hybrid search, not by name, may not be the ones meant: on D1, "What does
  checkoutservice depend on?" was answered with true but irrelevant facts. Such answers are now at most
  "Likely", with a note under Missing. How well search picks records is an engine question (D-050).
- The verifier misread "Since PR pr-415 resolved Incident INC-88, ..." as a claim from pr-415 to itself and
  removed it, while a negated hedge ("we cannot definitively state ...") passed, because negated sentences
  are not checked. Constrained output avoided it in later runs; the verifier behaviour itself is unchanged.
- A model that repeats a fact line can still produce an awkward sentence ("team-checkout owns
  team-checkout owns cartservice"); it contains no graph syntax and its claim is supported.

- On D1 without hybrid search, a question naming a record by one plain lower-case word, such as
  "Who owns cartservice?", finds no record: the compiler never takes one plain lower-case word as a
  name (D-034, made for D2 pages named like ordinary words). `ask` reports it as "Couldn't establish"
  with the reason under Missing. With Ollama and the search index, hybrid search finds it. Whether
  D-034 should depend on the store is an engine question for the team.

- In the chat page, "hi" was answered from three records search picked at random, and "Is
  checkoutservice-v2 down?" (no such record) was answered with facts about cartservice-v2, labelled
  "Likely". Search always finds something. Now, when no record search found shares a word with the
  question, `ask` asks the person to name one; a name written like a record's that is not one, but
  starts like some that are, gets "I couldn't find checkoutservice-v2. Did you mean one of these?";
  and sentences about unrelated records search guessed are left out. Kind words are dropped from ids
  with no separate name ("checkoutservice", not "Service checkoutservice").

## Audit (11 Dec)

An outside audit of the whole repository found these; each was checked against the code.

- Fixed (D-068): an uncited wrong claim passed as "Likely". Only SUPPORTED model sentences are kept now.
- Fixed: `serve` answered `{"messages": null}` with an error 500, and a negative `Content-Length` left the
  request waiting forever. Both are now refused with 400; bodies over 1 MB are refused too.
- Fixed: `ask` and `serve` embedded every question for hybrid search, even when the record was named
  exactly. On a laptop that keeps one model loaded, that swapped the answer model out each time. The
  question is now embedded only when search is used.
- Fixed: two MCP questions arriving together could open the store twice. One lock guards it.
- Fixed: a record name containing another record's id was rewritten a second time. Ids become names in
  one pass now.
- Engine, for the team (method changes, so not made here):
  - Two links of the same type between the same records, one expired and one valid, are both blocked
    in Relate's shortest-path query, so a valid path can be missed. D1 has no such pair, and D2's five
    parallel links carry no dates, so no benchmark result is affected. Other stores could be.
  - With three named records in a "why" question, prevention points take the cause as the first
    record by id, which may not be the change. The fix needs a general rule, not "prefer a PR", so it
    belongs with W8. It can affect D1 only, so settle it before the D1 method freeze.
  - The verifier's check that a status code ("504s") is in the prompt looks at every record in the
    prompt, not only the cited ones. It is lenient on purpose; tightening it changes verdicts.
- Not changed: the benchmark writer reads its result file to check the last line on every row, and
  the compiler rebuilds the reference list on every question. Both cost little at this size.

## 14. Open questions for the team

1. Is the general result in section 7 the right shape, and are the four statuses enough?
2. Retry: enable it, and on what conditions?
3. Should W8 go ahead, given it touches the method?
4. Chat proxy default: wait-then-send, or stream-and-flag?
5. Which interface leads in the README and the demo: chat app, `ask` command or MCP?
6. Where should the knowledge come from for real use: which importers (W10), and do
   model-proposed links have any place?

7. The three engine findings from the audit: fix them, and when?
