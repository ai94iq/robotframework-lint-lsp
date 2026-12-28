"""Hook edges: robocop failures and main guards."""

import io
import json
import subprocess
import sys

import pytest

from robotframework_lint import autofix
from robotframework_lint.autofix import fix_file

LEGACY = "*** Test Cases ***\nT\n    ${a}=    Set Variable    1\n    Log    ${a}\n"


def test_robocop_failure_leaves_file_alone(tmp_path, monkeypatch):
    real = subprocess.run
    monkeypatch.setattr(autofix.subprocess, "run", lambda cmd, **kw: real(
        [sys.executable, "-c", "import sys; sys.exit(1)"], **kw))
    path = tmp_path / "t.robot"
    path.write_text(LEGACY, encoding="utf-8")
    fix_file(path)
    assert path.read_text(encoding="utf-8") == LEGACY


@pytest.mark.parametrize("newer", ["!newer", "~newer"])
def test_newer_text_never_overwritten(tmp_path, monkeypatch, newer):
    path = tmp_path / "t.robot"
    path.write_text(LEGACY, encoding="utf-8")
    real = subprocess.run
    monkeypatch.setattr(autofix.subprocess, "run",
                        lambda *args, **kw: path.write_text(newer, encoding="utf-8") and real(*args, **kw))
    fix_file(path)
    assert path.read_text(encoding="utf-8") == newer


def _main(monkeypatch, tool_input, fix=None):
    calls = []
    monkeypatch.setattr(autofix, "fix_file", fix or (calls.append))
    monkeypatch.setattr(autofix.sys, "stdin", io.StringIO(json.dumps({"tool_input": tool_input})))
    return autofix.main(), calls


def test_hook_skips_other_file_types(tmp_path, monkeypatch):
    path = tmp_path / "t.py"
    path.write_text("x = 1\n", encoding="utf-8")
    assert _main(monkeypatch, {"file_path": str(path), "new_string": "x = 1\n"}) == (0, [])


def test_hook_swallows_robocop_timeout(tmp_path, monkeypatch):
    def slow(path):
        raise subprocess.TimeoutExpired("robocop", 50)

    path = tmp_path / "t.robot"
    path.write_text(LEGACY, encoding="utf-8")
    assert _main(monkeypatch, {"file_path": str(path)}, slow)[0] == 0


def test_fix_prints_nothing(tmp_path, capfd):
    path = tmp_path / "t.robot"
    path.write_text(LEGACY, encoding="utf-8")
    fix_file(path)
    assert capfd.readouterr() == ("", "")
