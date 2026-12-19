"""Inbox -- connection thread to render thread, in arrival order."""

from __future__ import annotations

import logging
import queue
from typing import TYPE_CHECKING, Self, final, get_args

from punt_lux.display.connection.arrivals import Arrival
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from punt_lux.display.connection.wake_gate import WakeGate

logger = logging.getLogger(__name__)

__all__ = ["Inbox"]

_ARRIVAL_TYPES = get_args(Arrival.__value__)
# The peak is logged when it first reaches twice its last logged size at or
# above this floor, never per post.
_PEAK_LOG_FLOOR = 64


@final
class Inbox:
    """An unbounded queue of arrivals; ``post`` never blocks.

    Posted by the connection thread alone, drained by the render thread at the
    top of each frame. An arrival that lands in an empty inbox wakes the render
    loop; later ones do not, since the frame that wakes drains them all.
    """

    _queue: queue.SimpleQueue[Arrival]
    _wake: WakeGate
    _peak: int
    _logged_peak: int
    __slots__ = ("_logged_peak", "_peak", "_queue", "_wake")

    def __new__(cls, wake: WakeGate) -> Self:
        self = super().__new__(cls)
        self._queue = queue.SimpleQueue()
        self._wake = wake
        self._peak = 0
        self._logged_peak = 0
        return self

    @property
    def peak(self) -> int:
        """The largest size the inbox has reached."""
        return self._peak

    def post(self, arrival: Arrival) -> None:
        """Queue ``arrival`` for the render thread; wake it if it was the first.

        Raises:
            ProgrammerError: ``arrival`` is not one of the inbox's value kinds.
        """
        if not isinstance(arrival, _ARRIVAL_TYPES):
            msg = f"the inbox takes arrivals, not {type(arrival).__name__}"
            raise ProgrammerError(msg)
        self._queue.put(arrival)
        size = self._queue.qsize()
        self._note_size(size)
        # One producer: a size of 1 after the put means the inbox was empty
        # before it. Reading the size after the put, not before, cannot lose a
        # wake when the render thread drains in between; at worst it wakes twice.
        if size == 1:
            self._wake.wake()

    def drain(self) -> tuple[Arrival, ...]:
        """Take every arrival posted so far, in order."""
        taken: list[Arrival] = []
        while True:
            try:
                taken.append(self._queue.get_nowait())
            except queue.Empty:
                return tuple(taken)

    def _note_size(self, size: int) -> None:
        self._peak = max(self._peak, size)
        if self._peak >= _PEAK_LOG_FLOOR and self._peak >= 2 * self._logged_peak:
            self._logged_peak = self._peak
            logger.info("the render inbox reached %d arrivals", self._peak)
