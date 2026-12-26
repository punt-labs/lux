"""SaveOnStop -- finish a waiting save when SIGTERM or SIGHUP arrives."""

from __future__ import annotations

import ctypes
import os
import signal
import threading
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import FrameType

    type Handler = Callable[[int, FrameType | None], object] | int | None

__all__ = ["SaveOnStop"]


@final
class SaveOnStop:
    """Catch a stop signal only while a save waits, then let it take effect.

    The Display's main thread sits in native code, where a Python handler may
    never run. So the signal's number is read from the wakeup descriptor on a
    thread of its own, which puts the default action back, saves for a bounded
    time and raises the signal again. Disarmed, the default action is untouched,
    which is what stops a stuck Display.
    """

    _NUMBERS: ClassVar[tuple[signal.Signals, ...]] = (signal.SIGTERM, signal.SIGHUP)

    _SAVE_SECONDS: ClassVar[float] = 2.0

    _flush: Callable[[], None]
    _previous: dict[signal.Signals, Handler]  # empty while disarmed
    _watcher: threading.Thread
    _writer: int
    __slots__ = ("_flush", "_previous", "_watcher", "_writer")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._flush = lambda: None
        self._previous = {}
        return self

    def arm(self, flush: Callable[[], None]) -> None:
        """Call ``flush`` before a stop takes effect; main thread only."""
        self._flush = flush
        if self._previous:
            return
        reader, self._writer = os.pipe()
        os.set_blocking(self._writer, False)
        signal.set_wakeup_fd(self._writer, warn_on_full_buffer=False)
        self._watcher = threading.Thread(
            target=self._await_stop, args=(reader,), name="save-on-stop", daemon=True
        )
        self._watcher.start()
        for number in self._NUMBERS:
            self._previous[number] = signal.signal(number, self._ignore)

    def disarm(self) -> None:
        """Put the signals back as they were and end the watch; main thread only."""
        if not self._previous:
            return
        for number, handler in self._previous.items():
            signal.signal(number, handler)
        self._previous = {}
        signal.set_wakeup_fd(-1)
        os.close(self._writer)  # the watcher reads to the end, then stops
        self._watcher.join()

    def _await_stop(self, reader: int) -> None:
        # A number here was caught by us, so it is owed its effect even if the
        # save finished and disarmed in the meantime.
        try:
            while numbers := os.read(reader, 16):
                for number in numbers:
                    if number in self._NUMBERS:
                        self._stop(number)
        finally:
            os.close(reader)

    def _stop(self, number: int) -> None:
        # Defaults first: a save that hangs must not leave a later signal ignored.
        # signal.signal is for the main thread only; the C call is not.
        restore = ctypes.CDLL(None).signal
        restore.argtypes = (ctypes.c_int, ctypes.c_void_p)
        restore.restype = ctypes.c_void_p
        for each in self._NUMBERS:
            restore(each, None)  # None is SIG_DFL
        saving = threading.Thread(
            target=self._flush, name="save-on-stop-flush", daemon=True
        )
        saving.start()
        saving.join(self._SAVE_SECONDS)
        os.kill(os.getpid(), number)

    @staticmethod
    def _ignore(number: int, frame: FrameType | None) -> None:
        """Keep the signal from killing; the watching thread acts on it."""
