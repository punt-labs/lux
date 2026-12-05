"""LateDisplayGrace — wait out a Display that is late, reap one that is gone.

A write that moves no byte for ``D`` ends the dial as unresponsive. A Display whose
main thread is stalled (macOS delivers an application-name change to every AppKit
app, and each delivery blocks on LaunchServices) is alive and will read again;
killing it only starts a slow cold start that the same stall delays further. A
Display that is truly wedged never serves a handshake again, so the handshake tells
them apart: a new dial that reaches it proves the process is serving, and one that
never does within the grace proves it is not, and the Display is reaped.

A Display that passes the handshake every time yet never drains a push is not late:
after ``LATE_VERDICT_LIMIT`` such verdicts in a row it is judged gone and reaped
too. A late verdict withdraws the death the silent dial queued, since a busy
Display is waited out, never counted as a death; a Display that is reaped keeps it.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.reconnect_wait import ReconnectWait

if TYPE_CHECKING:
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.replicator_ports import ClientProvider, DisplayLifecycle
    from punt_lux.hub.respawn_backoff import RespawnBackoff

logger = logging.getLogger(__name__)

__all__ = [
    "GRACE_CONNECT_SECONDS",
    "LATE_GRACE_SECONDS",
    "LATE_VERDICT_LIMIT",
    "LateDisplayGrace",
]

# Long enough to outlast the Display's cold start under a notification storm (the
# first paint took 50 s while one ran), short enough that a wedged Display is still
# reaped within the minute.
LATE_GRACE_SECONDS = 60.0
# How many late verdicts in a row, with no clean cycle between, make a Display that
# serves handshakes but cannot drain a push gone.
LATE_VERDICT_LIMIT = 3
_POLL_SECONDS = 1.0
# A redial inside the grace blocks for at most this long, so a stop is noticed
# within about a second rather than the dial's default five.
GRACE_CONNECT_SECONDS = 1.0
# The send's own time limit is ~2 s (SO_SNDTIMEO); give reap the same budget.
_REAP_TIMEOUT = 2.0


@dataclass(frozen=True, slots=True)
class _Handshake:
    """What the redials during the grace found."""

    verdict: Literal["serving", "gone", "stopped"]
    attempts: int
    last_error: str  # the last refusal, or "" when no redial was refused
    generation: int  # the reconnect generation the reap is judged against


@final
class LateDisplayGrace:
    """Own what happens to the Display behind an unresponsive dial."""

    _clients: ClientProvider
    _lifecycle: DisplayLifecycle
    _late_verdicts: int
    _kill_reason: str
    __slots__ = ("_clients", "_kill_reason", "_late_verdicts", "_lifecycle")

    def __new__(
        cls,
        clients: ClientProvider,
        lifecycle: DisplayLifecycle,
    ) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._lifecycle = lifecycle
        self._late_verdicts = 0
        self._kill_reason = ""
        return self

    def clear_late_verdicts(self) -> None:
        """Forget the late verdicts in a row: a clean cycle drained a push."""
        self._late_verdicts = 0

    def wait_out_or_reap(self, dial: DialRef, respawn: RespawnBackoff) -> None:
        """Wait out or reap the Display behind ``dial``, which the caller retired.

        ``respawn`` paces the reap: it is the caller's, so the caller also relaxes it.

        Only a dial recorded ``unresponsive`` to a Display on this host is acted on:
        any other end says nothing about a local Display that stalled. The retired
        dial makes the redial genuinely new, and the connection that succeeds stays
        current, so the caller's own redial reuses it. A Hub that is stopping reaps
        nothing: the wait ends at once and the Display is left as it is, and so is a
        Display that reconnected on its own while the decision was being made. One
        line, at the point of the decision, says what was decided, why, and what
        became of the death the silent dial queued.
        """
        if dial.ended != "unresponsive" or not dial.reaches_local_display():
            return
        logger.warning(
            "display did not answer dial %r (ended %s); waiting up to %gs for it "
            "to serve a new one",
            dial,
            dial.ended,
            LATE_GRACE_SECONDS,
        )
        found = self._await_handshake()
        if found.verdict == "stopped":
            # A Display nobody judged is never charged.
            self._clients.forgive(dial)
            self._left(logging.INFO, "hub stopping during the grace wait", "forgiven")
            return
        counted = found.verdict == "serving"
        if counted:
            if self._is_late(dial):
                return
            why = self._limit_reason()
        else:
            why = (
                f"no new dial after {found.attempts} attempts in "
                f"{LATE_GRACE_SECONDS:g}s (last: {found.last_error or 'none'})"
            )
        since_gen = found.generation
        reconnects = self._clients.reconnects
        # The pacing is read here but recorded only once a reap really terminates
        # the Display: a reconnect during this wait leaves the backoff unadvanced.
        reconnects.wait_for_reconnect(ReconnectWait(since_gen, respawn.current_delay))
        # Whether to kill is decided inside the kill's own lock, so a stop or a
        # reconnect that lands after the checks above is still seen.
        self._kill_reason = ""
        try:
            terminated = self._lifecycle.reap_unless(
                lambda: self._abandon(dial, since_gen, why, counted=counted),
                _REAP_TIMEOUT,
            )
            if terminated:  # said once the kill has succeeded, never before
                respawn.note_respawn()
                logger.warning(
                    "display terminated: %s; death charged", self._kill_reason
                )
            elif self._kill_reason:
                # The owner changed under the reap: nothing was signalled.
                self._left(
                    logging.WARNING,
                    f"owner changed before the kill ({self._kill_reason})",
                    "kept",
                )
        finally:
            self._kill_reason = ""

    def _abandon(
        self, dial: DialRef, since_gen: int, why: str, *, counted: bool
    ) -> bool:
        """Decide, under the reap's lock, whether to leave the Display be.

        A reconnect past ``since_gen`` means a Display served a dial, so its death is
        forgiven; a stop abandons the kill and keeps the death. Otherwise one last
        redial: a Display that woke during the pause serves it, and is left be as a
        late verdict like any other, so one that never drains still reaches the
        bound and is killed. A redial that fails goes ahead to the kill, and the
        kill forgets the late verdicts in a row.

        This runs under ``DisplayPaths``' spawn lock and takes the ``ClientRegistry``
        lock and the connection's state lock, which see its docstring for. ``counted``
        says the verdict that brought it here was already counted, so the last
        redial, which is the same Display answering again, does not count it twice.
        """
        reconnects = self._clients.reconnects
        # One snapshot, so a reconnect and a stop cannot be read at different moments.
        advanced, stopping = reconnects.advanced_and_stopping(since_gen)
        if advanced or stopping:
            if stopping:
                # Judged gone, and the Hub is going away before it could act.
                self._left(logging.INFO, "hub stopping", "kept")
            else:
                self._clients.forgive(dial)  # a Display that served any dial
                self._left(logging.INFO, "display reconnected", "forgiven")
            return True
        try:
            probe = self._clients.asks(GRACE_CONNECT_SECONDS)
        except (DisplayNotConnectedError, OSError) as exc:
            # A stop that landed while the redial was blocked is seen before the kill
            # is decided: the death is kept and nothing is signalled.
            if reconnects.stopping:
                self._left(logging.INFO, "hub stopping during the last redial", "kept")
                return True
            self._kill(f"{why}; last redial failed: {exc}")
            return False
        if not counted and self._is_late(dial):
            return True
        # The dial this redial opened is current and owes nothing: killed under it,
        # it would end as the display's and charge the stalled dial's suspects a
        # second time. Retired as the Hub's, they stay carried, and the unresponsive
        # death kept for this incident is the one charge.
        self._clients.drop(probe.dial)
        if reconnects.stopping:
            self._left(logging.INFO, "hub stopping during the last redial", "kept")
            return True
        self._kill(self._limit_reason())
        return False

    def _kill(self, why: str) -> None:
        """Record the decision to kill; the log waits for the kill to succeed."""
        self._late_verdicts = 0
        self._kill_reason = why

    def _limit_reason(self) -> str:
        return (
            f"answered a new dial {self._late_verdicts} times in a row "
            "but drained no push"
        )

    @staticmethod
    def _left(level: int, why: str, fate: str) -> None:
        """Log the decision to leave the Display running, why, and the death's fate."""
        logger.log(level, "display left running: %s; death %s", why, fate)

    def _is_late(self, dial: DialRef) -> bool:
        """Count a late verdict; whether the Display is still to be waited out.

        A Display that serves a handshake but cannot drain a push, again and again,
        is not late: false at the bound, and its death stays charged.
        """
        self._late_verdicts += 1
        if self._late_verdicts >= LATE_VERDICT_LIMIT:
            return False
        self._clients.forgive(dial)
        self._left(
            logging.WARNING if self._late_verdicts > 1 else logging.INFO,
            f"late, not wedged ({self._late_verdicts} in a row)",
            "forgiven",
        )
        return True

    def _await_handshake(self) -> _Handshake:
        """Redial until the Display serves, the grace runs out, or the Hub stops.

        A redial that times out in its declare send is an ``OSError`` and one the
        Display refuses is a ``DisplayNotConnectedError``, a malformed Ready frame
        included: either way the Display is not serving yet, so it is another miss.
        Anything else is a defect in the Hub and propagates, so it never reads as a
        Display to kill. The waits are on the registry's reconnect signal, which a
        stop wakes at once. A served redial records the generation in the same step,
        so a reconnect after it is never folded into the snapshot; a Display judged
        gone is watched from the last failed redial, at the grace deadline.
        """
        reconnects = self._clients.reconnects
        deadline = time.monotonic() + LATE_GRACE_SECONDS
        attempts = 0
        last_error = ""
        while not reconnects.stopping:
            since_gen = reconnects.reconnect_generation
            attempts += 1
            try:
                self._clients.asks(GRACE_CONNECT_SECONDS)
            except (DisplayNotConnectedError, OSError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    deadline_gen = reconnects.reconnect_generation
                    if reconnects.stopping:  # a stop during the last redial
                        return _Handshake(
                            "stopped", attempts, last_error, deadline_gen
                        )
                    return _Handshake("gone", attempts, last_error, deadline_gen)
                reconnects.wait_for_reconnect(
                    ReconnectWait(since_gen, min(_POLL_SECONDS, remaining))
                )
            else:
                served_at = reconnects.reconnect_generation
                return _Handshake("serving", attempts, last_error, served_at)
        return _Handshake(
            "stopped", attempts, last_error, reconnects.reconnect_generation
        )
