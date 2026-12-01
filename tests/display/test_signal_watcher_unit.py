"""The SIGTERM watcher's decisions, run in-process with its thread stubbed."""

from __future__ import annotations

import logging
import signal
import threading
import time
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.display.signal_watcher import SignalWatcher

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.exit_deadline import ExitDeadline


def _wait_for(condition: Callable[[], bool], timeout_s: float = 5.0) -> None:
    limit = time.monotonic() + timeout_s
    while not condition() and time.monotonic() < limit:
        time.sleep(0.01)


def _logged(caplog: pytest.LogCaptureFixture, text: str) -> bool:
    """Wait for a line logged from a side thread, then say whether it arrived."""
    _wait_for(lambda: text in caplog.text)
    return text in caplog.text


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


def test_a_request_exit_that_raises_leaves_the_deadline_armed_and_the_end_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken() -> None:
        msg = "boom"
        raise RuntimeError(msg)

    deadline = MagicMock()
    watcher = _watcher(broken, deadline)
    watcher._reader = _Reader(bytes([signal.SIGTERM]), b"")  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match="boom"):
        watcher._watch()

    deadline.arm.assert_called_once_with()
    assert _logged(caplog, "will not be answered")


def test_the_watcher_logs_when_the_descriptor_closes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(b"")  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR):
        watcher._watch()

    assert _logged(caplog, "will not be answered")


def test_the_watcher_logs_when_the_descriptor_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(OSError("bad descriptor"))  # type: ignore[assignment]
    with caplog.at_level(logging.ERROR):
        watcher._watch()

    assert _logged(caplog, "bad descriptor")
    assert _logged(caplog, "will not be answered")


def test_a_signal_other_than_sigterm_is_logged_not_dropped_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(bytes([signal.SIGHUP]), b"")  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING):
        watcher._watch()

    assert _logged(caplog, f"signal {int(signal.SIGHUP)}")


class _BlockedLogger:
    """A logger whose every call blocks, as a handler waiting on a held lock does."""

    def __init__(self) -> None:
        self.release = threading.Event()

    def log(self, *_args: object, **_kwargs: object) -> None:
        self.release.wait(30)


def test_a_blocked_log_call_does_not_stop_the_reader_from_arming_and_requesting() -> (
    None
):
    blocked = _BlockedLogger()
    requested: list[bool] = []
    deadline = MagicMock()
    watcher = _watcher(lambda: requested.append(True), deadline)
    watcher._reader = _Reader(  # type: ignore[assignment]
        bytes([signal.SIGHUP]), bytes([signal.SIGTERM]), b""
    )
    try:
        with patch("punt_lux.display.signal_watcher.logger", blocked):
            watcher._watch()
    finally:
        blocked.release.set()

    deadline.arm.assert_called_once_with()
    assert requested == [True]


def test_a_signal_number_python_has_no_name_for_is_logged_as_a_number(
    caplog: pytest.LogCaptureFixture,
) -> None:
    watcher = _watcher(lambda: None)
    watcher._reader = _Reader(bytes([64]), b"")  # type: ignore[assignment]
    with caplog.at_level(logging.WARNING):
        watcher._watch()

    assert _logged(caplog, "64")


def test_a_deadline_that_cannot_start_still_asks_the_loop_to_stop() -> None:
    requested: list[bool] = []
    deadline = MagicMock()
    deadline.arm.side_effect = RuntimeError("can't start new thread")
    watcher = _watcher(lambda: requested.append(True), deadline)
    watcher._reader = _Reader(bytes([signal.SIGTERM]), b"")  # type: ignore[assignment]

    watcher._watch()

    assert requested == [True]
