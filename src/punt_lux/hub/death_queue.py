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

A dial the Hub gave up on as silent may belong to a Display that is still alive, so its
death is held until someone has judged it. The :class:`StallBook` lists those dials;
while one is listed its death is not handed to the charger. A death forgiven before
its dial had settled is dropped as it arrives. After a kill, every other death left
by a dial to the killed process is dropped: one kill is one death. Lock order: the
queue's lock, then the book's, which takes nothing.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.dial_ref import UNNAMED, DisplayProcess

if TYPE_CHECKING:
    from punt_lux.hub.dial_death import DialDeath
    from punt_lux.hub.dial_ref import DialRef

logger = logging.getLogger(__name__)

__all__ = ["DeathQueue", "StallBook"]


def _left_by(connection_id: str, death: DialDeath) -> bool:
    return death.left_unresponsive_by(connection_id)


# Past this many waiting deaths the queue says so: nobody is charging them.
_PENDING_DEATHS_WARNING = 64
# Forgiven and judged dials remembered for a death still to arrive; a dial settles
# within seconds.
_FORGIVEN_KEPT = 64
_JUDGED_KEPT = 64


@final
class StallBook:
    """The dials that ended unresponsive and nobody has judged, and their Display.

    It also names the dial content was last written on and counts the content frames
    the Display accepted, which is how a judge sees it move on; and it remembers the
    last process killed.

    Nothing is noted until a judge watches, so a book with no judge holds no death.
    Its lock is a leaf: nothing is taken while it is held.
    """

    _pending: dict[str, DialRef]  # by connection id, oldest first
    _judged: deque[str]  # connection ids released: a failed send is judged early
    _content_on: str  # connection id content was last written on; "" before any
    _killed: bool  # a Display went down and the suspects are not yet dropped
    _watched: bool
    _accepted: int  # content frames accepted, over every dial
    _owing: set[str]  # listed dials that have left a death
    _buried: DisplayProcess  # the last process killed; unknown before any
    _charged_to: str  # the dial whose death stands for that kill
    _lock: threading.Lock
    __slots__ = (
        "_accepted",
        "_buried",
        "_charged_to",
        "_content_on",
        "_judged",
        "_killed",
        "_lock",
        "_owing",
        "_pending",
        "_watched",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._pending = {}
        self._judged = deque(maxlen=_JUDGED_KEPT)
        self._content_on = ""
        self._killed = False
        self._watched = False
        self._accepted = 0
        self._owing = set()
        self._buried = UNNAMED
        self._charged_to = ""
        self._lock = threading.Lock()
        return self

    def content_sent(self, connection_id: str) -> None:
        """Note the dial a scene or a menu is being written on."""
        with self._lock:
            self._content_on = connection_id

    def carries_content(self, connection_id: str) -> bool:
        """Whether the dial was sent content, beyond its opening frames."""
        with self._lock:
            return self._content_on == connection_id

    @property
    def accepted(self) -> int:
        """How many content frames the Display has accepted."""
        with self._lock:
            return self._accepted

    def content_accepted(self) -> None:
        """Count a scene or a menu the Display accepted."""
        with self._lock:
            self._accepted += 1

    def display_down(self) -> None:
        """Note that the Display is down, and so holds no scene any more."""
        with self._lock:
            self._killed = True

    def display_killed(self, charged: DialRef) -> None:
        """Note the kill of the Display behind ``charged``, whose death stands."""
        with self._lock:
            self._killed = True
            self._buried = charged.process
            self._charged_to = charged.connection_id

    def buries(self, death: DialDeath) -> bool:
        """Whether the last kill already covers ``death``."""
        with self._lock:
            return death.repeats_the_kill_of(self._buried, self._charged_to)

    def death_left(self, connection_id: str) -> None:
        """Note that a listed dial has left a death."""
        with self._lock:
            if connection_id in self._pending:
                self._owing.add(connection_id)

    def owes(self, connection_id: str) -> bool:
        """Whether the listed dial has left a death."""
        with self._lock:
            return connection_id in self._owing

    def take_killed(self) -> bool:
        """Whether a Display went down since this was last asked."""
        with self._lock:
            killed, self._killed = self._killed, False
        return killed

    def watch(self) -> None:
        """Start noting stalls: the caller undertakes to release each one."""
        with self._lock:
            self._watched = True

    def note(self, dial: DialRef) -> None:
        """List a dial that ended unresponsive, unless it was judged already."""
        with self._lock:
            if self._watched and dial.connection_id not in self._judged:
                self._pending[dial.connection_id] = dial

    def pending(self) -> tuple[DialRef, ...]:
        """Return the dials still to judge, oldest first."""
        with self._lock:
            return tuple(self._pending.values())

    def holds(self, connection_id: str) -> bool:
        """Whether the dial is still to be judged."""
        with self._lock:
            return connection_id in self._pending

    def release(self, connection_id: str) -> None:
        """Drop a judged dial; whatever death it left may now be charged."""
        with self._lock:
            self._judged.append(connection_id)
            self._pending.pop(connection_id, None)
            self._owing.discard(connection_id)


@final
class DeathQueue:
    """Deaths not yet charged, oldest first."""

    _deaths: deque[DialDeath]
    _forgiven: deque[str]  # connection ids whose unresponsive death never happened
    _stalls: StallBook
    _lock: threading.Lock
    __slots__ = ("_deaths", "_forgiven", "_lock", "_stalls")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._deaths = deque()
        self._forgiven = deque(maxlen=_FORGIVEN_KEPT)
        self._stalls = StallBook()
        self._lock = threading.Lock()
        return self

    @property
    def stalls(self) -> StallBook:
        """The unjudged dials whose deaths this queue holds back."""
        return self._stalls

    def hold_for(self, stalls: StallBook) -> None:
        """Hold back the deaths of the dials listed in stalls."""
        self._stalls = stalls

    def queue(self, death: DialDeath) -> None:
        """Keep a death for the charger: never dropped, but never unnoticed."""
        with self._lock:
            if any(map(death.left_unresponsive_by, self._forgiven)):
                logger.info(
                    "dropped the forgiven death of dial %s (suspects: %s)",
                    death.connection_id,
                    sorted(death.suspects),
                )
                return
            if death.cause == "unresponsive":
                self._stalls.death_left(death.connection_id)
            self._deaths.append(death)
            waiting = len(self._deaths)
        if waiting > _PENDING_DEATHS_WARNING:
            logger.warning(
                "%d display deaths wait to be charged: is the replicator running?",
                waiting,
            )

    # PY-TS-14 OK: None is the normal answer that nothing is ready to charge.
    def take(self) -> DialDeath | None:
        """Hand over the oldest death not held back; each is handed over once."""
        with self._lock:
            for repeat in tuple(filter(self._stalls.buries, self._deaths)):
                self._deaths.remove(repeat)
                logger.info(
                    "dial %s ended with the killed display; its death is not "
                    "charged twice (suspects: %s)",
                    repeat.connection_id,
                    sorted(repeat.suspects),
                )
            for index, death in enumerate(self._deaths):
                held = death.cause == "unresponsive" and self._stalls.holds(
                    death.connection_id
                )
                if not held:
                    del self._deaths[index]
                    return death
            return None

    def withdraw(self, connection_id: str) -> tuple[DialDeath, ...]:
        """Remove, in place, the unresponsive deaths ``connection_id`` left.

        A dial the Hub gave up on as silent leaves a death before anyone knows
        what becomes of its display. Unless the display is killed or judged gone,
        that death never happened and must not be charged. Returns the deaths withdrawn,
        so the caller can say which scenes were forgiven.
        """
        with self._lock:
            self._forgiven.append(connection_id)
            left = tuple(filter(partial(_left_by, connection_id), self._deaths))
            for death in left:
                self._deaths.remove(death)
        return left

    def put_back(self, death: DialDeath) -> None:
        """Return a death whose charge failed to the head: it is charged next."""
        with self._lock:
            self._deaths.appendleft(death)
