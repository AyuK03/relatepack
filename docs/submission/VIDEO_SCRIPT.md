# RelatePack demo video: script and shot list (1 minute 45 seconds)

Every number on screen is copied
from `README.md`, which is generated from `eval/results/`. Re-check them against the README before recording.

Setup before recording: a terminal at 16 to 18 pt, dark background, the repo at `~/code/relatepack`,
Ollama running (`OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve`), and the README
open in a browser at the Results section.

| # | Time | Shot | What is on screen | Voice-over (read at a calm pace) |
| --- | --- | --- | --- | --- |
| 1 | 0:00–0:12 | Title card | "RelatePack: a small local model answers from a Relate graph, shows the path it used, and every sentence is checked." | "Small models on a laptop are private and cheap, but you cannot tell which of their sentences are true. RelatePack fixes the second part." |
| 2 | 0:12–0:35 | Terminal | `uv run relatepack demo` scrolls: the compiled prompt with its hash, the answer, four SUPPORTED lines, "Grounding score 1.00". | "One command. Relate, embedded in the process, finds the chain of facts behind the question and packs it into a short prompt with a hash. The model answers from it. Then every sentence is checked against the graph, with no second model." |
| 3 | 0:35–0:55 | Terminal | Edit `answer.txt` to add `PR pr-415 [N395] caused INC-88 [N695].`, then `uv run relatepack verify --answer answer.txt --compilation compilation.json`: the new line is not SUPPORTED, with its reason. | "Say something the graph does not support, and the checker says so, sentence by sentence, with the reason. A gate can drop those sentences before anyone reads them." |
| 4 | 0:55–1:10 | Browser | `docs/graph-d1.md` rendered on GitHub, then `data/eng_vault.rl` in the file list. | "The data lives in Relate: a folder of markdown notes, cloned into one committed file that anyone can open read-only. The same code runs on Relate's own documentation graph, about 4,300 nodes." |
| 5 | 1:10–1:35 | Browser | README Results: the D2 tables (3B and 7B) and the generated sentence beside each. Point at accuracy, then prompt size. | "We measured it honestly. On documentation questions, Relate's own hybrid search answers more: 20 of 32, against 8 for RelatePack. RelatePack's prompts are about a quarter of the size, and every answer comes with its path and its check. On the 7B model it is the same story: 20 against 6, at a quarter of the size, first token about five times sooner. Both numbers sit side by side, from committed results." |
| 6 | 1:35–1:45 | Terminal | `uv run relatepack doctor` (all pass), then the GitHub URL. | "Clone it, run three commands, no key needed. RelatePack is an independent project built on Relate by Neo4j." |

Notes for recording:

- Shot 5 is the honest core of the story. Do not cut it, and do not show the accuracy number without
  the prompt size next to it.
- The 7B numbers in shot 5 come from the README's 7B table (method commit `913b9a8`, D-065).
- Do not claim results for prevention points: they are built (shown by `compile`) but not yet benchmarked.
- Keep the independence line in shot 6.
