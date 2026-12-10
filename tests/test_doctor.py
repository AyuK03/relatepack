"""relatepack doctor: every check passes, warns or fails, and only a failure fails the command."""

import pytest

from relatepack import doctor
from relatepack.cli import main


def test_checks_and_report(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:1")  # nothing listens there
    checks = {c.name: c for c in doctor.run()}
    assert checks["Python 3.11 or later"].status == doctor.PASS
    assert checks["relate-db 1.5.0"].status == doctor.PASS
    assert checks["D1 store"].status == doctor.PASS
    assert checks["Ollama"].status == doctor.WARN and "not running" in checks["Ollama"].detail
    monkeypatch.setenv("OLLAMA_HOST", "http://gpu-box:11434")
    assert "not this machine" in {c.name: c for c in doctor.run()}["Ollama"].detail
    text = doctor.report([doctor.Check("a", doctor.PASS, ""), doctor.Check("b", doctor.WARN, "")])
    assert text.endswith("1 passed, 1 warnings, 0 failed")


@pytest.mark.parametrize(("status", "code"), [(doctor.WARN, 0), (doctor.FAIL, 2)])
def test_exit_code(monkeypatch, capsys, status, code):
    monkeypatch.setattr(doctor, "CHECKS", [lambda: doctor.Check("x", status, "y")])
    assert main(["doctor"]) == code
    assert f"{status}  x  y" in capsys.readouterr().out
