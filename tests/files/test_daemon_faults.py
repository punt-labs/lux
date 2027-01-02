"""The daemon when something fails: one fault stays one fault."""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.operations.callbacks import CallbackOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.callbacks import RegisterCallbackRequest
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.menu_results import Ok
from punt_lux.wire.operations.render import RenderRequest
from punt_lux_files import BrowserState, CheckoutView, files_daemon
from punt_lux_files.files_hub import FilesHub, HubRefusedError
from punt_lux_files.open_service import OpenService
from punt_lux_files.remembered_view import RememberedView
from tests.files.rig import FilesRig, FilesRoom, daemon_in_this_process
from tests.live_luxd import running_luxd, until

if TYPE_CHECKING:
    from websockets.asyncio.client import ClientConnection

pytestmark = pytest.mark.integration


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch) -> Generator[FilesRig]:
    """Yield a Hub and an enabled repository; the test starts the daemon."""
    with (
        tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory,
        running_luxd() as port,
        FilesRoom.placed(),
    ):
        found = FilesRig(Path(directory), port)
        found.enable()
        monkeypatch.setenv("HOME", directory)
        monkeypatch.setattr(files_daemon, "_POLL_SECONDS", 0.1)
        yield found


def _said(caplog: pytest.LogCaptureFixture, words: str) -> int:
    return sum(
        record.levelno >= logging.WARNING and words in record.getMessage()
        for record in caplog.records
    )


def test_one_failing_checkout_does_not_stop_the_others(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    register = FilesHub.register
    refused: list[str] = []
    accepted: list[str] = []
    failing = [True]

    async def first_refused(hub: FilesHub, scene_id: str, label: str) -> None:
        refused.extend([label] if not refused else [])
        if failing[0] and label == refused[0]:
            raise HubRefusedError("rejected")
        await register(hub, scene_id, label)
        accepted.append(label)

    rig.enable_another("second")
    monkeypatch.setattr(FilesHub, "register", first_refused)
    with daemon_in_this_process():
        until(lambda: bool(set(accepted) - set(refused)))
        failing[0] = False
        until(lambda: refused[0] in accepted)


def test_a_refused_offer_to_open_paths_does_not_stop_the_menu(
    rig: FilesRig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def refuse(_hub: FilesHub) -> None:
        raise HubRefusedError("rejected")

    monkeypatch.setattr(FilesHub, "serve_open", refuse)
    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        time.sleep(0.5)

    assert _said(caplog, "Opening paths is not offered") == 1


def test_a_close_before_the_checkout_is_listed_is_saved(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_listing(_hub: FilesHub) -> frozenset[str]:
        raise HubRefusedError("rejected")

    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
    monkeypatch.setattr(FilesHub, "scenes", no_listing)
    rig.close_window()
    with daemon_in_this_process():
        until(lambda: '"open": false' in rig.saved())


def test_a_refused_show_keeps_the_old_page_and_says_so(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    show = FilesHub.show

    async def no_guide(
        hub: FilesHub, request: RenderRequest, origin: TerminalOrigin | None = None
    ) -> None:
        if "page:docs/user-guide.md" in str(request.elements):
            raise HubRefusedError("rejected")
        await show(hub, request, origin)

    monkeypatch.setattr(FilesHub, "show", no_guide)
    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))

        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")

        until(lambda: "could not be shown" in rig.words("refusal"))
        assert rig.shows("page:README.md")
        assert "user-guide" not in rig.saved()


def test_a_second_refusal_is_logged_once_and_ends_it(
    rig: FilesRig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    asked: list[str] = []

    async def refuse(
        _hub: FilesHub, request: RenderRequest, _origin: TerminalOrigin | None = None
    ) -> None:
        asked.append(str(request.scene_id))
        raise HubRefusedError("rejected")

    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        monkeypatch.setattr(FilesHub, "show", refuse)

        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")
        until(lambda: len(asked) >= 2)
        time.sleep(0.5)

    assert len(asked) == 2
    assert _said(caplog, "could not show") == 1


def test_a_listening_failure_is_logged_once(
    rig: FilesRig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tries: list[int] = []

    def broken(*_: object) -> None:
        tries.append(1)
        raise ValueError("bad answer")

    monkeypatch.setattr(FilesHub, "listener", broken)
    with daemon_in_this_process():
        until(lambda: len(tries) >= 4)

    assert _said(caplog, "Listening failed") == 1


def test_a_failing_save_is_logged_once_until_it_has_worked(
    rig: FilesRig, caplog: pytest.LogCaptureFixture
) -> None:
    home = rig.repo.parent / ".punt-labs/lux"
    state = home / "files.json"
    state.mkdir()
    memory = RememberedView(BrowserState(LuxHome(home)), rig.repo)

    memory.keep(CheckoutView(open_folders=frozenset({"a"})))
    memory.flush()
    memory.flush()
    first = _said(caplog, "not saved")
    state.rmdir()
    memory.flush()
    state.unlink()
    state.mkdir()
    memory.keep(CheckoutView(open_folders=frozenset({"b"})))

    assert (first, _said(caplog, "not saved")) == (1, 2)
    assert _said(caplog, "not read") <= 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_a_checkout_that_cannot_be_read_keeps_its_entry_and_frame(
    rig: FilesRig, caplog: pytest.LogCaptureFixture
) -> None:
    markers = rig.repo / ".punt-labs"
    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        markers.chmod(0)
        try:
            time.sleep(1)  # ten polls
            kept = (rig.has_entry(), rig.shows("page:README.md"))
        finally:
            markers.chmod(0o700)
        rig.disable()
        until(lambda: not rig.has_entry() and rig.scene() is None)

    warned = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    about = [line for line in warned if "PermissionError" in line]
    assert kept == (True, True)
    assert len(about) == 1, warned
    assert "demo-repo" not in "".join(warned)


def _refuse_to_show(monkeypatch: pytest.MonkeyPatch, words: str) -> None:
    """Make the Hub refuse any frame whose elements hold ``words``."""
    show = FilesHub.show

    async def refusing(
        hub: FilesHub, request: RenderRequest, origin: TerminalOrigin | None = None
    ) -> None:
        if words in str(request.elements):
            raise HubRefusedError("rejected")
        await show(hub, request, origin)

    monkeypatch.setattr(FilesHub, "show", refusing)


def _refused_open(path: Path) -> str:
    client = LuxClient.for_identity(
        ClientIdentity(kind="cli", name="the caller"),
        origin=TerminalOrigin(FilesRoom.session),
    )
    until(lambda: not _not_offered(client, path))
    told = asyncio.run(client.files.open(str(path)))
    assert isinstance(told, OpError), told
    return told.reason


def _not_offered(client: LuxClient, path: Path) -> bool:
    """Report whether no daemon opens paths yet; asking for a missing one tells."""
    told = asyncio.run(client.files.open(f"{path}.nowhere"))
    return isinstance(told, OpError) and told.code == "provider_unavailable"


def test_a_refused_open_keeps_the_page_the_window_had(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        _refuse_to_show(monkeypatch, "page:docs/user-guide.md")
        saved = rig.saved()

        reason = _refused_open(rig.repo / "docs/user-guide.md")

        assert "could not be shown" in reason
        until(lambda: "could not be shown" in rig.words("refusal"))
        assert rig.shows("page:README.md")
        assert "user-guide" not in rig.saved()
        assert '"opened"' not in rig.saved(), saved


def test_a_refused_open_of_a_new_folder_leaves_nothing(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    music = rig.repo.parent / "music"
    music.mkdir()
    (music / "a.txt").write_text("a")
    _refuse_to_show(monkeypatch, "page:a.txt")

    with daemon_in_this_process():
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        _refused_open(music / "a.txt")
        time.sleep(0.5)

        assert '"music"' not in rig.menus()
        assert rig.scene_of("music") is None
        assert str(music) not in rig.saved()


def _record_shows(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Record every show attempt and whether it carried a one-use permit."""
    show = FilesHub.show
    shows: list[bool] = []

    async def record(
        hub: FilesHub, request: RenderRequest, origin: TerminalOrigin | None = None
    ) -> None:
        shows.append(OpenService.permit() is not None)
        await show(hub, request, origin)

    monkeypatch.setattr(FilesHub, "show", record)
    return shows


@pytest.mark.parametrize("existing", [False, True], ids=["new", "held"])
def test_menu_refusal_after_a_confirmed_show_keeps_the_browser(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch, *, existing: bool
) -> None:
    root = rig.repo if existing else rig.repo.parent / "music"
    root.mkdir(exist_ok=True)
    page = root / "first.md"
    page.write_text("[Next](next.md)")
    (root / "next.md").write_text("# Next")
    blocked = threading.Event()
    recovered = threading.Event()
    refused = threading.Event()
    register = CallbackOperations.register_callback

    def expire_registration(
        ops: CallbackOperations,
        request: RegisterCallbackRequest | OpError,
        *,
        scope: Scope,
    ) -> Ok | OpError:
        if isinstance(request, OpError) or request.callback.label != root.name:
            return register(ops, request, scope=scope)
        if blocked.is_set():
            # Let the real Hub reject the callback with a missing listener credential.
            result = register(ops, request, scope=scope.from_provider(""))
            if isinstance(result, OpError):
                refused.set()
            return result
        result = register(ops, request, scope=scope)
        if refused.is_set() and isinstance(result, Ok):
            recovered.set()
        return result

    with daemon_in_this_process():
        rig.wait_for_entry()
        if existing:
            rig.choose_entry()
            until(lambda: rig.shows("page:README.md"))
        monkeypatch.setattr(
            CallbackOperations, "register_callback", expire_registration
        )
        shows = _record_shows(monkeypatch)
        blocked.set()
        result = asyncio.run(rig.person().files.open(str(page)))
        assert refused.is_set()
        assert rig.shows("page:first.md")
        assert "first.md" in rig.saved()
        assert not isinstance(result, OpError), result
        generation = rig.generation()
        rig.interact("page:first.md", "link_clicked", "next.md")
        until(lambda: rig.shows("page:next.md"))
        blocked.clear()
        until(recovered.is_set)
        rig.wait_for_entry(root.name)
        rig.click("back")
        until(lambda: rig.shows("page:first.md"))
        assert shows == [True, False, False]
        assert rig.generation() == generation
        if existing:
            rig.click("back")
            until(lambda: rig.shows("page:README.md"))


def test_lost_registration_reply_does_not_repeat_the_open(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = rig.repo.parent / "music"
    root.mkdir()
    page = root / "notes.md"
    page.write_text("# Notes")
    register = FilesHub.register
    attempts: list[bool] = []
    closed = threading.Event()
    recovered = threading.Event()

    async def lose_reply(hub: FilesHub, scene_id: str, label: str) -> None:
        if label != root.name:
            await register(hub, scene_id, label)
            return
        attempts.append(OpenService.permit() is not None)
        if len(attempts) == 1:
            await register(hub, scene_id, label)
            raise HubUnavailableError("registration reply lost")
        if not closed.is_set():
            raise HubUnavailableError("still unavailable")
        await register(hub, scene_id, label)
        recovered.set()

    monkeypatch.setattr(FilesHub, "register", lose_reply)
    shows = _record_shows(monkeypatch)
    with daemon_in_this_process():
        rig.wait_for_entry()
        result = asyncio.run(rig.person().files.open(str(page)))
        assert rig.shows("page:notes.md")
        assert not isinstance(result, OpError), result
        rig.close_window()
        until(lambda: rig.scene() is None)
        closed.set()
        until(recovered.is_set)
        assert attempts[0] and not any(attempts[1:])
        assert rig.menus().count('"music"') == 1
        assert shows == [True]
        assert rig.scene() is None
        rig.choose_entry(root.name)
        until(lambda: rig.shows("page:notes.md"))


def test_listener_lost_after_show_recovers_the_menu_without_reopening(
    rig: FilesRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = rig.repo.parent / "music"
    root.mkdir()
    page = root / "first.md"
    page.write_text("[Next](next.md)")
    (root / "next.md").write_text("# Next")
    sockets: list[ClientConnection] = []
    attempts: list[bool] = []
    session = LuxHubClient._run_session
    register = FilesHub.register

    async def remember_socket(client: LuxHubClient, socket: ClientConnection) -> None:
        sockets.append(socket)
        await session(client, socket)

    async def disconnect(hub: FilesHub, scene_id: str, label: str) -> None:
        if label == root.name:
            attempts.append(OpenService.permit() is not None)
            if len(attempts) == 1:
                await sockets[0].close()
                raise HubRefusedError("push_required")
        await register(hub, scene_id, label)

    monkeypatch.setattr(LuxHubClient, "_run_session", remember_socket)
    monkeypatch.setattr(FilesHub, "register", disconnect)
    shows = _record_shows(monkeypatch)
    with daemon_in_this_process():
        rig.wait_for_entry()
        result = asyncio.run(rig.person().files.open(str(page)))
        assert isinstance(result, OpError) and result.code == "provider_lost"
        assert rig.shows("page:first.md")
        generation = rig.generation()
        until(lambda: len(sockets) > 1 and rig.serves_files())
        rig.wait_for_entry(root.name)
        assert attempts == [True, False]
        assert shows == [True]
        assert rig.generation() == generation
        rig.interact("page:first.md", "link_clicked", "next.md")
        until(lambda: rig.shows("page:next.md"))
