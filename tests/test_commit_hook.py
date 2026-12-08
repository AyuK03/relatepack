import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "commit-msg"
SCISSORS = "# ------------------------ >8 ------------------------\n"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")


def run(tmp_path, message):
    path = tmp_path / "COMMIT_EDITMSG"
    path.write_text(message, encoding="utf-8")
    return subprocess.run(["sh", str(HOOK), str(path)], check=False, capture_output=True, text=True)


@pytest.mark.parametrize(
    "line",
    [
        "Co-Authored-By: Claude Opus <noreply@anthropic.com>",
        "co-authored-by: Someone <a@example.com>",
        "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
        "Generated with Claude Code",
        "Claude-Session: https://claude.ai/code/x",
    ],
)
def test_attribution_lines_are_rejected(tmp_path, line):
    result = run(tmp_path, f"feat: add a thing\n\n{line}\n")
    assert result.returncode == 1
    assert line in result.stderr


@pytest.mark.parametrize(
    "message",
    [
        "feat: add a thing\n\nWith a body.\n",
        "docs: results table is generated with a script\n",
        "docs: reject Co-Authored-By lines in commit messages\n",
        "fix: a thing\n# Co-Authored-By: a comment that git removes\n",
        f"fix: a thing\n{SCISSORS}+Co-Authored-By: part of the diff\n",
    ],
)
def test_ordinary_messages_are_accepted(tmp_path, message):
    assert run(tmp_path, message).returncode == 0


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_the_hook_is_executable():
    assert os.access(HOOK, os.X_OK)
