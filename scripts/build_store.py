"""Build a Relate .rl store and its MANIFEST.json from a markdown vault (P1.2).

    uv run python scripts/build_store.py --vault data/vault --out data/eng_vault.rl

The code is in src/relatepack/vault.py, where the vault adapter uses it too.
"""

import sys

from relatepack.vault import build_store, check_nodes, content_sha256, main

__all__ = ["build_store", "check_nodes", "content_sha256", "main"]

if __name__ == "__main__":
    sys.exit(main())
