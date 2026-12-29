"""A Hub given a remote Display dials it, and never the local socket."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, cast, final
from unittest.mock import MagicMock

from fastapi import FastAPI

from punt_lux.hub import hub_composition, hub_lifespan
from punt_lux.hub.clients import ClientRegistry
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.handshake_outcome import DisplayNotConnectedError
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
    import pytest

    from punt_lux.hub.cross_host_link import CrossHostEndpoint
    from punt_lux.hub.handshake_outcome import HandshakeResult


@final
class _Dialer:
    """Record each dial and find no Display."""

    dials: int
    __slots__ = ("dials",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.dials = 0
        return self

    def dial(self, connect_timeout: float) -> HandshakeResult:
        del connect_timeout
        self.dials += 1
        raise DisplayNotConnectedError("no Display")


@final
class _Endpoint:
    """A remote Display's endpoint handing out recording dialers."""

    scene: _Dialer
    terminal: _Dialer
    __slots__ = ("scene", "terminal")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.scene = _Dialer()
        self.terminal = _Dialer()
        return self

    def scene_dialer(self, name: str) -> _Dialer:
        del name
        return self.scene

    def terminal_dialer(self) -> _Dialer:
        return self.terminal


def test_a_remote_display_is_dialled_instead_of_the_local_socket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    local = _Dialer()

    def dial_local(
        _self: HandshakeConnector, connect_timeout: float
    ) -> HandshakeResult:
        return local.dial(connect_timeout)

    monkeypatch.setattr(HandshakeConnector, "dial", dial_local)
    registry = ClientRegistry()
    peripherals = MagicMock()
    peripherals.require.return_value = registry
    monkeypatch.setattr(hub_lifespan, "display_clients", registry)
    monkeypatch.setattr(hub_lifespan, "peripherals", peripherals)
    monkeypatch.setattr(hub_composition, "display_clients", registry)
    monkeypatch.setattr(hub_composition, "peripherals", peripherals)
    endpoint = _Endpoint()
    lifespan = hub_lifespan.HubLifespan(HubPaths(), cast("CrossHostEndpoint", endpoint))

    async def serve() -> None:
        async with lifespan.run(FastAPI()):
            # A query must reach the remote Display with no local one running.
            hub_composition.HubComposition.display_port().ping(1.0)
            while not endpoint.terminal.dials:
                await asyncio.sleep(0.01)

    asyncio.run(asyncio.wait_for(serve(), 15))
    assert endpoint.scene.dials == 1
    assert local.dials == 0
