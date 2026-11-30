"""Notice SIGTERM on a thread of its own, even when the main thread is stuck."""

from __future__ import annotations

import logging
import signal
import socket
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.exit_deadline import ExitDeadline

__all__ = ["SignalWatcher"]

logger = logging.getLogger(__name__)


@final
class SignalWatcher:
    """Act on SIGTERM even while the main thread is stuck in native code.

    A Python signal handler runs only on the main thread, between bytecodes. While
    that thread sits in the ImGui loop, which macOS stops waking once the window is
    not visible, the handler never runs and a stop request goes unanswered until a
    supervisor sends SIGKILL, with nothing logged. The interpreter's own signal
    trip writes the signal number to a wakeup descriptor from whichever thread
    receives it, so this thread reads that descriptor, arms the exit deadline, and
    asks the loop to stop (which logs the signal).

    Construct on the main thread: ``signal.set_wakeup_fd`` allows no other.
    """

    __slots__ = ("_deadline", "_reader", "_request_exit", "_thread", "_writer")

    _deadline: ExitDeadline
    _reader: socket.socket
    _request_exit: Callable[[], None]
    _thread: threading.Thread
    _writer: socket.socket

    def __new__(cls, request_exit: Callable[[], None], deadline: ExitDeadline) -> Self:
        self = super().__new__(cls)
        self._request_exit, self._deadline = request_exit, deadline
        self._reader, self._writer = socket.socketpair()
        self._writer.settimeout(0.0)
        signal.set_wakeup_fd(self._writer.fileno(), warn_on_full_buffer=False)
        self._thread = threading.Thread(
            target=self._watch, name="signal-watcher", daemon=True
        )
        self._thread.start()
        return self

    def _watch(self) -> None:
        try:
            while data := self._reader.recv(1):
                if data[0] == signal.SIGTERM:
                    self._stop()
                else:
                    logger.warning(
                        "signal watcher ignored %s; only SIGTERM is acted on here",
                        signal.Signals(data[0]).name,
                    )
        except OSError:
            logger.exception("signal watcher failed reading its descriptor")
        logger.error(
            "signal watcher stopped; SIGTERM to a stuck Display will not be answered"
        )

    def _stop(self) -> None:
        # The deadline is armed first: asking the loop to stop logs, and a log
        # handler can block on a lock the stuck main thread holds.
        self._deadline.arm()
        try:
            self._request_exit()
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("asking the loop to stop failed; the deadline still runs")
