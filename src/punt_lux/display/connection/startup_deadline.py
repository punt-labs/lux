"""StartupDeadline -- ends a Display whose window never opens."""

from __future__ import annotations

import logging
import os
import threading
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.owned_files import OwnedFiles

logger = logging.getLogger(__name__)

__all__ = ["STARTUP_DEADLINE_SECONDS", "StartupDeadline"]

# Above the roughly 50 s cold start that LateDisplayGrace covers, so a slow but
# healthy start is never killed.
STARTUP_DEADLINE_SECONDS = 90.0


@final
class StartupDeadline:
    """A timer thread that exits the process unless the window opens in time.

    The render thread calls ``disarm`` once its window exists. On expiry the
    timer thread itself removes the files this process still owns, flushes the
    log and calls ``exit_process(1)``. It joins nothing and shuts nothing down:
    the main thread is stuck in native code, so a request to it would never run.
    """

    _seconds: float
    _files: OwnedFiles
    _exit_process: Callable[[int], object]
    _disarmed: threading.Event
    _thread: threading.Thread
    __slots__ = (
        "_disarmed",
        "_exit_process",
        "_files",
        "_seconds",
        "_thread",
    )

    def __new__(
        cls,
        *,
        seconds: float,
        files: OwnedFiles,
        exit_process: Callable[[int], object] = os._exit,
        event_factory: Callable[[], threading.Event] = threading.Event,
    ) -> Self:
        self = super().__new__(cls)
        self._seconds = seconds
        self._files = files
        self._exit_process = exit_process
        self._disarmed = event_factory()
        self._thread = threading.Thread(
            target=self._watch, name="lux-display-startup-deadline", daemon=True
        )
        return self

    @property
    def is_disarmed(self) -> bool:
        """Whether the window opened and the deadline was stood down."""
        return self._disarmed.is_set()

    def arm(self) -> None:
        """Start the timer."""
        self._thread.start()

    def disarm(self) -> None:
        """Stand the deadline down: the window opened."""
        self._disarmed.set()

    def join(self, timeout: float) -> None:
        """Wait for the timer thread to finish; for tests and orderly exit."""
        self._thread.join(timeout)

    def _watch(self) -> None:
        if self._disarmed.wait(self._seconds):
            return
        # A window that opens at the deadline must not be killed: look again
        # just before acting.
        if self._disarmed.is_set():
            return
        self._expire()

    def _expire(self) -> None:
        logger.error(
            "no window opened within %.0f s; ending the Display", self._seconds
        )
        self._files.remove()
        logging.shutdown()
        self._exit_process(1)
