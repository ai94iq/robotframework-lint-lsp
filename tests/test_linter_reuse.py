"""One robocop linter per rule selection, reused across lints without stale results."""

from robocop.runtime import resolver

from robotframework_lint.lsp import Settings, lint_text

SPACED = "*** Test Cases ***\nT\n    Log    x    \n"
CLEAN = "*** Test Cases ***\nT\n    Log    xxxxx\n"


def _codes(text: str, settings: Settings) -> set[str]:
    return {d.code for d in lint_text(text, settings)}


def test_second_lint_skips_rule_loading(monkeypatch):
    loads: list[int] = []
    original = resolver.RulesLoader.load_rules
    monkeypatch.setattr(resolver.RulesLoader, "load_rules", lambda self: loads.append(1) or original(self))
    settings = Settings(min_severity="info", ignore=["ONLY_IN_REUSE_TEST"])
    lint_text(SPACED, settings)
    lint_text(SPACED, settings)
    assert len(loads) == 1


def test_edited_buffer_gets_fresh_findings():
    settings = Settings(min_severity="info")
    assert "SPC01" in _codes(SPACED, settings)
    assert "SPC01" not in _codes(CLEAN, settings)
    assert "SPC01" in _codes(SPACED, settings)


def test_rule_selection_does_not_leak():
    assert _codes(SPACED, Settings(min_severity="info", select=["RFL006"])) == set()
    assert "SPC01" in _codes(SPACED, Settings(min_severity="info"))
    assert "SPC01" not in _codes(SPACED, Settings(min_severity="info", ignore=["SPC01"]))
