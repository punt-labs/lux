"""An owed end runs the owner's handler at most once per process (DES-109)."""

from __future__ import annotations

import asyncio

import pytest

from punt_lux.client.end_server import EndServer
from punt_lux.client.request_server import RequestRefusedError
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


@pytest.mark.parametrize("owed", [False, True])
def test_acknowledged_stale_end_stays_retired_after_replacement_closes(
    owed: bool,
) -> None:
    ran: list[int] = []
    server = EndServer(lambda _frame, generation: ran.append(generation.serial))
    server.bind(_Connection())
    current = FrameGeneration(boot="b", serial=2)
    server.note_generation("board", current)

    async def deliver() -> None:
        for generation in (_GEN, current, _GEN):
            if owed:
                assert await server.handle("board", generation)
            else:
                payload = {"frame_id": "board", "generation": generation.model_dump()}
                assert await server.serve_request("frame", "end", payload) == {}

    asyncio.run(deliver())
    assert ran == [2]


def test_click_does_not_erase_a_confirmed_generation() -> None:
    ran: list[str] = []
    server, connection = _server(ran)
    server.note_entry("open", "board")
    server.note_generation("board", FrameGeneration(boot="b", serial=2))
    server.clicked("open")
    assert asyncio.run(server.handle("board", _GEN))
    assert not ran and len(connection.sent) == 1


def test_duplicate_owed_end_does_not_wait_for_another_show() -> None:
    ran: list[str] = []
    server, connection = _server(ran)

    async def reconnect() -> None:
        assert await server.handle("board", _GEN)
        with server._frames.showing("board"):
            assert await asyncio.wait_for(server.handle("board", _GEN), 1)

    asyncio.run(reconnect())
    assert (ran, len(connection.sent)) == (["board"], 2)


def test_unresolved_show_keeps_end_retryable(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    server, connection = _server(ran)
    monkeypatch.setattr("punt_lux.client.owned_frames._SHOW_WAIT", 0.01, raising=False)

    async def reconnect() -> None:
        with server._frames.showing("board"):
            assert not await server.handle("board", _GEN)
            payload = {"frame_id": "board", "generation": _GEN.model_dump()}
            with pytest.raises(RequestRefusedError, match="pending"):
                await server.serve_request("frame", "end", payload)
            assert not connection.sent and not ran
        assert await server.handle("board", _GEN)

    asyncio.run(asyncio.wait_for(reconnect(), 1))
    assert (ran, len(connection.sent)) == (["board"], 1)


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
