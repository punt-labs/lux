"""An owed end runs the owner's handler at most once per process (DES-109)."""

from __future__ import annotations

import asyncio

from punt_lux.client.end_server import EndServer
from punt_lux.wire.model.frame_generation import FrameGeneration


class _Connection:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)


_GEN = FrameGeneration(boot="b", serial=1)


def _server(ran: list[str]) -> tuple[EndServer, _Connection]:
    server = EndServer(lambda frame_id, generation: ran.append(frame_id))
    connection = _Connection()
    server.bind(connection)
    return server, connection


def test_owed_end_runs_once_per_process_and_is_acknowledged_again() -> None:
    ran: list[str] = []
    server, connection = _server(ran)

    async def twice() -> tuple[bool, bool]:
        return await server.handle("board", _GEN), await server.handle("board", _GEN)

    assert asyncio.run(twice()) == (True, True)
    assert (ran, len(connection.sent)) == (["board"], 2)


def test_a_failed_handler_runs_again_when_the_end_is_listed_again() -> None:
    attempts: list[str] = []

    def flaky(frame_id: str, generation: FrameGeneration) -> None:
        attempts.append(frame_id)
        if len(attempts) == 1:
            msg = "boom"
            raise RuntimeError(msg)

    server = EndServer(flaky)
    server.bind(_Connection())

    async def twice() -> tuple[bool, bool]:
        return await server.handle("board", _GEN), await server.handle("board", _GEN)

    assert asyncio.run(twice()) == (False, True)
    assert attempts == ["board", "board"]
