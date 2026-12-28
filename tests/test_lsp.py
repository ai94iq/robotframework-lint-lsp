"""LSP server: raw stdio JSON-RPC roundtrip plus token controls."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

from robotframework_lint.lsp import RflintServer, Settings, lint_text, outside_root

SAMPLES = Path(__file__).parent / "samples"
NOISY = "*** Test Cases ***\n" + "".join(
    f"test {i}\n    log  x    \n    Sleep    1s\n" for i in range(40)
)


def _frame(payload: dict) -> bytes:
    body = json.dumps(payload).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


def _read_messages(stream, until_method: str) -> dict:
    while True:
        length = 0
        while (line := stream.readline().strip()):
            if line.lower().startswith(b"content-length"):
                length = int(line.split(b":")[1])
        message = json.loads(stream.read(length))
        if message.get("method") == until_method:
            return message


def test_stdio_roundtrip_publishes_capped_diagnostics():
    uri = (SAMPLES / "arg_names_deprecated.robot").resolve().as_uri()
    text = (SAMPLES / "arg_names_deprecated.robot").read_text(encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "robotframework_lint.lsp"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        proc.stdin.write(_frame({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "processId": None, "rootUri": None, "capabilities": {},
            "initializationOptions": {"maxDiagnostics": 2, "minSeverity": "info"}}}))
        proc.stdin.write(_frame({"jsonrpc": "2.0", "method": "initialized", "params": {}}))
        proc.stdin.write(_frame({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": uri, "languageId": "robotframework", "version": 1, "text": text}}}))
        proc.stdin.flush()
        published = _read_messages(proc.stdout, "textDocument/publishDiagnostics")
    finally:
        proc.kill()
    diagnostics = published["params"]["diagnostics"]
    assert len(diagnostics) == 3, diagnostics  # two findings plus the overflow marker
    for diag in diagnostics:
        assert set(diag) <= {"range", "message", "severity", "code", "source"}
        assert diag["message"].startswith(diag["code"] + " ")


def test_our_rule_reported_with_line():
    text = (SAMPLES / "arg_names_deprecated.robot").read_text(encoding="utf-8")
    found = lint_text(text, Settings(max_diagnostics=100, min_severity="info", select=["RFL006"], group=False))
    assert {d.range.start.line for d in found} == {6, 7, 8, 9}
    assert all(d.code == "RFL006" and len(d.message) <= 120 for d in found)


def test_default_cap_fits_ten_shown():
    """Claude Code shows the first 10 diagnostics of a file, so 9 findings leave room for the overflow line."""
    found = lint_text(NOISY, Settings(min_severity="info", group=False))
    total = len(lint_text(NOISY, Settings(max_diagnostics=1000, min_severity="info", group=False)))
    assert len(found) == 10
    assert found[-1].code == "overflow"
    assert found[-1].message == f"overflow {total - 9} more findings not shown (maxDiagnostics 9)"


def test_no_marker_under_cap():
    found = lint_text(NOISY, Settings(max_diagnostics=1000, min_severity="info", group=False))
    assert all(d.code != "overflow" for d in found)


def test_severity_floor_filters():
    info = lint_text(NOISY, Settings(max_diagnostics=1000, min_severity="info", group=False))
    errors = lint_text(NOISY, Settings(max_diagnostics=1000, min_severity="error"))
    assert len(errors) < len(info)
    assert all(d.severity == 1 for d in errors)


def test_dedup_identical_findings():
    found = lint_text(NOISY, Settings(max_diagnostics=1000, min_severity="info", group=False))
    keys = [(d.range.start.line, d.code, d.message) for d in found]
    assert len(keys) == len(set(keys))


def test_settings_from_options_defaults_and_overrides():
    assert Settings.from_options(None) == Settings()
    s = Settings.from_options({"maxDiagnostics": 5, "minSeverity": "ERROR", "ignore": ["DOC01"]})
    assert (s.max_diagnostics, s.min_severity, s.ignore) == (5, "error", ["DOC01"])
    assert Settings.from_options({"maxDiagnostics": -1, "minSeverity": "bogus"}) == Settings()


def _recorder(calls: list[str]):
    async def publish(uri: str) -> None:
        calls.append(uri)
    return publish


def test_two_quick_changes_publish_once(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "DEBOUNCE_SECONDS", 0.05)
    calls: list[str] = []
    ls = SimpleNamespace(pending={}, publish=_recorder(calls))
    params = SimpleNamespace(text_document=SimpleNamespace(uri="file:///x.robot"))

    async def scenario() -> None:
        await lsp.on_change(ls, params)
        await lsp.on_change(ls, params)
        await asyncio.sleep(0.2)

    asyncio.run(scenario())
    assert calls == ["file:///x.robot"]


def test_rules_load_once_with_pyproject_and_entry_point(monkeypatch):
    from importlib.metadata import entry_points

    from robotframework_lint.lsp import _run_robocop

    assert any(ep.name == "robotframework_lint" for ep in entry_points(group="robocop.plugins"))
    monkeypatch.chdir(Path(__file__).parent.parent)  # pyproject custom_rules applies here
    text = (SAMPLES / "arg_names_deprecated.robot").read_text(encoding="utf-8")
    raw = _run_robocop(text, ".robot", Settings(min_severity="info", select=["RFL006"]))
    on_line = [d for d in raw if d.range.start.line - 1 == 6]
    assert len(on_line) == 1, [(d.rule.rule_id, d.message) for d in on_line]


NON_ASCII = "*** Test Cases ***\nT\n    Log    ä😀    \n"


def _trailing_space_start(encoding: str) -> int:
    """Open NON_ASCII under one position encoding; return SPC01's start column."""
    proc = subprocess.Popen([sys.executable, "-m", "robotframework_lint.lsp"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        proc.stdin.write(_frame({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "processId": None, "rootUri": None, "capabilities": {"general": {"positionEncodings": [encoding]}},
            "initializationOptions": {"minSeverity": "info"}}}))
        proc.stdin.write(_frame({"jsonrpc": "2.0", "method": "initialized", "params": {}}))
        proc.stdin.write(_frame({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": "file:///x.robot", "languageId": "robotframework", "version": 1,
                             "text": NON_ASCII}}}))
        proc.stdin.flush()
        published = _read_messages(proc.stdout, "textDocument/publishDiagnostics")
    finally:
        proc.kill()
    (spc,) = [d for d in published["params"]["diagnostics"] if d["code"] == "SPC01"]
    return spc["range"]["start"]["character"]


def test_diagnostic_columns_utf16():
    # "    Log    ä😀" is 13 code points; the emoji is 2 utf-16 units
    assert _trailing_space_start("utf-16") == 14


def test_diagnostic_columns_utf8():
    # same prefix is 17 utf-8 bytes (ä 2, emoji 4)
    assert _trailing_space_start("utf-8") == 17


def test_deprecations_pass_warning_floor():
    # DEPR rules are Info in robocop, but agents left them unfixed when hidden
    text = ("*** Settings ***\nLibrary    String\nLibrary    Collections\n\n\n*** Test Cases ***\nT\n"
            "    Set Test Variable    ${x}    1\n    ${items}    Create List    a\n")
    found = {d.code: d.severity for d in lint_text(text, Settings())}
    assert found.get("DEPR05") == 2 and found.get("DEPR06") == 2, found
    assert "IMP02" not in found  # Info import order stays hidden
    assert "IMP02" in {d.code for d in lint_text(text, Settings(min_severity="info"))}


def test_deprecation_message_has_fix_command():
    text = "*** Test Cases ***\nT\n    Set Test Variable    ${x}    1\n"
    (depr,) = [d for d in lint_text(text, Settings()) if d.code == "DEPR05"]
    assert depr.message == ("DEPR05 Set Test Variable used instead of VAR; "
                            "fix all: robocop format --select ReplaceWithVAR <file>")


def test_same_rule_grouped_into_one_diagnostic():
    text = ("*** Test Cases ***\nT\n    Set Test Variable    ${x}    1\n    Log    x\n"
            "    Set Test Variable    ${y}    2\n    Set Suite Variable    ${z}    3\n")
    depr = [d for d in lint_text(text, Settings(group=True)) if d.code == "DEPR05"]
    assert len(depr) == 1, depr
    assert depr[0].range.start.line == 2
    assert depr[0].message.startswith("DEPR05 x3 (lines 3,5,6) ")
    assert depr[0].message.endswith("fix all: robocop format --select ReplaceWithVAR <file>")
    assert len(depr[0].message) <= 120


def test_fixable_info_rule_promoted_with_command():
    text = "*** Keywords ***\nK\n    [Return]    1\n"
    (depr,) = [d for d in lint_text(text, Settings()) if d.code == "DEPR11"]
    assert depr.severity == 2
    assert depr.message.endswith("; fix all: robocop check --fix --select DEPR11 <file>")


def test_grouping_off_by_default():
    # v4 A/B: grouped DEPR05/06 left more findings than one diagnostic per line
    text = ("*** Test Cases ***\nT\n    Set Test Variable    ${x}    1\n"
            "    Set Test Variable    ${y}    2\n")
    assert [d.range.start.line for d in lint_text(text, Settings()) if d.code == "DEPR05"] == [2, 3]
    assert Settings.from_options({}).group is False
    assert Settings.from_options({"groupFindings": True}).group is True


def test_mixed_assignment_style_names_fix_command():
    # MISC04 was the largest leftover in A/B runs; agents saw it but did not fix it by hand
    text = "*** Test Cases ***\nT\n    ${a}=    Set Variable    1\n    ${b}    Set Variable    2\n    Log    ${a}${b}\n"
    (misc,) = [d for d in lint_text(text, Settings()) if d.code == "MISC04"]
    assert misc.message.endswith("; fix all: robocop check --fix --select MISC04 <file>")


def test_inline_if_info_promoted_with_command():
    text = "*** Test Cases ***\nT\n    IF    $x\n        Log    a\n    END\n"
    (misc,) = [d for d in lint_text(text, Settings()) if d.code == "MISC09"]
    assert misc.severity == 2
    assert misc.message.endswith("; fix all: robocop check --fix --select MISC09 <file>")


def test_info_rule_without_command_not_promoted():
    text = "*** Settings ***\nLibrary    String\nLibrary    Collections\n"
    assert "IMP02" not in {d.code for d in lint_text(text, Settings())}


def test_close_cancels_pending_publish(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "DEBOUNCE_SECONDS", 0.05)
    calls: list[str] = []
    ls = SimpleNamespace(pending={}, robotcode={}, index=lsp.WorkspaceIndex(), publish=_recorder(calls),
                         text_document_publish_diagnostics=lambda p: None)
    params = SimpleNamespace(text_document=SimpleNamespace(uri="file:///x.robot"))

    async def scenario() -> None:
        await lsp.on_change(ls, params)
        lsp.on_close(ls, params)
        await asyncio.sleep(0.2)

    asyncio.run(scenario())
    assert calls == []


def _close(uri: str, buffer: str):
    """Index an open buffer, close it, return the index."""
    from types import SimpleNamespace

    from robotframework_lint import lsp

    ls = SimpleNamespace(pending={}, robotcode={}, index=lsp.WorkspaceIndex(),
                         text_document_publish_diagnostics=lambda p: None)
    ls.index.update(uri, buffer)
    lsp.on_close(ls, SimpleNamespace(text_document=SimpleNamespace(uri=uri)))
    return ls.index


def test_close_drops_untitled_buffer():
    index = _close("untitled:x.robot", "*** Keywords ***\nBuffer Keyword\n    No Operation\n")
    assert index.find("Buffer Keyword") == []


def test_close_reverts_to_saved_file(tmp_path):
    path = tmp_path / "k.resource"
    path.write_text("*** Keywords ***\nDisk Keyword\n    No Operation\n")
    index = _close(path.as_uri(), "*** Keywords ***\nBuffer Keyword\n    No Operation\n")
    assert index.find("Buffer Keyword") == [], "unsaved text must leave the index"
    assert [f.name for f in index.find("Disk Keyword")] == ["Disk Keyword"], "saved text must come back"


def test_parent_config_cannot_steer_lint(tmp_path, monkeypatch):
    import tempfile

    (tmp_path / "pyproject.toml").write_text('[tool.robocop.lint]\nignore = ["*"]\n')
    (tmp_path / "t").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "t"))
    assert lint_text(NOISY, Settings())


def test_huge_buffer_is_reported_not_clean(monkeypatch):
    from types import SimpleNamespace

    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "MAX_LINT_BYTES", 10)
    sent = []
    doc = SimpleNamespace(source=NOISY, version=1, lines=NOISY.splitlines(True))
    ls = SimpleNamespace(workspace=SimpleNamespace(get_text_document=lambda u: doc), settings=Settings(),
                         index=SimpleNamespace(update=lambda *a: None), window_log_message=lambda p: None,
                         text_document_publish_diagnostics=sent.append)
    asyncio.run(lsp.RflintServer.publish(ls, "file:///x.robot"))
    (diag,) = sent[0].diagnostics
    assert diag.code == "lint-error" and "not linted" in diag.message


def test_server_info_version_matches_package():
    from importlib.metadata import version
    from robotframework_lint.lsp import RflintServer
    assert RflintServer().version == version("robotframework-lint-lsp")


def test_var10_message_keeps_both_names():
    text = ("*** Variables ***\n${CONTRACT_IDENTIFIER_FOR_UPDATE}    C-1\n\n\n*** Test Cases ***\nT\n"
            "    ${contract identifier for update}=    Set Variable    x\n"
            "    Log    ${CONTRACT_IDENTIFIER_FOR_UPDATE}\n")
    (var10,) = [d for d in lint_text(text, Settings(select=["VAR10"])) if d.code == "VAR10"]
    assert var10.message == ("VAR10 ${CONTRACT_IDENTIFIER_FOR_UPDATE} = ${contract identifier for update}"
                             " (first use): one variable, spell it one way")



def test_open_file_follows_project_select(tmp_path):
    from types import SimpleNamespace

    from pygls.workspace import PositionCodec

    from robotframework_lint import lsp

    (tmp_path / "robot.toml").write_text("")
    (tmp_path / "robocop.toml").write_text('[tool.robocop.lint]\nselect = ["VAR*"]\n')
    sent = []
    doc = SimpleNamespace(source=NOISY, version=1, lines=NOISY.splitlines(True))
    ls = SimpleNamespace(workspace=SimpleNamespace(get_text_document=lambda u: doc, position_codec=PositionCodec()),
                         settings=Settings(), index=lsp.WorkspaceIndex(), scanned=set(), scans=set(), robotcode={},
                         window_log_message=lambda p: None, text_document_publish_diagnostics=sent.append)
    ls.settings_for = lambda uri: lsp.RflintServer.settings_for(ls, uri)
    asyncio.run(lsp.RflintServer.publish(ls, (tmp_path / "s.robot").as_uri()))
    assert sent[0].diagnostics == []


class _CountingDoc:
    """A document that counts how often its source is split into lines."""

    def __init__(self, source: str) -> None:
        self.source, self.version, self.splits = source, 1, 0

    @property
    def lines(self) -> list[str]:
        self.splits += 1
        return self.source.splitlines(keepends=True)


def test_publish_splits_lines_once():
    """Splitting per finding made a 890 KB buffer spend seconds on column conversion."""
    doc = _CountingDoc(NOISY)
    diagnostics = _publish_doc(doc)
    assert len(diagnostics) > 2, "the sample needs several findings"
    assert doc.splits == 1, "the source must be split once per publish"


def _publish_one(source: str):
    from types import SimpleNamespace

    return _publish_doc(SimpleNamespace(source=source, version=1, lines=source.splitlines(keepends=True)))


def _publish_doc(doc, logged: list | None = None):
    from types import SimpleNamespace

    from pygls.workspace import PositionCodec

    from robotframework_lint import lsp

    sent = []
    ls = SimpleNamespace(workspace=SimpleNamespace(get_text_document=lambda u: doc, position_codec=PositionCodec()),
                         settings=Settings(), index=lsp.WorkspaceIndex(), scanned=set(), robotcode={},
                         settings_for=lambda uri: Settings(), window_log_message=(logged if logged is not None else []).append,
                         text_document_publish_diagnostics=sent.append)
    asyncio.run(lsp.RflintServer.publish(ls, "untitled:x.robot"))
    return sent[0].diagnostics


def test_lint_crash_is_reported_not_hidden(monkeypatch):
    from robotframework_lint import lsp

    def crash(*args, **kwargs):
        raise RuntimeError("parser blew up")

    monkeypatch.setattr(lsp, "lint_text", crash)
    (diag,) = _publish_one("x")
    assert diag.code == "lint-error" and "parser blew up" in diag.message


def test_crash_log_cut_to_limit(monkeypatch):
    from types import SimpleNamespace

    from robotframework_lint import lsp

    def crash(*args, **kwargs):
        raise RuntimeError("x" * 300)

    monkeypatch.setattr(lsp, "lint_text", crash)
    logged: list = []
    _publish_doc(SimpleNamespace(source="x", version=1, lines=["x"]), logged)
    assert len(logged[0].message) == 200


def test_huge_buffer_names_the_limit(monkeypatch):
    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "MAX_LINT_BYTES", 3_000_000)
    (diag,) = _publish_one("x" * 3_000_001)
    assert diag.message == "lint-error file over 3 MB not linted, findings unknown"


def test_suite_lints_as_suite(monkeypatch):
    from robotframework_lint import lsp

    suffixes: list[str] = []
    monkeypatch.setattr(lsp, "lint_text", lambda text, settings, suffix, changed: suffixes.append(suffix) or [])
    _publish_one(NOISY)
    assert suffixes == [".robot"]


def test_buffer_at_limit_is_linted(monkeypatch):
    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "MAX_LINT_BYTES", len(NOISY))
    codes = {d.code for d in _publish_one(NOISY)}
    assert codes and "lint-error" not in codes



def test_cached_robotcode_ranges_convert_once(monkeypatch):
    from types import SimpleNamespace

    from lsprotocol import types
    from pygls.workspace import PositionCodec

    from robotframework_lint import lsp

    monkeypatch.setattr(lsp, "lint_text", lambda *args, **kwargs: [])
    source = "    Log    \U0001F600    ${x}\n"
    cached = types.Diagnostic(range=types.Range(types.Position(0, 16), types.Position(0, 20)), message="m")
    sent = []
    doc = SimpleNamespace(source=source, version=1, lines=[source])
    ls = SimpleNamespace(workspace=SimpleNamespace(get_text_document=lambda u: doc, position_codec=PositionCodec()),
                         index=lsp.WorkspaceIndex(), scanned=set(), robotcode={"untitled:x.robot": [cached]},
                         settings_for=lambda uri: Settings(), text_document_publish_diagnostics=sent.append)
    asyncio.run(lsp.RflintServer.publish(ls, "untitled:x.robot"))
    asyncio.run(lsp.RflintServer.publish(ls, "untitled:x.robot"))
    assert [p.diagnostics[0].range.start.character for p in sent] == [17, 17]


def test_file_closed_during_robotcode_run_stays_clear(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from lsprotocol import types

    from robotframework_lint import lsp

    uri, open_docs, published = "file:///D:/x.robot", {"file:///D:/x.robot": object()}, []
    monkeypatch.setattr(lsp, "robotcode_analyze", lambda *args: open_docs.clear() or ["finding"])
    ls = SimpleNamespace(settings=SimpleNamespace(robotcode=["robotcode"]), root=Path("."), robotcode={},
                         workspace=SimpleNamespace(text_documents=open_docs), publish=published.append)
    params = types.DidSaveTextDocumentParams(text_document=types.TextDocumentIdentifier(uri=uri))
    asyncio.run(lsp.on_save(ls, params))
    assert published == [] and ls.robotcode == {}


def test_files_outside_the_root_are_not_linted(tmp_path):
    ls = RflintServer()
    ls.root = tmp_path / "work"
    assert outside_root(ls.root, (tmp_path / "other" / "a.robot").as_uri())
    assert not outside_root(ls.root, (tmp_path / "work" / "a.robot").as_uri())
    asyncio.run(ls.publish((tmp_path / "other" / "a.robot").as_uri()))
