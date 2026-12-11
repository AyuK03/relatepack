# For judges: run RelatePack in five minutes

Everything below runs on a laptop with no keys and no network after the first install. Each step
shows the command to copy and what you should see. The commands are the same on macOS and Linux;
Windows differences are noted where they matter.

## 1. Install (about 1 minute)

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the right
Python for you.

```bash
git clone https://github.com/AyuK03/relatepack.git
cd relatepack
uv sync
```

On Windows, run the same commands in PowerShell. If Smart App Control blocks the Python that uv
downloads, run them in WSL instead.

## 2. Check the setup (a few seconds)

```bash
uv run relatepack doctor
```

You should see one line per check. Only `fail` lines matter for the quick start; a `warn` line names
something optional and the command that adds it:

```text
pass  Python 3.11 or later  3.11.x
pass  relate-db 1.5.0       1.5.0
warn  Relate CLI            not found; only needed to rebuild D1 from its vault
pass  D1 store              100 nodes, content matches MANIFEST.json
warn  D2 store              not built: uv run python -m relatepack.d2 build (about 2 s)
warn  Ollama                not running; needed only for model answers and the benchmark
warn  D2 baseline index     for the benchmark: uv run python -m relatepack.baselines index D2
```

## 3. Ask a question and check the answer (a few seconds)

The short way: one command gives one checked answer, with why, what is missing and the sources.

```bash
uv run relatepack ask "Which PR caused INC-88?"
```

The first line is the answer and the second its status. Here it is `[Likely]`: the graph links PR 412
to the incident through a config, but no record states the cause directly, and the "Missing" section
says so. "Did PR 415 fix INC-88?" is `[Confirmed]`; "Is session-cache-v2 down?" asks which record
you meant instead of guessing. `--json` prints the whole result.

To see each step, compile and check separately:

```bash
uv run relatepack compile "Which PR caused INC-88?" --store fixture --max-tokens 450 --answer answer.txt
uv run relatepack verify --answer answer.txt --compilation compilation.json
```

The first command finds the chain of facts in a small test graph, packs it into a prompt of at most
450 tokens with a hash, and writes a sample answer made from the graph (no model is needed). For a
"why" question it also prints the prevention points: the links whose removal would cut every route
from the cause to the incident, such as `pr-412 MODIFIED cfg-jwt-ttl`. The second command checks
every sentence of that answer against the facts in the prompt. You should see:

```text
SUPPORTED     PR pr-412 [N570] modified Config cfg-jwt-ttl [N950].
              pr-412 - cfg-jwt-ttl
SUPPORTED     Service svc-cache [N227] reads Config cfg-jwt-ttl [N950].
              svc-cache - cfg-jwt-ttl
SUPPORTED     Service svc-checkout [N851] depends on Service svc-cache [N227].
              svc-checkout - svc-cache
SUPPORTED     Incident INC-88 [N695] affected Service svc-checkout [N851].
              INC-88 - svc-checkout

Sentences: 4 SUPPORTED  (hash 94096ba396ae)
Grounding score: 1.00
```

Everything in this step is deterministic: the same question on the same graph gives the same prompt,
hash and output on every run and every machine. Try replacing `answer.txt` with something the graph
does not support, such as `PR pr-415 [N395] modified Config cfg-jwt-ttl [N950].`, and run the second
command again: it prints `CONTRADICTED`, because N395 is not in the prompt.

## 4. Try a real graph: Relate's own documentation (about 10 seconds)

```bash
uv run python -m relatepack.d2 build
uv run relatepack compile "Which flags does relate query have?" --store data/d2_docs.rl --answer answer.txt
```

The build loads the committed copy of Relate's documentation graph (about 4,300 nodes) into
`data/d2_docs.rl` in about 2 seconds. The compile prints a prompt of at most 450 tokens.

## 5. Look inside the store

The persistent store is the single file `data/eng_vault.rl` (D1, committed). Its source is the
folder of Markdown notes in `data/vault/`. Open it read-only from Python:

```bash
uv run python -c "import relate; db = relate.connect('data/eng_vault.rl', read_only=True); print(db.execute('MATCH (i:Incident)-[:AFFECTED]->(s:Service) RETURN i.id, s.id ORDER BY i.id LIMIT 5').fetchall())"
```

If you have the [Relate CLI](https://relatedb.ai), you can also run
`relate query -d data/eng_vault.rl --read-only "MATCH (n) RETURN labels(n), count(*)"`.

## 6. Use it from an AI assistant (MCP)

RelatePack is also an MCP server, so an assistant such as Claude Code, Cursor or VS Code can call
`ask` itself. Opening the cloned folder in one of them picks it up from `.mcp.json`,
`.cursor/mcp.json` or `.vscode/mcp.json`; then ask in chat "Which PR caused INC-88?". To try the
tools in a browser instead (needs Node.js):

```bash
npx @modelcontextprotocol/inspector uv run python -m relatepack.mcp_server
```

Without cloning, any MCP client can start it with
`uvx --from git+https://github.com/AyuK03/relatepack.git relatepack-mcp`; it then answers from the
small example graph that ships with the package.

## 7. Optional: answers from a local model

Install [Ollama](https://ollama.com), then:

```bash
ollama pull qwen2.5:3b
OLLAMA_HOST=http://localhost:11434 uv run relatepack ask "Which PR caused INC-88?"
```

The model writes the answer, and only the sentences the checks support are shown. RelatePack asks
the model for temperature 0 and a fixed seed, so runs stay close, but the wording can differ between
machines. On a laptop, start Ollama with `OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve`
to keep it cool. The benchmark itself is described in [eval/README.md](eval/README.md).

## If something goes wrong

- `relatepack: FileNotFoundError: store not found` means the path after `--store` does not exist;
  `fixture` needs no file.
- Exit code 2 means the command could not run; exit code 1 from `verify` means a sentence was not
  supported, which is the verifier doing its job.
