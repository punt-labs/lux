"""Notice SIGTERM on a thread of its own, even when the main thread is stuck."""

from __future__ import annotations

import contextlib
import logging
import signal
import socket
import threading
from typing import TYPE_CHECKING, Self, final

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
        # Nothing here may call into logging directly: a handler blocked on a lock
        # the stuck main thread holds would keep this thread from arming the
        # deadline, so every line goes through ``_say``.
        try:
            while data := self._reader.recv(1):
                if data[0] == signal.SIGTERM:
                    self._stop()
                else:
                    self._say(
                        logging.WARNING,
                        "signal watcher ignored signal %d; only SIGTERM is acted on",
                        data[0],
                    )
        except OSError as error:
            self._say(
                logging.ERROR,
                "signal watcher failed reading its descriptor",
                error=error,
            )
        finally:
            self._say(
                logging.ERROR,
                "signal watcher stopped; SIGTERM to a stuck Display will not be "
                "answered",
            )

    def _stop(self) -> None:
        # The deadline is armed first: asking the loop to stop logs, and a log
        # handler can block on a lock the stuck main thread holds.
        try:
            self._deadline.arm()
        except RuntimeError as error:
            self._say(logging.ERROR, "the exit deadline could not start", error=error)
        # An error from the request is not caught: the deadline is already armed,
        # and the thread's default excepthook writes the traceback to standard
        # error without taking a logging lock.
        self._request_exit()

    @staticmethod
    def _say(
        level: int, message: str, *args: object, error: BaseException | None = None
    ) -> None:
        """Log on a short-lived thread, or drop the line if no thread can start."""
        with contextlib.suppress(RuntimeError):
            threading.Thread(
                target=logger.log,
                args=(level, message, *args),
                kwargs={"exc_info": error},
                daemon=True,
            ).start()
