"""LateDisplayGrace — wait out a Display that is late, reap one that is gone.

A write that moves no byte for ``D`` ends the dial as unresponsive. A Display whose
main thread is stalled (macOS delivers an application-name change to every AppKit
app, and each delivery blocks on LaunchServices) is alive and will read again;
killing it only starts a slow cold start that the same stall delays further. A
Display that is truly wedged never serves a handshake again, so the handshake tells
them apart: a new dial that reaches it proves the process is serving, and one that
never does within the grace proves it is not, and the Display is reaped.

A local Display that passes the handshake every time yet accepts no frame is waited
out like any late one until both bounds are met: ``LATE_VERDICT_LIMIT`` such verdicts
in a row and ``LATE_GRACE_SECONDS`` since the first of them. A busy Display serves
each new dial at once, so the count alone is spent in seconds. At both bounds it is
judged gone and reaped. A late verdict withdraws the death the silent dial queued,
since a busy Display is waited out, never counted as a death. A death stands only if
the Display is then killed, or if a stop lands after it was judged gone and before the
Hub could act.

A Display on another host is not judged. The Hub cannot kill it, so a charge would
only block scenes: its silent dial is dropped and the death forgiven at once, however
long it hangs. One that ends the dial itself has crashed, and is charged elsewhere
like any other. One that falls silent first and crashes later is charged to no scene,
since the Hub had already ended the dial.

Progress ends a run: the Display accepting any content frame, a scene or a menu,
since the last late verdict. A write the kernel buffered, a new handshake and the
opening frames of a new dial prove nothing. A stall counts whoever
found it, the failed push or the keepalive: each is listed in the
:class:`~punt_lux.hub.death_queue.StallBook` and its death is held until judged here.

A run and a kill are each about one Display process, named by the dial's peer. A
verdict on a dial to another process starts a new run, and a process that replaced
the stalled one is left alone, whether or not it serves the Hub. Where the operating
system names no process for the stalled dial, nothing shows the owner of the socket to
be a replacement, so it is stopped like the stalled one, and a wait that begins
``LATE_RUN_IDLE_SECONDS`` after the last late verdict starts a new run.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.hub.death_queue import StallBook
from punt_lux.hub.dial_ref import UNNAMED, DisplayProcess
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.reconnect_wait import ReconnectWait

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.replicator_ports import (
        ClientProvider,
        DisplayLifecycle,
        DisplayProbe,
    )
    from punt_lux.hub.respawn_backoff import RespawnBackoff

logger = logging.getLogger(__name__)

__all__ = [
    "GRACE_CONNECT_SECONDS",
    "LATE_GRACE_SECONDS",
    "LATE_RUN_IDLE_SECONDS",
    "LATE_VERDICT_LIMIT",
    "LateDisplayGrace",
]

# Long enough to outlast the Display's cold start under a notification storm (the
# first paint took 50 s while one ran), short enough that a wedged Display is still
# reaped within the minute.
LATE_GRACE_SECONDS = 60.0
# How many late verdicts in a row, with no clean cycle between, it takes (along with
# LATE_GRACE_SECONDS) to judge gone a Display that serves handshakes but drains nothing.
LATE_VERDICT_LIMIT = 3
# A run ends when a wait begins this long after its last verdict. A stuck Display is
# pushed to again within seconds, or within the replicator's 120 s disconnected delay
# when it refuses at push time, so a longer quiet means this is not the same stall.
LATE_RUN_IDLE_SECONDS = 180.0
_POLL_SECONDS = 1.0
# A redial inside the grace blocks for at most this long, so a stop is noticed
# within about a second rather than the dial's default five.
GRACE_CONNECT_SECONDS = 1.0
# A stalled Display brings a verdict every second or two; this paces what is said.
_LOG_EVERY_SECONDS = 10.0
# The send's own time limit is ~2 s (SO_SNDTIMEO); give reap the same budget.
_REAP_TIMEOUT = 2.0


@dataclass(frozen=True, slots=True)
class _Handshake:
    """What the redials during the grace found."""

    verdict: Literal["serving", "gone", "stopped"]
    attempts: int
    last_error: str  # the last refusal, or "" when no redial was refused
    generation: int  # the reconnect generation the reap is judged against
    # PY-TS-14 OK: None is a wait no redial was served in.
    probe: DisplayProbe | None = None

    def reaches_replacement_of(self, stalled: DisplayProcess) -> bool:
        """Whether another process than ``stalled`` served the redial."""
        # An unnamed process cannot be replaced, so the probe is not asked.
        if self.probe is None or stalled.pid is None:
            return False
        return self.probe.dial.process.replaces(stalled)

    def refusal_reason(self) -> str:
        """Say why a Display that served no redial is gone."""
        return (
            f"no new dial after {self.attempts} attempts in "
            f"{LATE_GRACE_SECONDS:g}s (last: {self.last_error or 'none'})"
        )


@final
class _LateRun:
    """The late verdicts in a row on one Display: how many, and since when."""

    _count: int
    _is_said: bool  # whether the latest verdict's lines are logged
    _said_at: float  # monotonic time the run was last said; -inf before it was
    _since: float  # monotonic time of the first; meaningless while the count is zero
    _last: float  # monotonic time of the latest; meaningless while the count is zero
    _process: DisplayProcess  # whose run this is
    _mark: int  # content accepted when the latest stall was taken up
    __slots__ = (
        "_count",
        "_is_said",
        "_last",
        "_mark",
        "_process",
        "_said_at",
        "_since",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._count = 0
        self._since = 0.0
        self._last = 0.0
        self._process = UNNAMED
        self._mark = 0
        self._is_said = False
        self._said_at = float("-inf")
        return self

    @property
    def count(self) -> int:
        """Return how many late verdicts the run holds."""
        return self._count

    def level(self, spoken: int) -> int:
        """Return ``spoken`` if the latest verdict is to be said, else DEBUG."""
        return spoken if self._is_said else logging.DEBUG

    def pace(self) -> None:
        """Decide, as a verdict begins, whether its lines are said."""
        now = time.monotonic()
        self._is_said = now - self._said_at >= _LOG_EVERY_SECONDS
        if self._is_said:
            self._said_at = now

    def add(self) -> None:
        """Count one late verdict; the first starts the clock."""
        self._last = time.monotonic()
        if not self._count:
            self._since = self._last
        self._count += 1

    def forget(self) -> None:
        """End the run; the next verdict is said at once."""
        self._count = 0
        self._process = UNNAMED
        self._said_at = float("-inf")

    def take_up(self, process: DisplayProcess, accepted: int) -> None:
        """Take up a stall of ``process``, ending a run that is not about it.

        Asked as a wait begins, so the time a Display spends refusing inside the
        wait is not counted as quiet.
        """
        is_idle = time.monotonic() - self._last >= LATE_RUN_IDLE_SECONDS
        if is_idle or process.replaces(self._process) or self.is_behind(accepted):
            self.forget()
        if process.pid is not None:
            self._process = process
        self._mark = accepted

    def is_behind(self, accepted: int) -> bool:
        """Whether content has been accepted since the latest stall."""
        return accepted > self._mark

    def is_spent(self) -> bool:
        """Return whether the run has reached both the count and the time bound."""
        return (
            self._count >= LATE_VERDICT_LIMIT
            and time.monotonic() - self._since >= LATE_GRACE_SECONDS
        )

    def reason(self) -> str:
        """Say why a Display whose run is spent is gone."""
        return (
            f"answered a new dial {self._count} times in a row "
            f"over {time.monotonic() - self._since:.0f}s but accepted no frame"
        )


@final
class LateDisplayGrace:
    """Own what happens to the Display behind an unresponsive dial."""

    _clients: ClientProvider
    _lifecycle: DisplayLifecycle
    _run: _LateRun
    _stalls: StallBook
    _kill_reason: str
    __slots__ = ("_clients", "_kill_reason", "_lifecycle", "_run", "_stalls")

    def __new__(
        cls,
        clients: ClientProvider,
        lifecycle: DisplayLifecycle,
    ) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._lifecycle = lifecycle
        self._run = _LateRun()
        self._stalls = StallBook()
        self._kill_reason = ""
        return self

    def watch(self, stalls: StallBook) -> None:
        """Take on every dial ``stalls`` lists from now on."""
        stalls.watch()
        self._stalls = stalls

    def judge_stalls(self, respawn: RespawnBackoff) -> None:
        """Judge each listed dial, skipping those a kill has since settled."""
        for dial in self._stalls.pending():
            if self._stalls.holds(dial.connection_id):
                self.wait_out_or_reap(dial, respawn)

    def observe_progress(self) -> None:
        """End an open run if the Display has accepted content since."""
        if self._run.count and self._run.is_behind(self._stalls.accepted):
            self._run.forget()

    def wait_out_or_reap(self, dial: DialRef, respawn: RespawnBackoff) -> None:
        """Wait out or reap the Display behind ``dial``, which the caller retired.

        ``respawn`` paces the reap: it is the caller's, so the caller also relaxes it.

        Only a dial recorded ``unresponsive`` is acted on: any other end says nothing
        about a Display that stalled. The retired
        dial makes the redial genuinely new, and the connection that succeeds stays
        current, so the caller's own redial reuses it. A Hub that is stopping reaps
        nothing: the wait ends at once and the Display is left as it is, and so is a
        Display that reconnected on its own while the decision was being made. One
        line, at the point of the decision, says what was decided, why, and what
        became of the death the silent dial queued. Whatever happens, the dial is
        released from the stall book, so no death stays held.
        """
        try:
            self._judge(dial, respawn)
        finally:
            self._stalls.release(dial.connection_id)

    def _judge(self, dial: DialRef, respawn: RespawnBackoff) -> None:
        """Decide about one stalled dial."""
        if dial.ended != "unresponsive":
            return
        if not dial.reaches_local_display():
            self._drop_remote(dial)
            return
        self._run.take_up(dial.process, self._stalls.accepted)
        self._run.pace()
        logger.log(
            self._run.level(logging.WARNING),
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
        if found.reaches_replacement_of(dial.process):
            self._leave_replaced(dial)
            return
        counted = found.verdict == "serving"
        if counted:
            if self._is_late(dial):
                return
            why = self._run.reason()
        else:
            why = found.refusal_reason()
        since_gen = found.generation
        reconnects = self._clients.reconnects
        delay = respawn.current_delay
        # The pause is the delay a kill would be paced by; only a kill that happens
        # advances it, so a decision that is abandoned costs the next one nothing.
        logger.warning("display judged gone: %s; killing it in %gs", why, delay)
        reconnects.wait_for_reconnect(ReconnectWait(since_gen, delay))
        # Whether to kill is decided inside the kill's own lock, so a stop or a
        # reconnect that lands after the checks above is still seen.
        self._kill_reason = ""
        try:
            self._act(
                dial,
                respawn,
                lambda: self._abandon(dial, since_gen, why, counted=counted),
            )
        finally:
            self._kill_reason = ""

    def _drop_remote(self, dial: DialRef) -> None:
        """Forgive the silent dial to another host, saying so at the run's pace."""
        self._run.pace()
        self._clients.forgive(dial)
        self._left(
            self._run.level(logging.WARNING),
            "display on another host did not answer",
            "forgiven",
        )

    def _leave_replaced(self, dial: DialRef) -> None:
        """Leave a new Display be: the stalled one is gone, and nobody judged it."""
        self._run.forget()
        self._clients.forgive(dial)
        self._left(logging.INFO, "display was restarted", "forgiven")

    def _act(
        self, dial: DialRef, respawn: RespawnBackoff, abandon: Callable[[], bool]
    ) -> None:
        """Kill the stalled Display unless it is spared, and settle the death.

        It is spared when the socket's owner replaced it, or when ``abandon`` says so.

        A Display that is killed, or found not running, holds no scene any more: the
        one death stands. A kill that raised or was declined leaves a Display that
        may live on holding every scene, which each later kill would charge again, so
        that death is forgiven. ``abandon`` settles it itself when it leaves the
        Display be.
        """
        answers: list[bool] = []

        def asked(owner: int) -> bool:
            answers.append(self._leaves_replacement(dial, owner) or abandon())
            return answers[-1]

        is_spared = True  # until the reap returns: one that raised killed nothing
        try:
            is_killed = self._lifecycle.reap_unless(asked, _REAP_TIMEOUT)
            is_spared = not is_killed and answers == [False]
        finally:
            if is_spared and not self._clients.reconnects.stopping:
                self._clients.forgive(dial)
                self._left(logging.WARNING, "the kill did not happen", "forgiven")
        if is_spared or answers == [True]:
            return
        self._note_down(dial, respawn, is_killed=is_killed)
        self._forgive_others(dial)

    def _note_down(
        self, dial: DialRef, respawn: RespawnBackoff, *, is_killed: bool
    ) -> None:
        """Record and say that the Display is down: killed, or not running."""
        is_owed = self._stalls.owes(dial.connection_id)
        fate = "death charged" if is_owed else "no death to charge"
        if is_killed:
            respawn.note_respawn()
            self._stalls.display_killed(dial)
            logger.warning("display terminated: %s; %s", self._kill_reason, fate)
            return
        self._run.forget()
        self._stalls.display_down()
        logger.warning("display was not running when to be killed; %s", fate)

    def _leaves_replacement(self, dial: DialRef, owner: int) -> bool:
        """Leave the socket's ``owner`` be if it replaced the stalled process.

        Asked before any redial, since a replacement may refuse this Hub.
        """
        is_replacement = DisplayProcess(owner).replaces(dial.process)
        if is_replacement:
            self._leave_replaced(dial)
        return is_replacement

    def _abandon(
        self, dial: DialRef, since_gen: int, why: str, *, counted: bool
    ) -> bool:
        """Decide, under the reap's lock, whether to leave the Display be.

        A stop abandons the kill and keeps the death. A Display judged gone that
        served a dial since ``since_gen`` is left and forgiven. Otherwise one last
        redial: a Display that accepts on it has progressed and is left. One judged
        gone that only serves it is a late verdict like any other. A run already
        spent is killed whatever it serves, since a new handshake is not progress.

        This runs under ``DisplayPaths``' spawn lock and takes the ``ClientRegistry``
        lock and the connection's state lock, which see its docstring for.
        ``counted`` says the verdict that brought it here was already counted, so
        the last redial, which is the same Display answering again, does not count
        it twice.
        """
        if self._interrupted(dial, since_gen, counted=counted):
            return True
        try:
            probe = self._clients.asks(GRACE_CONNECT_SECONDS)
            accepted = self._has_accepted(probe, GRACE_CONNECT_SECONDS)
        except (DisplayNotConnectedError, OSError) as exc:
            # A stop that landed while the redial blocked is read again before the
            # kill: the latch was clear when it began.
            if self._interrupted(dial, since_gen, counted=counted):
                return True
            self._kill(f"{why}; last redial failed: {exc}")
            return False
        # The redial moved the generation itself, so only a stop can interrupt now.
        if self._interrupted(dial, since_gen, counted=True):
            return True
        if probe.dial.process.replaces(dial.process):
            self._leave_replaced(dial)
            return True
        if accepted:
            self._run.forget()
            self._clients.forgive(dial)
            self._left(logging.INFO, "display accepted a frame", "forgiven")
            return True
        return self._leave_if_late(dial, probe, counted=counted)

    def _leave_if_late(
        self, dial: DialRef, probe: DisplayProbe, *, counted: bool
    ) -> bool:
        """Leave a Display that served the last redial only if it is still late."""
        if not counted and self._is_late(dial):
            return True
        # The dial the last redial opened is current and owes nothing: killed under
        # it, it would end as the display's and charge the stalled dial's suspects a
        # second time. Retired as the Hub's, they stay carried, and the unresponsive
        # death kept for this incident is the one charge.
        self._clients.drop(probe.dial)
        self._kill(self._run.reason())
        return False

    def _has_accepted(self, probe: DisplayProbe, wait: float) -> bool:
        """Whether the Display has accepted content since the stall, or does in time.

        Only a dial sent content is waited on: any other owes its opening frames,
        which prove nothing.
        """
        if self._stalls.carries_content(probe.dial.connection_id):
            probe.await_acks(wait)
        return self._run.is_behind(self._stalls.accepted)

    def _interrupted(self, dial: DialRef, since_gen: int, *, counted: bool) -> bool:
        """Leave the Display be if a stop, or for a gone one a reconnect, landed.

        Read as one snapshot: a stop keeps the death (the Display was judged gone and
        the Hub is going away before it could act); a reconnect forgives it when the
        Display was judged for serving nothing, since it has now served a dial.
        """
        match self._clients.reconnects.interruption(since_gen):
            case "stopping":
                self._left(logging.INFO, "hub stopping", "kept")
            case "reconnected" if not counted:
                self._clients.forgive(dial)
                self._left(logging.INFO, "display reconnected", "forgiven")
            case _:
                return False
        return True

    def _forgive_others(self, killed: DialRef) -> None:
        """Settle the other stalls of the Display just killed: one kill, one charge."""
        for other in self._stalls.pending():
            if other.connection_id != killed.connection_id:
                self._clients.forgive(other)
                self._stalls.release(other.connection_id)

    def _kill(self, why: str) -> None:
        """Record the decision to kill; the log waits for the kill to succeed."""
        self._run.forget()
        self._kill_reason = why

    @staticmethod
    def _left(level: int, why: str, fate: str) -> None:
        """Log the decision to leave the Display running, why, and the death's fate."""
        logger.log(level, "display left running: %s; death %s", why, fate)

    def _is_late(self, dial: DialRef) -> bool:
        """Count a late verdict; whether the Display is still to be waited out.

        A Display that serves a handshake but accepts no frame, verdict after verdict
        for the whole grace, is not late: false then, and its death stays charged.
        """
        self._run.add()
        if self._run.is_spent():
            return False
        self._clients.forgive(dial)
        self._left(
            self._run.level(logging.WARNING if self._run.count > 1 else logging.INFO),
            f"late, not wedged ({self._run.count} in a row)",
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
                probe = self._clients.asks(GRACE_CONNECT_SECONDS)
            except (DisplayNotConnectedError, OSError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                self._say_refused(attempts, last_error)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    deadline_gen = reconnects.reconnect_generation
                    return _Handshake("gone", attempts, last_error, deadline_gen)
                reconnects.wait_for_reconnect(
                    ReconnectWait(since_gen, min(_POLL_SECONDS, remaining))
                )
            else:
                served_at = reconnects.reconnect_generation
                return _Handshake("serving", attempts, last_error, served_at, probe)
        return _Handshake(
            "stopped", attempts, last_error, reconnects.reconnect_generation
        )

    def _say_refused(self, attempts: int, error: str) -> None:
        """Say the first refused redial if the opening line was paced away.

        A long wait must not pass unsaid.
        """
        if attempts == 1 and self._run.level(logging.INFO) == logging.DEBUG:
            logger.warning(
                "display refused a new dial (%s); redialing for up to %gs",
                error,
                LATE_GRACE_SECONDS,
            )
