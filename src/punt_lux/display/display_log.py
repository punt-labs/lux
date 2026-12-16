"""DisplayLog -- the display's bounded record of recent events and errors."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Literal, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["DisplayLog", "ErrorRecorder", "ErrorSeverity", "LogChannel"]

type LogChannel = Literal["events", "errors"]
type ErrorSeverity = Literal["error", "warning"]
# What every part of the display that reports a fault is handed: the log's recorder.
type ErrorRecorder = Callable[[ErrorSeverity, str, str], None]

# Per channel: how many entries are kept, and how many a report returns by default.
_KEPT: dict[LogChannel, int] = {"events": 200, "errors": 100}
_DEFAULT_REPORT: dict[LogChannel, int] = {"events": 50, "errors": 20}


@final
class DisplayLog:
    """Keep the last interaction events and display-side errors, and report them.

    A report never returns more than the channel keeps, however many it is asked for;
    a count of zero returns none, and a negative count is refused.
    """

    _rings: dict[LogChannel, deque[dict[str, Any]]]
    _lock: threading.Lock
    __slots__ = ("_lock", "_rings")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._rings = {name: deque(maxlen=kept) for name, kept in _KEPT.items()}
        # The browser worker records errors from its own thread while the render
        # loop reports; one lock makes an append and a snapshot atomic.
        self._lock = threading.Lock()
        return self

    def record_event(self, event: dict[str, Any]) -> None:
        """Append an interaction event."""
        with self._lock:
            self._rings["events"].append(event)

    def record_error(
        self, severity: ErrorSeverity, message: str, context: str = ""
    ) -> None:
        """Append a display-side error, stamped with the time it was recorded."""
        entry = {
            "timestamp": time.time(),
            "severity": severity,
            "message": message,
            "context": context,
        }
        with self._lock:
            self._rings["errors"].append(entry)

    def report(
        self, channel: LogChannel, count: int | None = None, **_kwargs: Any
    ) -> dict[str, Any]:
        """Return up to ``count`` channel entries and the number buffered.

        Raises ``ValueError`` for a negative ``count``; zero returns no entries.
        """
        if count is not None and count < 0:
            msg = f"count must not be negative: {count}"
            raise ValueError(msg)
        with self._lock:
            ring = self._rings[channel]
            kept = ring.maxlen or 0
            snapshot = list(ring)
        wanted = min(_DEFAULT_REPORT[channel] if count is None else count, kept)
        # Sliced from the front: ``[-0:]`` would be the whole snapshot.
        return {
            channel: snapshot[max(len(snapshot) - wanted, 0) :],
            "total_buffered": len(snapshot),
        }
