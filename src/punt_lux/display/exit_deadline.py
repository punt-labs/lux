"""The deadline after which a Display that was told to stop is ended by force."""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import threading
from typing import ClassVar, Self, final

__all__ = ["ExitDeadline"]

logger = logging.getLogger(__name__)

# Written without the logging machinery when that machinery is blocked.
_FIXED_LINE = (
    b"lux: Display did not exit after SIGTERM; ending the process now, "
    b"cleanup skipped, socket and pid files may be left\n"
)


@final
class ExitDeadline:
    """End the process with status 128 plus SIGTERM unless the loop stops in time.

    ``arm`` starts the clock on a thread of its own, so asking the loop to stop,
    which logs, cannot hold it up when a log handler blocks on a lock the stuck
    main thread holds. ``loop_stopped`` says the loop has stopped and cleaned up,
    which cancels the forced exit. The grace plus the wait for the log line is
    shorter than the Hub's reap timeout (``punt_lux.hub.recovery._REAP_TIMEOUT``),
    so the forced exit comes before the Hub's SIGKILL; a test holds the two apart.
    The log line goes through a thread of its own; if it has not finished in time a
    fixed line is written straight to standard error, which takes no Python lock.
    The forced exit skips cleanup, so the socket and pid files may be left for the
    next start to clear.
    """

    GRACE_S: ClassVar[float] = 1.5
    LOG_WAIT_S: ClassVar[float] = 0.2

    __slots__ = ("_grace_s", "_stopped")

    _grace_s: float
    _stopped: threading.Event

    def __new__(cls, grace_s: float = GRACE_S) -> Self:
        self = super().__new__(cls)
        self._grace_s = grace_s
        self._stopped = threading.Event()
        return self

    def arm(self) -> None:
        """Start the clock; the process is ended unless the loop stops first."""
        threading.Thread(
            target=self._enforce, name="exit-deadline", daemon=True
        ).start()

    def loop_stopped(self) -> None:
        """Say the render loop has stopped and cleaned up, so no exit is forced."""
        self._stopped.set()

    def _enforce(self) -> None:
        if self._stopped.wait(self._grace_s):
            return
        # The log line may itself block; give it a moment, then exit regardless.
        line = threading.Thread(target=self._log, daemon=True)
        line.start()
        line.join(self.LOG_WAIT_S)
        if line.is_alive():
            with contextlib.suppress(OSError):
                os.write(2, _FIXED_LINE)
        os._exit(128 + signal.SIGTERM)

    def _log(self) -> None:
        logger.error(
            "Display did not exit %.1f s after SIGTERM; ending the process "
            "now, so cleanup is skipped and the socket and pid files may be left "
            "for the next start to clear",
            self._grace_s,
        )
