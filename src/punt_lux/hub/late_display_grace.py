"""LateDisplayGrace — wait out a Display that is late, reap one that is gone.

A write that moves no byte for ``D`` ends the dial as unresponsive. A Display whose
main thread is stalled (macOS delivers an application-name change to every AppKit
app, and each delivery blocks on LaunchServices) is alive and will read again;
killing it only starts a slow cold start that the same stall delays further. A
Display that is truly wedged never serves a handshake again, so the handshake tells
them apart: a new dial that reaches it proves the process is serving, and one that
never does within the grace proves it is not, and the Display is reaped.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.reconnect_wait import ReconnectWait

if TYPE_CHECKING:
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.replicator_ports import ClientProvider, DisplayLifecycle
    from punt_lux.hub.respawn_backoff import RespawnBackoff

logger = logging.getLogger(__name__)

type _Verdict = Literal["serving", "gone", "stopped"]

__all__ = ["LATE_GRACE_SECONDS", "LateDisplayGrace"]

# Long enough to outlast the Display's cold start under a notification storm (the
# first paint took 50 s while one ran), short enough that a wedged Display is still
# reaped within the minute.
LATE_GRACE_SECONDS = 60.0
_POLL_SECONDS = 1.0
# The send's own time limit is ~2 s (SO_SNDTIMEO); give reap the same budget.
_REAP_TIMEOUT = 2.0


@final
class LateDisplayGrace:
    """Own what happens to the Display behind an unresponsive dial."""

    _clients: ClientProvider
    _lifecycle: DisplayLifecycle
    __slots__ = ("_clients", "_lifecycle")

    def __new__(
        cls,
        clients: ClientProvider,
        lifecycle: DisplayLifecycle,
    ) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._lifecycle = lifecycle
        return self

    def wait_out_or_reap(self, dial: DialRef, respawn: RespawnBackoff) -> None:
        """Wait out or reap the Display behind ``dial``, which the caller retired.

        ``respawn`` paces the reap: it is the caller's, so the caller also relaxes it.

        Only a dial recorded ``unresponsive`` to a Display on this host is acted on:
        any other end says nothing about a local Display that stalled. The retired
        dial makes the redial genuinely new, and the connection that succeeds stays
        current, so the caller's own redial reuses it. A Hub that is stopping reaps
        nothing: the wait ends at once and the Display is left as it is.
        """
        if dial.ended != "unresponsive" or not dial.reaches_local_display():
            return
        logger.info(
            "display did not answer dial %r (ended %s); waiting up to %gs for it "
            "to serve a new one before terminating it",
            dial,
            dial.ended,
            LATE_GRACE_SECONDS,
        )
        verdict = self._await_handshake()
        if verdict == "serving":
            logger.info("display answered a new dial: late, not wedged")
            return
        if verdict == "stopped":
            logger.info("hub stopping during the grace wait; display left running")
            return
        logger.warning(
            "display served no new dial after an unanswered push (dial ended %s);"
            " terminating it",
            dial.ended,
        )
        reconnects = self._clients.reconnects
        since_gen = reconnects.reconnect_generation
        reconnects.wait_for_reconnect(ReconnectWait(since_gen, respawn.note_respawn()))
        if reconnects.stopping:  # a stop during the pause: leave the Display be
            logger.info("hub stopping during the respawn pause; display left running")
            return
        if reconnects.reconnect_generation > since_gen:  # it came back on its own
            logger.info("display reconnected during the respawn pause; not reaping")
            return
        self._lifecycle.reap(_REAP_TIMEOUT)

    def _await_handshake(self) -> _Verdict:
        """Redial until the Display serves, the grace runs out, or the Hub stops.

        A redial that times out in its declare send is an ``OSError``: the Display is
        still late, so it is another miss, not a failure of the wait. The waits are
        on the registry's reconnect signal, which a stop wakes at once.
        """
        reconnects = self._clients.reconnects
        deadline = time.monotonic() + LATE_GRACE_SECONDS
        while not reconnects.stopping:
            since_gen = reconnects.reconnect_generation
            try:
                self._clients.asks()
            except (DisplayNotConnectedError, OSError):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return "gone"
                reconnects.wait_for_reconnect(
                    ReconnectWait(since_gen, min(_POLL_SECONDS, remaining))
                )
            else:
                return "serving"
        return "stopped"
