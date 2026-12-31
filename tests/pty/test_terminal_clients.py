"""Every client the helper builds can show a frame its owner ends."""

from __future__ import annotations

import asyncio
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
def hub_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Hub that has a port, and answers every show."""
    monkeypatch.setattr(
        "punt_lux.client._rest_transport.HubPaths",
        lambda: type("_Paths", (), {"read_port": staticmethod(lambda: 1)})(),
    )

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
