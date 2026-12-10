"""relatepack doctor: check that this machine can run everything in the README.

Each check passes, warns or fails. A warning names something optional (a model, a built store) and
how to get it; only a failure stops the quick start. Nothing here writes or downloads anything.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlparse

import relate

from relatepack.answer import DEFAULT_MODEL, ollama_host
from relatepack.datasets import DATASETS, ROOT
from relatepack.store import content_sha256, open_store

RELATE_DB = "1.5.0"
PASS, WARN, FAIL = "pass", "warn", "fail"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def _python() -> Check:
    ok = sys.version_info[:2] >= (3, 11)
    return Check("Python 3.11 or later", PASS if ok else FAIL, sys.version.split()[0])


def _relate_db() -> Check:
    try:
        found = version("relate-db")
    except PackageNotFoundError:
        return Check("relate-db", FAIL, "not installed: run uv sync")
    ok = found == RELATE_DB
    return Check(f"relate-db {RELATE_DB}", PASS if ok else FAIL, found)


def _relate_cli() -> Check:
    path = shutil.which("relate")
    if not path:
        return Check("Relate CLI", WARN, "not found; only needed to rebuild D1 from its vault")
    out = subprocess.run(
        [path, "--version"], capture_output=True, text=True, timeout=10, check=False
    )
    return Check("Relate CLI", PASS, (out.stdout or out.stderr).strip().splitlines()[0])


def _d1() -> Check:
    store = DATASETS["D1"].store
    manifest = json.loads((ROOT / "data" / "MANIFEST.json").read_text("utf-8"))
    if not store.exists():
        return Check("D1 store", FAIL, f"{store.relative_to(ROOT)} is missing")
    db = open_store(store)
    try:
        ok = content_sha256(db) == manifest["content_sha256"]
    finally:
        db.close()
    detail = f"{manifest['counts']['nodes']} nodes, content matches MANIFEST.json"
    return Check(
        "D1 store", PASS if ok else FAIL, detail if ok else "content differs from MANIFEST"
    )


def _d2() -> Check:
    store = DATASETS["D2"].store
    if store.exists():
        return Check("D2 store", PASS, f"{store.relative_to(ROOT)}")
    return Check("D2 store", WARN, "not built: uv run python -m relatepack.d2 build (about 2 s)")


def _ollama() -> list[Check]:
    host = ollama_host() or "http://localhost:11434"
    if urlparse(host).hostname not in ("localhost", "127.0.0.1", "::1"):
        return [Check("Ollama", WARN, f"{host} is not this machine; doctor only checks localhost")]
    try:
        with urllib.request.urlopen(f"{host}/api/tags", timeout=2) as response:
            models = {m["name"] for m in json.load(response)["models"]}
    except (OSError, ValueError, KeyError):
        return [
            Check("Ollama", WARN, "not running; needed only for model answers and the benchmark")
        ]
    checks = [Check("Ollama", PASS, host)]
    for model in dict.fromkeys(
        [os.environ.get("RELATEPACK_MODEL") or DEFAULT_MODEL, "nomic-embed-text:latest"]
    ):
        ok = model in models or f"{model}:latest" in models
        checks.append(
            Check(
                f"model {model}", PASS if ok else WARN, "pulled" if ok else f"ollama pull {model}"
            )
        )
    return checks


def _index() -> Check:
    path = DATASETS["D2"].chunk_store
    if path.exists():
        return Check("D2 baseline index", PASS, f"{path.relative_to(ROOT)}")
    return Check(
        "D2 baseline index",
        WARN,
        "for the benchmark: uv run python -m relatepack.baselines index D2",
    )


CHECKS: list[Callable[[], Check | list[Check]]] = [
    _python,
    _relate_db,
    _relate_cli,
    _d1,
    _d2,
    _ollama,
    _index,
]


def run() -> list[Check]:
    found: list[Check] = []
    for check in CHECKS:
        try:
            result = check()
        except (OSError, ValueError, KeyError, relate.Error, subprocess.SubprocessError) as error:
            # a broken check must not hide the others
            result = Check(check.__name__.strip("_"), FAIL, f"{type(error).__name__}: {error}")
        found += result if isinstance(result, list) else [result]
    return found


def report(checks: list[Check]) -> str:
    width = max(len(c.name) for c in checks)
    lines = [f"{c.status:<4}  {c.name:<{width}}  {c.detail}" for c in checks]
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    lines.append(f"\n{len(checks) - fails - warns} passed, {warns} warnings, {fails} failed")
    return "\n".join(lines)
