"""CrossHostLeg -- the opt-in cross-host TLS listener, pumped by the connection loop."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.nonblocking import Nonblocking

if TYPE_CHECKING:
    import socket
    from collections.abc import Sequence

    from punt_lux.display.cross_host_pump import CrossHostPump

logger = logging.getLogger(__name__)

__all__ = ["CrossHostLeg"]

# A pending TLS handshake advances only when the leg is pumped, so a loop with a
# leg wakes this often even when no client socket is ready.
_PUMP_SECONDS = 0.05


@final
class CrossHostLeg:
    """Accepts pending TLS peers and hands back the ones whose handshake completed.

    ``pump`` runs at most once per loop pass -- the listener's pending-handshake
    self-bounding depends on that cadence -- and the loop admits each socket it
    returns as an ordinary client, where the identity gates hold it to the same
    verify, identify, content order the ``AF_UNIX`` leg follows (Invariant 1).

    A transport error accepting or pumping drops that pass's cross-host work and
    keeps serving: a wedged listen socket must never stop the same-host leg. The log
    fires only on the exceptional path, never per pass.
    """

    _listener: CrossHostPump
    __slots__ = ("_listener",)

    def __new__(cls, listener: CrossHostPump) -> Self:
        self = super().__new__(cls)
        self._listener = listener
        return self

    @property
    def wait_seconds(self) -> float:
        """The longest the loop may sleep with this leg pending."""
        return _PUMP_SECONDS

    def pump(self) -> Sequence[socket.socket]:
        """Accept and advance the listener once; return the newly verified sockets."""
        try:
            self._listener.accept_pending()
            ready = self._listener.pump_ready()
        except OSError as exc:
            logger.warning("cross-host accept/pump failed this pass: %s", exc)
            return ()
        for sock in ready:
            Nonblocking.set(sock)
        return ready

    def shutdown(self) -> None:
        """Close the listen socket and its pending peers."""
        self._listener.shutdown()
