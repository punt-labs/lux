"""Every client the helper builds can show a frame its owner ends."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import cast

import pytest

from punt_lux.client._rest_scenes import _SceneRestOps
from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.pty.window_remover import WindowRemover
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import RenderRequest, SceneShown, Scope


@pytest.fixture(autouse=True)
def hub_port(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A Hub that has a port, and answers every show."""
    monkeypatch.setenv("HOME", str(tmp_path))
    state = tmp_path / ".punt-labs" / "lux"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    (state / "hub.port").write_text("1")

    def render(
        _self: _SceneRestOps, request: RenderRequest, scope: Scope | None = None
    ) -> SceneShown:
        return SceneShown(scene_id=request.scene_id)

    monkeypatch.setattr(_SceneRestOps, "render", render)


def _window() -> object:
    return TerminalScenes().for_session(ListedSession("t0.1", "work", "running"))


def _server() -> EndServer:
    return EndServer(
        TerminalEnds(cast("DaemonExchange", object()), WindowRemover()).end
    )


def test_a_client_of_the_helper_shows_an_owner_ended_window() -> None:
    client = TerminalClients(_server(), LuxHome.resolve().pty_socket).client()
    result = asyncio.run(client.scene.show(_window()))  # type: ignore[arg-type]
    assert isinstance(result, SceneShown)


def test_a_client_built_without_ends_refuses_an_owner_ended_window() -> None:
    client = LuxClient.for_identity(ClientIdentity(kind="app", name="luxd-pty"))
    with pytest.raises(ProgrammerError):
        asyncio.run(client.scene.show(_window()))  # type: ignore[arg-type]


def _declared(socket: Path) -> ClientIdentity:
    return TerminalClients(_server(), socket).client().identity


def test_the_default_socket_keeps_the_connection_id_it_has() -> None:
    """An upgrade must find the windows the running release's helper showed."""
    released = ClientIdentity(kind="app", name="luxd-pty")
    declared = _declared(LuxHome.resolve().pty_socket)
    assert declared.connection_id == released.connection_id


def test_the_default_socket_reached_through_a_link_keeps_it_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    state = home / ".punt-labs" / "lux"
    state.mkdir(mode=0o700, parents=True)
    (state / "hub.port").write_text("1")
    (tmp_path / "link").symlink_to(home)
    monkeypatch.setenv("HOME", str(home))
    through_link = tmp_path / "link" / ".punt-labs/lux/pty/luxd-pty.sock"
    released = ClientIdentity(kind="app", name="luxd-pty")
    assert _declared(through_link).connection_id == released.connection_id


def test_another_socket_is_another_client(tmp_path: Path) -> None:
    default = _declared(LuxHome.resolve().pty_socket)
    other = _declared(tmp_path / "other.sock")
    assert other.connection_id != default.connection_id


def test_a_restarted_service_on_another_socket_is_the_same_client(
    tmp_path: Path,
) -> None:
    first = _declared(tmp_path / "other.sock")
    assert _declared(tmp_path / "other.sock").connection_id == first.connection_id


def test_a_service_on_another_socket_is_still_a_terminal_service(
    tmp_path: Path,
) -> None:
    assert _declared(tmp_path / "other.sock").is_terminal_daemon
