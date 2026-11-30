"""The SIGTERM watcher's decisions, run in-process with its thread stubbed."""

from __future__ import annotations

import logging
import signal
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from punt_lux.display.signal_watcher import SignalWatcher

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    from punt_lux.display.exit_deadline import ExitDeadline


def _watcher(
    request_exit: Callable[[], None], deadline: ExitDeadline | None = None
) -> SignalWatcher:
    with (
        patch("punt_lux.display.signal_watcher.signal.set_wakeup_fd"),
        patch("punt_lux.display.signal_watcher.threading.Thread"),
    ):
        return SignalWatcher(request_exit, deadline or MagicMock())


class _Reader:
    def __init__(self, *chunks: bytes | OSError) -> None:
        self._chunks = list(chunks)

    def recv(self, _size: int) -> bytes:
        chunk = self._chunks.pop(0)
        if isinstance(chunk, OSError):
            raise chunk
        return chunk


def test_sigterm_arms_the_deadline_before_asking_the_loop_to_stop() -> None:
    order: list[str] = []
    deadline = MagicMock()
    deadline.arm.side_effect = lambda: order.append("arm")
    watcher = _watcher(lambda: order.append("request"), deadline)
    watcher._reader = _Reader(bytes([signal.SIGTERM]), b"")  # type: ignore[assignment]

    watcher._watch()

    assert order == ["arm", "request"]


def test_a_request_exit_that_raises_is_logged_and_the_deadline_is_already_armed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken() -> None:
        msg = "boom"
        raise RuntimeError(msg)

    deadline = MagicMock()
    watcher = _watcher(broken, deadline)
    watcher._reader = _Reader(bytes([signal.SIGTERM]), b"")  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR):
        watcher._watch()

    deadline.arm.assert_called_once_with()
    assert "boom" in caplog.text


def test_the_watcher_logs_when_the_descriptor_closes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(b"")  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR):
        watcher._watch()

    assert "will not be answered" in caplog.text


def test_the_watcher_logs_when_the_descriptor_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(OSError("bad descriptor"))  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR):
        watcher._watch()

    assert "bad descriptor" in caplog.text
    assert "will not be answered" in caplog.text


def test_a_signal_other_than_sigterm_is_logged_not_dropped_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(bytes([signal.SIGHUP]), b"")  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING):
        watcher._watch()

    assert "SIGHUP" in caplog.text
