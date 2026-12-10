"""requirements.txt, for pip users, is generated from uv.lock and must match it."""

import shutil
import subprocess

import pytest

from relatepack.datasets import ROOT

COMMAND = [
    "uv",
    "export",
    "--format",
    "requirements-txt",
    "--no-hashes",
    "--no-dev",
    "--no-emit-project",
    "--frozen",
    "--quiet",
]


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
def test_requirements_match_the_lock_file():
    out = subprocess.run(COMMAND, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    body = lambda text: [line for line in text.splitlines() if not line.startswith("#")]
    assert body(out) == body((ROOT / "requirements.txt").read_text()), (
        "requirements.txt is stale: uv export --format requirements-txt --no-hashes --no-dev "
        "--no-emit-project -o requirements.txt"
    )
