"""The benchmark datasets: where each store, question file and baseline index lives."""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Frozen question files and their SHA-256 (P7.2). An arm runs only on a file listed here, and
# tests/test_frozen_questions.py fails if a listed file changes. Each entry has a DECISIONS entry.
FROZEN = {
    "eval/questions/d2.jsonl": "adeabdcfefe0044c948e32d0f863b95361c74b858db135f5dc4d3f80e16b4ce3",  # D-043
}


@dataclass(frozen=True)
class Dataset:
    name: str
    store: Path  # the Relate store RelatePack compiles from
    questions: Path
    full_context: bool  # arm E: every note fits a small model's window (D1 only)

    @property
    def chunk_store(self) -> Path:
        """The baselines' own Relate store: one :Chunk per node, with vector and full-text indexes.
        Built by `python -m relatepack.baselines index`, never committed."""
        return ROOT / "data" / f"{self.name.lower()}_chunks.rl"


DATASETS = {
    "D1": Dataset("D1", ROOT / "data" / "eng_vault.rl", ROOT / "eval/questions/d1.jsonl", True),
    "D2": Dataset("D2", ROOT / "data" / "d2_docs.rl", ROOT / "eval/questions/d2.jsonl", False),
    "D3": Dataset("D3", ROOT / "data" / "d3_ideas.rl", ROOT / "eval/questions/d3.jsonl", False),
}
