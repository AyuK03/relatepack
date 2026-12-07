# RelatePack

Compile small, cited, verifiable prompts from a local Relate graph, so 3B-8B local models answer multi-hop questions from about 500 tokens instead of about 5,000.

RelatePack is an independent project built on Relate by Neo4j. It is not affiliated with or endorsed by Neo4j.

**Status:** work in progress for the Relate by Neo4j Hackathon.

## Use case

TODO

## How it uses Relate

- **Mode:** single file (`data/eng_vault.rl`)
- **Why this mode:** TODO
- **What the graph models:** TODO

## Setup and run

Requirements: Python 3.11 and [uv](https://docs.astral.sh/uv/).

Install the Relate CLI:

```bash
curl -sSfL https://relatedb.ai/install.sh | bash
```

Install Python dependencies:

```bash
uv sync
```

Run: TODO

## Where the data lives

TODO

## Results

TODO: generated from `eval/results`, never typed by hand.
