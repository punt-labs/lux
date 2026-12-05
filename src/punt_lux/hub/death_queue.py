"""DeathQueue -- the deaths dials left behind that nobody has charged yet.

A death is the record a dial leaves when it ends: the scenes it still owed. It is
queued by the :class:`~punt_lux.hub.suspect_book.SuspectBook` as the dial
settles, and taken by the one charger, which is the only holder of the queue: it is
handed out once, as the write seat is, and a second asker is refused. The deaths wait
in order and are never dropped, since a dropped death is a scene never charged; past a
few dozen the queue says so. A death whose charge failed is put back at the head, so
the next look charges it again before any later one.

The queue has one lock of its own, a leaf: every operation holds it for the whole of
its read and write, takes nothing else while it does, and so adds nothing to the lock
order. It is needed because a withdrawal reads, filters and removes, while the charger
takes and puts back without the connection's lock, and a withdrawal is asked for
through a public port.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from functools import partial
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.hub.dial_death import DialDeath

logger = logging.getLogger(__name__)

__all__ = ["DeathQueue"]


def _left_by(connection_id: str, death: DialDeath) -> bool:
    return death.left_unresponsive_by(connection_id)


# Past this many waiting deaths the queue says so: nobody is charging them.
_PENDING_DEATHS_WARNING = 64


@final
class DeathQueue:
    """Deaths not yet charged, oldest first."""

    _deaths: deque[DialDeath]
    _lock: threading.Lock
    __slots__ = ("_deaths", "_lock")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._deaths = deque()
        self._lock = threading.Lock()
        return self

    def queue(self, death: DialDeath) -> None:
        """Keep a death for the charger: never dropped, but never unnoticed."""
        with self._lock:
            self._deaths.append(death)
            waiting = len(self._deaths)
        if waiting > _PENDING_DEATHS_WARNING:
            logger.warning(
                "%d display deaths wait to be charged: is the replicator running?",
                waiting,
            )

    def take(self) -> DialDeath | None:
        """Hand over the oldest death; each is handed over once."""
        with self._lock:
            return self._deaths.popleft() if self._deaths else None

    def withdraw(self, connection_id: str) -> tuple[DialDeath, ...]:
        """Remove, in place, the unresponsive deaths ``connection_id`` left.

        A dial the Hub gave up on as silent leaves a death before anyone knows
        whether its display was late or gone. When the display proves late, that
        death never happened and must not be charged. Returns the deaths withdrawn,
        so the caller can say which scenes were forgiven.
        """
        with self._lock:
            left = tuple(filter(partial(_left_by, connection_id), self._deaths))
            for death in left:
                self._deaths.remove(death)
        return left

    def put_back(self, death: DialDeath) -> None:
        """Return a death whose charge failed to the head: it is charged next."""
        with self._lock:
            self._deaths.appendleft(death)
