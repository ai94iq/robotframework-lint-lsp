"""Linting runs in a worker thread so the server keeps answering while robocop works."""

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest
from lsprotocol import types
from pygls.workspace import PositionCodec, Workspace

from robotframework_lint import lsp, lsp_navigation
from robotframework_lint.lsp import Settings

SOURCE = "*** Test Cases ***\nT\n    Log    x\n"


def _server(doc, sent):
    return SimpleNamespace(workspace=SimpleNamespace(get_text_document=lambda u: doc, position_codec=PositionCodec()),
                           index=lsp.WorkspaceIndex(), scanned=set(), robotcode={},
                           settings_for=lambda uri: Settings(), window_log_message=lambda p: None,
                           text_document_publish_diagnostics=sent.append)


def _slow_lint(*args, **kwargs):
    time.sleep(0.3)
    return []


def test_loop_keeps_running_while_linting(monkeypatch):
    monkeypatch.setattr(lsp, "lint_text", _slow_lint)
    doc = SimpleNamespace(source=SOURCE, version=1, lines=SOURCE.splitlines(True))
    sent: list = []
    ticks: list[int] = []

    async def ticker() -> None:
        for _ in range(20):
            ticks.append(1)
            await asyncio.sleep(0.01)

    async def scenario() -> None:
        await asyncio.gather(lsp.RflintServer.publish(_server(doc, sent), "untitled:x.robot"), ticker())

    asyncio.run(scenario())
    assert len(ticks) == 20 and len(sent) == 1


def test_edit_during_lint_drops_stale_result(monkeypatch):
    monkeypatch.setattr(lsp, "lint_text", _slow_lint)
    doc = SimpleNamespace(source=SOURCE, version=1, lines=SOURCE.splitlines(True))
    sent: list = []

    async def edit() -> None:
        await asyncio.sleep(0.1)
        doc.version = 2

    async def scenario() -> None:
        await asyncio.gather(lsp.RflintServer.publish(_server(doc, sent), "untitled:x.robot"), edit())

    asyncio.run(scenario())
    assert sent == []


def _gated_scan(monkeypatch) -> threading.Event:
    """The scan waits for the returned gate, so a test can look while it runs."""
    gate, real = threading.Event(), lsp_navigation._scan
    monkeypatch.setattr(lsp_navigation, "_scan", lambda index, root: gate.wait(5) and real(index, root))
    return gate


async def _finish(ls, gate: threading.Event) -> None:
    gate.set()
    await asyncio.wait(set(ls.scans))


def _project(root):
    (root / "robot.toml").write_text("")
    (root / "k.resource").write_text("*** Keywords ***\nDisk Keyword\n    No Operation\n")
    return root


def _started() -> lsp.RflintServer:
    """A server with the workspace pygls makes on initialize."""
    ls = lsp.RflintServer()
    ls.protocol._workspace = Workspace(None)
    return ls


def _initialize(ls, root) -> None:
    lsp.on_initialize(ls, types.InitializeParams(capabilities=types.ClientCapabilities(), root_uri=root.as_uri()))


def test_initialize_answers_before_scan(tmp_path, monkeypatch):
    gate, ls = _gated_scan(monkeypatch), _started()

    async def scenario() -> bool:
        _initialize(ls, _project(tmp_path))
        running = bool(ls.scans) and not ls.index.find("Disk Keyword")
        await _finish(ls, gate)
        return running

    assert asyncio.run(scenario()), "initialize must return while the scan runs"
    assert ls.index.find("Disk Keyword"), "the scan must still fill the index"


def test_open_buffer_wins_over_scan(tmp_path, monkeypatch):
    gate, ls = _gated_scan(monkeypatch), _started()
    uri = (_project(tmp_path) / "k.resource").as_uri()

    async def scenario() -> None:
        _initialize(ls, tmp_path)
        ls.index.update(uri, "*** Keywords ***\nBuffer Keyword\n    No Operation\n")
        await _finish(ls, gate)

    asyncio.run(scenario())
    assert ls.index.find("Buffer Keyword"), "the open buffer must stay indexed"
    assert not ls.index.find("Disk Keyword"), "the older disk text must not replace it"


SUITE_CALL = "*** Settings ***\nResource    k.resource\n\n*** Test Cases ***\nT\n    Disk Keyword\n"


async def _ask(ls, ask: str, uri: str):
    at = {"text_document": types.TextDocumentIdentifier(uri=uri), "position": types.Position(5, 6)}
    if ask == "definition":
        return await lsp_navigation.on_definition(ls, types.DefinitionParams(**at))
    if ask == "references":
        context = types.ReferenceContext(include_declaration=False)
        return await lsp_navigation.on_references(ls, types.ReferenceParams(**at, context=context))
    if ask == "hover":
        return await lsp_navigation.on_hover(ls, types.HoverParams(**at))
    return await lsp_navigation.on_workspace_symbol(ls, types.WorkspaceSymbolParams(query="disk keyword"))


@pytest.mark.parametrize("ask", ["definition", "references", "hover", "symbol"])
def test_navigation_waits_for_scan(tmp_path, monkeypatch, ask):
    gate, ls = _gated_scan(monkeypatch), _started()
    suite = _project(tmp_path) / "s.robot"
    suite.write_text(SUITE_CALL)

    async def scenario():
        _initialize(ls, tmp_path)
        asyncio.get_running_loop().call_later(0.05, gate.set)
        return await _ask(ls, ask, suite.as_uri())

    assert asyncio.run(scenario()), f"{ask} must answer from the finished scan"


def test_publish_scans_off_loop(tmp_path, monkeypatch):
    gate = _gated_scan(monkeypatch)
    monkeypatch.setattr(lsp, "lint_text", lambda *args, **kwargs: [])
    ls, sent = _started(), []
    ls.text_document_publish_diagnostics = sent.append
    uri = (_project(tmp_path) / "s.robot").as_uri()
    ls.workspace.put_text_document(types.TextDocumentItem(uri=uri, language_id="robotframework", version=1, text=SOURCE))

    async def scenario() -> bool:
        await ls.publish(uri)
        running = bool(ls.scans) and not ls.index.find("Disk Keyword")
        await _finish(ls, gate)
        return running

    assert asyncio.run(scenario()), "publish must not wait for the project scan"
    assert len(sent) == 1 and ls.index.find("Disk Keyword"), "publish must lint and the scan must finish"


def test_failed_scan_is_logged(tmp_path, monkeypatch):
    def broken(index, root):
        raise RuntimeError("disk gone " + "x" * 300)

    monkeypatch.setattr(lsp_navigation, "_scan", broken)
    ls, logged = _started(), []
    ls.window_log_message = logged.append

    async def scenario() -> None:
        _initialize(ls, _project(tmp_path))
        await asyncio.wait(set(ls.scans))

    asyncio.run(scenario())
    assert "disk gone" in logged[0].message, "the cause is logged"
    assert len(logged[0].message) == 200, "a long cause is cut to 200 characters"
