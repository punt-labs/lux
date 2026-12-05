"""SuspectBook -- the scenes a display may still hold from dials that ended before.

A display keeps a departed dial's scenes installed, so a scene left unacked when the
Hub, or the keepalive, ended a dial can still crash the display on the next one. The
book carries those scenes from dial to dial and decides, as each dial settles, who is
a suspect of the death it leaves, and keeps each death until the replicator takes it:

- a dial the Hub ended charges nothing; what it still owed is carried;
- a dial the display ended charges what it owed together with the carried scenes, and
  the book is then empty;
- a dial the keepalive or the probe gave up on charges the same, and carries it too,
  since the display may outlive the dial.

An ack read on a dial clears what earlier dials carried, because the display acks only
after a swap that completed every scene it already held. The deaths wait in order and
are never dropped, since a dropped death is a scene never charged (see
:class:`~punt_lux.hub.death_queue.DeathQueue`).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.death_queue import DeathQueue
from punt_lux.hub.dial_death import DialDeath

if TYPE_CHECKING:
    from punt_lux.hub.settlement import Settlement
    from punt_lux.wire.model.ids import SceneId

logger = logging.getLogger(__name__)

__all__ = ["SuspectBook"]


@final
class SuspectBook:
    """Carry suspects across dials; turn each settled dial into its death, if any.

    Not thread-safe: the connection settles dials one at a time under its state lock.
    """

    _carried: frozenset[SceneId]
    _deaths: DeathQueue  # not yet charged, oldest first
    _handed_over: bool  # the queue went to its one charger
    __slots__ = ("_carried", "_deaths", "_handed_over")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._carried = frozenset()
        self._deaths = DeathQueue()
        self._handed_over = False
        return self

    @property
    def carried(self) -> frozenset[SceneId]:
        """The scenes earlier dials left behind and no ack has cleared."""
        return self._carried

    def hand_over(self) -> DeathQueue:
        """Hand the queue of deaths to its one charger; raises on a second ask.

        No second part of the Hub may take a death out from under the charger.
        """
        if self._handed_over:
            msg = "the display's deaths were already handed to a charger"
            raise ValueError(msg)
        self._handed_over = True
        return self._deaths

    def forgive(self, connection_id: str) -> None:
        """Withdraw the death an unresponsive dial left, because its display was late.

        Its owed scenes stay carried to the next dial, as for a dial the Hub ended: an
        ack there clears them, and a display that dies holding them is charged then.
        """
        withdrawn = self._deaths.withdraw(connection_id)
        logger.info(
            "forgave %d unresponsive death(s) of dial %s (suspects: %s)",
            len(withdrawn),
            connection_id,
            sorted({scene for death in withdrawn for scene in death.suspects})
            or "none",
        )

    def settle(
        self, settlement: Settlement, endpoint: str, connection_id: str = ""
    ) -> None:
        """Account for one dial that has ended; queue the death it leaves, if any.

        No death is queued when the Hub ended the dial (its owed scenes are carried
        instead), or when neither the dial nor the book holds a suspect.
        """
        owed = frozenset(settlement.owed)
        earlier: frozenset[SceneId] = frozenset() if settlement.acked else self._carried
        if settlement.cause == "hub":
            self._carried = earlier | owed
            return
        suspects: frozenset[SceneId] = owed | earlier
        self._carried = suspects if settlement.cause == "unresponsive" else frozenset()
        if suspects:
            self._deaths.queue(
                DialDeath(suspects, endpoint, settlement.cause, connection_id)
            )
