"""Shared display-connection recovery timing, tied so one cannot outrun the other.

Two mechanisms cooperate to survive a dropped display connection: luxd's
keepalive (``DisplayLiveness``) reconnects, and the display's interaction buffer
(``PendingInteractions``) holds clicks until it does. They live in different
processes but must agree on one invariant: the buffer must hold an interaction at
least as long as the keepalive's worst-case reconnect, or a click is compensated
away just before the reconnect that would have delivered it. The invariant covers a
link whose drop the Hub notices at its next probe: one on one machine, or one closed
or reset. A direct link that falls silent is kept for its :class:`LinkPatience`, far
longer than the buffer holds, so a click can be given up before such a redial.

``ConnectionTiming`` is the single home for that timing so the invariant is
structural, not a comment two files apart: the buffer bound is *derived* from the
keepalive cadence, so tuning the cadence grows the bound with it and neither can
be edited without the other following.
"""

from __future__ import annotations

import ssl
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    import socket

__all__ = ["CONNECTION_TIMING", "ConnectionTiming", "LinkPatience"]

# Past the 30 s the operating system takes to declare a vanished TCP peer dead,
# and early enough that a silent one is redialled within 35 s.
_DIRECT_PATIENCE_SECONDS = 31.0


@final
class LinkPatience:
    """How long one link is given before Lux calls its peer dead.

    A direct link crosses a network that can stop carrying traffic and resume, so
    no limit of Lux's that ends it is shorter than the operating system's own. A
    link on one machine keeps every limit as it is.
    """

    _floor: float  # no ending limit is shorter; zero leaves each as it is
    __slots__ = ("_floor",)

    def __new__(cls, floor: float = 0.0) -> Self:
        self = super().__new__(cls)
        self._floor = floor
        return self

    @classmethod
    def over(cls, sock: socket.socket) -> Self:
        """Return the patience of the link ``sock`` carries: direct when TLS."""
        is_direct = isinstance(sock, ssl.SSLSocket)
        return cls(_DIRECT_PATIENCE_SECONDS if is_direct else 0.0)

    @property
    def is_patient(self) -> bool:
        """Whether this link outlasts a pause in its network."""
        return self._floor > 0

    def stretch(self, limit: float) -> float:
        """Return the seconds this link is given where ``limit`` would end it."""
        return max(limit, self._floor)


@final
@dataclass(frozen=True, slots=True)
class ConnectionTiming:
    """The keepalive cadence and the buffer bound derived from it.

    The keepalive pings every ``keepalive_interval`` and waits ``ping_timeout``
    for each pong; the buffer must outlive the worst-case reconnect those imply.
    ``interaction_max_age`` is computed, never set, so the buffer bound can never
    silently fall below the reconnect it must cover.
    """

    keepalive_interval: float = 2.0
    ping_timeout: float = 1.0
    # Extra hold beyond the reconnect worst case, covering the DisplayLink
    # send-lock stack that can serialize a ping behind an in-flight send and push
    # a real reconnect past the nominal worst case.
    hold_margin: float = 2.5

    @property
    def reconnect_worst_case(self) -> float:
        """Longest time from a drop the probe can see to a re-registered client.

        A direct link gone silent is not such a drop until its patience runs out.
        Up to one interval elapses before the probe that notices the drop, then
        the failed ping and the reconnect ping each cost up to one ping timeout.
        """
        return self.keepalive_interval + 2 * self.ping_timeout

    @property
    def interaction_max_age(self) -> float:
        """How long the display holds a click so a reconnect can still deliver it."""
        return self.reconnect_worst_case + self.hold_margin

    @property
    def hold_backstop(self) -> float:
        """How long the display waits on the buffer before it stops holding a toggle.

        Strictly longer than ``interaction_max_age``: a toggle the buffer still
        holds is neither sent nor evicted yet, and the buffer notices its own bound
        only on the next flush, so the backstop leaves one keepalive interval.
        """
        return self.interaction_max_age + self.keepalive_interval


# The one shared instance both tiers read: luxd's keepalive for its cadence, the
# display's buffer for its hold bound.
CONNECTION_TIMING = ConnectionTiming()
