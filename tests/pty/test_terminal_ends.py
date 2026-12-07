"""The helper acknowledges an owed end unless trying again could still end it."""

from __future__ import annotations

from typing import cast

import pytest

from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.pty.terminal_ends import TerminalEnds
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


def _ends(outcome: Exception | None) -> tuple[TerminalEnds, _Daemon]:
    daemon = _Daemon(outcome)
    return TerminalEnds(cast("DaemonExchange", daemon)), daemon


def _refusal(code: FailureCode) -> SessionRefusedError:
    return SessionRefusedError.coded("refused", code)


@pytest.mark.parametrize("code", ["rejected", "invalid_request", "fault"])
def test_a_refusal_the_daemon_marks_final_is_acknowledged(
    code: FailureCode, caplog: pytest.LogCaptureFixture
) -> None:
    ends, _ = _ends(_refusal(code))
    with caplog.at_level("ERROR"):
        ends.end("terminal-t0.1", _GENERATION)  # must not raise
    assert "t0.1" in caplog.text
    assert code in caplog.text


def test_a_refusal_the_daemon_marks_retryable_stays_owed() -> None:
    ends, _ = _ends(RetryableRefusalError.coded("busy", "fault"))
    with pytest.raises(RetryableRefusalError):
        ends.end("terminal-t0.1", _GENERATION)


@pytest.mark.parametrize("error", [OSError("down"), TimeoutError("slow")])
def test_an_unreachable_daemon_stays_owed(error: Exception) -> None:
    ends, _ = _ends(error)
    with pytest.raises(OSError):
        ends.end("terminal-t0.1", _GENERATION)


def test_a_session_the_daemon_no_longer_holds_is_already_ended(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ends, _ = _ends(_refusal("not_found"))
    with caplog.at_level("INFO"):
        ends.end("terminal-t0.1", _GENERATION)
    assert "no longer holds" in caplog.text


def test_a_frame_that_is_not_a_terminal_window_asks_nothing() -> None:
    ends, daemon = _ends(None)
    ends.end("beads", _GENERATION)
    assert daemon.asked == 0
