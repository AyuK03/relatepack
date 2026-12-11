"""relatepack doctor: every check passes, warns or fails, and only a failure fails the command."""

from relatepack import doctor
from relatepack.cli import main

EXIT_CODE = [(doctor.WARN, 0), (doctor.FAIL, 2)]


def test_doctor_checks_report_and_exit_codes(monkeypatch, capsys, subtests):
    with subtests.test("checks and report"):
        monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:1")
        checks = {c.name: c for c in doctor.run()}
        assert checks["Python 3.11 or later"].status == doctor.PASS
        assert checks["relate-db 1.5.0"].status == doctor.PASS
        assert checks["D1 store"].status == doctor.PASS
        assert checks["Ollama"].status == doctor.WARN and "not running" in checks["Ollama"].detail
        monkeypatch.setenv("OLLAMA_HOST", "http://gpu-box:11434")
        assert "not this machine" in {c.name: c for c in doctor.run()}["Ollama"].detail
        text = doctor.report(
            [doctor.Check("a", doctor.PASS, ""), doctor.Check("b", doctor.WARN, "")]
        )
        assert text.endswith("1 passed, 1 warnings, 0 failed")

    for status, code in EXIT_CODE:
        with subtests.test("exit code", status=status):
            monkeypatch.setattr(
                doctor, "CHECKS", [lambda status=status: doctor.Check("x", status, "y")]
            )
            assert main(["doctor"]) == code
            assert f"{status}  x  y" in capsys.readouterr().out
