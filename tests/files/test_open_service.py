"""The code a refused open request is answered with."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

import pytest

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux_files.click_queue import ClickQueue
from punt_lux_files.open_refused import OpenRefusedError
from punt_lux_files.open_service import OpenService
from punt_lux_files.open_target import Arrival, OpenTarget


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path.resolve() / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    return folder


def test_files_permit_propagates_only_inside_the_queued_open(home: Path) -> None:
    page = home / "notes" / "page.md"
    page.parent.mkdir()
    page.write_text("notes")
    seen: list[str | None] = []

    async def opener(target: OpenTarget, origin: TerminalOrigin) -> Arrival:
        seen.append(OpenService.permit())
        return Arrival()

    async def ask() -> None:
        queue = ClickQueue()
        worker = asyncio.create_task(queue.serve())
        try:
            service = OpenService(queue, opener)
            await service.serve(
                "files", "open_scoped", {"path": str(page), "files_permit": "a" * 32}
            )
            await service.serve("files", "open", {"path": str(page)})
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker

    asyncio.run(ask())
    assert seen == ["a" * 32, None]


def _refusal(
    path: str, *, raised: OpenRefusedError | None = None
) -> RequestRefusedError:
    """Ask to open ``path``; ``raised`` is what showing it then refuses."""

    async def opener(target: OpenTarget, origin: TerminalOrigin) -> Arrival:
        assert raised is not None, f"{target.full} was not refused"
        raise raised

    async def ask() -> None:
        queue = ClickQueue()
        worker = asyncio.create_task(queue.serve())
        try:
            service = OpenService(queue, opener)
            await service.serve("files", "open", {"path": path})
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker

    with pytest.raises(RequestRefusedError) as refused:
        asyncio.run(ask())
    return refused.value


@pytest.mark.parametrize("asked", ["~/gone.py", "~/gone.py:12", "~/gone.py:12:5"])
def test_a_path_that_is_not_there_is_not_found(home: Path, asked: str) -> None:
    refusal = _refusal(asked)

    assert refusal.code == "not_found"
    assert refusal.reason == f"Not opened: {asked} does not exist."


def test_the_home_folder_is_rejected(home: Path) -> None:
    assert _refusal("~").code == "rejected"


def test_a_folder_with_no_readme_is_rejected(home: Path) -> None:
    (home / "music").mkdir()

    refusal = _refusal("~/music", raised=OpenRefusedError.no_readme())

    assert refusal.code == "rejected"
    assert refusal.reason == "Not opened: that folder has no README."
