"""Outbox -- render thread to connection thread."""

from __future__ import annotations

import queue
from typing import TYPE_CHECKING, Self, final, get_args

from punt_lux.display.connection.outbound import Outbound
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["Outbox"]

_OUTBOUND_TYPES = get_args(Outbound.__value__)


@final
class Outbox:
    """An unbounded queue of outbound values; ``post`` never blocks.

    Posted by the render thread, drained by the connection thread on every loop
    pass. ``notify`` is how the connection loop is woken from its ``select``.
    """

    _queue: queue.SimpleQueue[Outbound]
    _notify: Callable[[], None]
    __slots__ = ("_notify", "_queue")

    def __new__(cls, notify: Callable[[], None]) -> Self:
        self = super().__new__(cls)
        self._queue = queue.SimpleQueue()
        self._notify = notify
        return self

    def post(self, outbound: Outbound) -> None:
        """Queue ``outbound`` for the connection thread and wake it.

        Raises:
            ProgrammerError: ``outbound`` is not one of the outbox's value kinds.
        """
        if not isinstance(outbound, _OUTBOUND_TYPES):
            msg = f"the outbox takes outbound values, not {type(outbound).__name__}"
            raise ProgrammerError(msg)
        self._queue.put(outbound)
        self._notify()

    def drain(self) -> tuple[Outbound, ...]:
        """Take every outbound value posted so far, in order."""
        taken: list[Outbound] = []
        while True:
            try:
                taken.append(self._queue.get_nowait())
            except queue.Empty:
                return tuple(taken)
