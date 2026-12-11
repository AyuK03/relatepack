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


ATTRIBUTION_LINES_ARE_REJECTED = [
    "Co-Authored-By: A Bot <bot@example.com>",
    "co-authored-by: Someone <a@example.com>",
    "🤖 Generated with [Some Tool](https://example.com/tool)",
    "Generated with Some Tool",
    "Tool-Session: https://example.com/session/x",
]


ORDINARY_MESSAGES_ARE_ACCEPTED = [
    "feat: add a thing\n\nWith a body.\n",
    "docs: results table is generated with a script\n",
    "docs: reject Co-Authored-By lines in commit messages\n",
    "fix: a thing\n# Co-Authored-By: a comment that git removes\n",
    f"fix: a thing\n{SCISSORS}+Co-Authored-By: part of the diff\n",
]


def test_commit_msg_hook(tmp_path, subtests):
    for line in ATTRIBUTION_LINES_ARE_REJECTED:
        with subtests.test("reject attribution", line=line):
            result = run(tmp_path, f"feat: add a thing\n\n{line}\n")
            assert result.returncode == 1
            assert line in result.stderr

    for message in ORDINARY_MESSAGES_ARE_ACCEPTED:
        with subtests.test("accept ordinary message", message=message):
            assert run(tmp_path, message).returncode == 0


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_the_hook_is_executable():
    assert os.access(HOOK, os.X_OK)
