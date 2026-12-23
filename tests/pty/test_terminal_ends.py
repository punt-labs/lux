"""The helper acknowledges an owed end unless trying again could still end it."""

from __future__ import annotations

import asyncio
from typing import cast

import pytest

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.window_remover import WindowRemover
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.stream.failure_code import FailureCode

_GENERATION = FrameGeneration(boot="b", serial=1)


class _Daemon:
    """A daemon that answers every request with one outcome."""

    def __init__(self, outcome: Exception | None) -> None:
        self._outcome = outcome
        self.asked = 0

    def ask(self, request: object) -> object:
        self.asked += 1
        if self._outcome is not None:
            raise self._outcome
        return object()


def _ends(
    outcome: Exception | None, remover: WindowRemover | None = None
) -> tuple[TerminalEnds, _Daemon]:
    daemon = _Daemon(outcome)
    return TerminalEnds(
        cast("DaemonExchange", daemon), remover or WindowRemover()
    ), daemon


def _refusal(code: FailureCode) -> SessionRefusedError:
    return SessionRefusedError.coded("refused", code)


@pytest.mark.parametrize("code", ["rejected", "invalid_request", "fault"])
def test_any_refusal_but_not_found_stays_owed(code: FailureCode) -> None:
    ends, _ = _ends(_refusal(code))
    with pytest.raises(SessionRefusedError):
        asyncio.run(ends.end("terminal-t0.1", _GENERATION))


def test_a_refusal_the_daemon_marks_retryable_stays_owed() -> None:
    ends, _ = _ends(RetryableRefusalError.coded("busy", "fault"))
    with pytest.raises(RetryableRefusalError):
        asyncio.run(ends.end("terminal-t0.1", _GENERATION))


@pytest.mark.parametrize("error", [OSError("down"), TimeoutError("slow")])
def test_an_unreachable_daemon_stays_owed(error: Exception) -> None:
    ends, _ = _ends(error)
    with pytest.raises(OSError):
        asyncio.run(ends.end("terminal-t0.1", _GENERATION))


def test_a_session_the_daemon_no_longer_holds_is_already_ended(
    caplog: pytest.LogCaptureFixture,
) -> None:
    remover = WindowRemover()
    ends, _ = _ends(_refusal("not_found"), remover)
    remover.bind(cast("TerminalClients", _Hub()))
    with caplog.at_level("INFO"):
        asyncio.run(ends.end("terminal-t0.1", _GENERATION))
    assert "no longer holds" in caplog.text


def test_a_frame_that_is_not_a_terminal_window_asks_nothing() -> None:
    ends, daemon = _ends(None)
    asyncio.run(ends.end("notes", _GENERATION))
    assert daemon.asked == 0


class _Scenes:
    """The Hub's scene operations, recording each clear."""

    def __init__(self) -> None:
        self.cleared: list[str] = []

    async def clear(self, scene_id: str) -> object:
        self.cleared.append(scene_id)
        return object()


class _Hub:
    def __init__(self) -> None:
        self.scene = _Scenes()

    def client(self) -> _Hub:
        return self


def test_a_window_whose_session_the_daemon_no_longer_holds_is_cleared() -> None:
    remover = WindowRemover()
    ends, _ = _ends(_refusal("not_found"), remover)
    hub = _Hub()
    remover.bind(cast("TerminalClients", hub))
    asyncio.run(ends.end("terminal-t0.1", _GENERATION))
    assert hub.scene.cleared == ["terminal-t0.1"]


def test_a_window_whose_session_ended_is_left_to_the_keeper() -> None:
    remover = WindowRemover()
    ends, _ = _ends(None, remover)
    hub = _Hub()
    remover.bind(cast("TerminalClients", hub))
    asyncio.run(ends.end("terminal-t0.1", _GENERATION))
    assert hub.scene.cleared == []


def test_a_window_removed_before_the_clients_are_bound_is_a_programming_error() -> None:
    with pytest.raises(ProgrammerError):
        asyncio.run(WindowRemover().remove("t1.1"))
