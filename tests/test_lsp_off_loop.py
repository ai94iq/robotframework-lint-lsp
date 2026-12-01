"""Linting runs in a worker thread so the server keeps answering while robocop works."""

import asyncio
import time
from types import SimpleNamespace

from pygls.workspace import PositionCodec

from robotframework_lint import lsp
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
