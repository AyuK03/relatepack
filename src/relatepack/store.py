"""Open existing Relate stores."""

from pathlib import Path

import relate


def open_store(path: str | Path, read_only: bool = True) -> relate.Connection:
    """Open an existing store. A writable open of a missing path would create an empty one."""
    if str(path) == ":memory:" or not Path(path).exists():
        raise FileNotFoundError(f"store not found: {path}")
    return relate.connect(str(path), read_only=read_only)
