"""LateDisplayGrace — wait out a late Display, reap a gone one, never reap on a stop."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Literal, Self, cast

import pytest

from punt_lux.hub.backoff_config import BackoffConfig
from punt_lux.hub.death_queue import StallBook
from punt_lux.hub.dial_death import DialDeath
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.late_display_grace import (
    GRACE_CONNECT_SECONDS,
    LATE_VERDICT_LIMIT,
    LateDisplayGrace,
)
from punt_lux.hub.respawn_backoff import RespawnBackoff
from punt_lux.hub.settlement import Settlement
from punt_lux.hub.suspect_book import SuspectBook
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model.ids import SceneId
from tests.dial_double import fake_dial

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.death_queue import DeathQueue
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.reconnect_wait import ReconnectWait
    from punt_lux.hub.replicator_ports import ClientProvider, DisplayLifecycle

_WEDGED = fake_dial("unresponsive")


def _ignore(_seconds: float) -> None:
    """A wait hook that does nothing."""


def _ignore_call() -> None:
    """A hook that does nothing."""


def _ignore_timeout(_timeout: float | None) -> None:
    """An ask hook that does nothing."""


class _Reconnects:
    """The stop-aware reconnect wait: a hook runs inside each wait."""

    stopping: bool
    generation: int
    waits: list[float]
    on_wait: Callable[[float], None]
    __slots__ = ("generation", "on_wait", "stopping", "waits")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.stopping = False
        self.generation = 0
        self.waits = []
        self.on_wait = _ignore
        return self

    @property
    def reconnect_generation(self) -> int:
        return self.generation

    def interruption(
        self, since_gen: int
    ) -> Literal["none", "reconnected", "stopping"]:
        if self.stopping:
            return "stopping"
        return "reconnected" if self.generation > since_gen else "none"

    def wait_for_reconnect(self, wait: ReconnectWait) -> bool:
        self.waits.append(wait.timeout)
        self.on_wait(wait.timeout)
        return False


class _Clients:
    """Serves a handshake or refuses one, as a Display that is late or wedged."""

    serving: bool
    refusals: list[Exception]
    reconnects: _Reconnects
    book: SuspectBook
    timeouts: list[float | None]
    on_ask: Callable[[float | None], None]
    connected: bool
    current: DialRef | None
    accepting: bool  # whether the Display accepts what a dial sends it
    pid: int | None  # the process a fresh dial reaches
    on_accept: Callable[[], None]
    __slots__ = (
        "accepting",
        "book",
        "connected",
        "current",
        "on_accept",
        "on_ask",
        "pid",
        "reconnects",
        "refusals",
        "serving",
        "timeouts",
    )

    def __new__(cls, *, serving: bool) -> Self:
        self = super().__new__(cls)
        self.serving = serving
        self.refusals = []
        self.reconnects = _Reconnects()
        self.book = SuspectBook()
        self.timeouts = []
        self.on_ask = _ignore_timeout
        self.connected = False
        self.current = None
        self.accepting = False
        self.pid = None
        self.on_accept = _ignore_call
        return self

    def await_acks(self, _timeout: float) -> bool:
        if self.accepting:
            self.on_accept()
        return self.accepting

    def forgive(self, dial: DialRef) -> None:
        self.book.forgive(dial.connection_id)

    @property
    def dial(self) -> DialRef:
        """The dial the last served ask is pinned to."""
        assert self.current is not None
        return self.current

    def drop(self, dial: DialRef) -> None:
        """Retire ``dial`` as the Hub's, if it is the current one: owed is carried."""
        if dial is self.current:
            self.current = None
            self.connected = False
            self.book.settle(Settlement((), False, "hub"), "pair-1", dial.connection_id)

    def replace_display(self, pid: int) -> None:
        """The window restarts: the next dial reaches another process."""
        self.pid = pid
        self.connected = False

    def asks(self, connect_timeout: float | None = None) -> object:
        self.timeouts.append(connect_timeout)
        self.on_ask(connect_timeout)
        if self.refusals:
            raise self.refusals.pop(0)
        if not self.serving:
            msg = "no handshake"
            raise DisplayNotConnectedError(msg)
        if not self.connected:  # a fresh connect, which the registry announces
            self.connected = True
            self.current = fake_dial(pid=self.pid)
            self.reconnects.generation += 1
        return self


class _Lifecycle:
    """Records reaps."""

    reaps: int
    before_abandon: Callable[[], None]
    on_kill: Callable[[], None]
    declines: bool
    owner: Callable[[], int]  # the process holding the socket
    __slots__ = ("before_abandon", "declines", "on_kill", "owner", "reaps")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.reaps = 0
        self.before_abandon = _ignore_call
        self.on_kill = _ignore_call
        self.declines = False
        self.owner = os.getpid
        return self

    def reap_unless(self, abandon: Callable[[int], bool], timeout: float = 2.0) -> bool:
        """Run the hook, then decide, as the real reap does under its lock.

        ``declines`` models an owner that changed, so nothing was signalled.
        """
        self.before_abandon()
        if abandon(self.owner()) or self.declines:
            return False
        self.reaps += 1
        self.on_kill()
        return True


class _Rig:
    """A grace over fakes, with a fake clock for its deadline."""

    clients: _Clients
    lifecycle: _Lifecycle
    grace: LateDisplayGrace
    respawn: RespawnBackoff
    clock: list[float]
    deaths: DeathQueue
    stalls: StallBook
    __slots__ = (
        "clients",
        "clock",
        "deaths",
        "grace",
        "lifecycle",
        "respawn",
        "stalls",
    )

    def __new__(cls, monkeypatch: pytest.MonkeyPatch, *, serving: bool) -> Self:
        self = super().__new__(cls)
        self.clock = [0.0]
        monkeypatch.setattr(
            "punt_lux.hub.late_display_grace.time",
            SimpleNamespace(monotonic=lambda: self.clock[0]),
        )
        self.clients = _Clients(serving=serving)
        self.deaths = self.clients.book.hand_over()
        self.lifecycle = _Lifecycle()
        self.lifecycle.on_kill = self._the_display_ends_its_current_dial
        self.lifecycle.owner = self._socket_owner
        self.respawn = RespawnBackoff(BackoffConfig(clock=lambda: 0.0))
        self.grace = LateDisplayGrace(
            cast("ClientProvider", self.clients),
            cast("DisplayLifecycle", self.lifecycle),
        )
        self.stalls = StallBook()
        self.grace.watch(self.stalls)
        self.deaths.hold_for(self.stalls)
        self.clients.on_accept = self.stalls.content_accepted
        return self

    def _socket_owner(self) -> int:
        """The process a fresh dial reaches; unnamed, any pid replaces nothing."""
        return self.clients.pid or os.getpid()

    def push_content(self) -> None:
        """Write a scene or a menu on the current dial, dialing if there is none."""
        self.clients.asks()
        self.stalls.content_sent(self.clients.dial.connection_id)

    def _the_display_ends_its_current_dial(self) -> None:
        """A killed Display ends the dial it is serving, as its own end."""
        current = self.clients.current
        if current is not None:
            self.clients.book.settle(
                Settlement((), False, "display"),
                "pair-1",
                current.connection_id,
                current.process,
            )

    def charged(self) -> list[DialDeath]:
        """Every death left in the queue, drained."""
        found: list[DialDeath] = []
        while (death := self.deaths.take()) is not None:
            found.append(death)
        return found

    def run(self, dial: DialRef = _WEDGED) -> None:
        if dial.ended == "unresponsive":  # listed as the connection lists it
            self.stalls.note(dial)
        self.grace.wait_out_or_reap(dial, self.respawn)

    def leave_death(self, dial: DialRef = _WEDGED) -> DeathQueue:
        """Queue the death a silent dial leaves, as the connection does on its drop."""
        self.clients.book.settle(
            Settlement((SceneId("s1"),), False, "unresponsive"),
            "pair-1",
            dial.connection_id,
            dial.process,
        )
        return self.deaths


@pytest.fixture(autouse=True)
def _no_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Display that refuses the handshake counts as gone at the first look."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 0.0)


@pytest.fixture
def wedged(monkeypatch: pytest.MonkeyPatch) -> _Rig:
    return _Rig(monkeypatch, serving=False)


@pytest.fixture
def late(monkeypatch: pytest.MonkeyPatch) -> _Rig:
    return _Rig(monkeypatch, serving=True)


def test_a_display_that_never_serves_is_paced_then_reaped(wedged: _Rig) -> None:
    wedged.clock[0] = 0.0
    wedged.run()
    assert wedged.lifecycle.reaps == 1
    assert wedged.clients.reconnects.waits[-1] == 1.0  # the pause before the reap


def test_a_display_that_answers_a_new_dial_is_late_and_left_alone(late: _Rig) -> None:
    late.run()
    assert (late.lifecycle.reaps, late.clients.reconnects.waits) == (0, [])


def test_a_display_that_answers_within_the_grace_is_left_alone(
    wedged: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)

    def wait(seconds: float) -> None:
        wedged.clock[0] += 10.0 * seconds
        if wedged.clock[0] >= 30.0:
            wedged.clients.serving = True  # the stall ended

    wedged.clients.reconnects.on_wait = wait
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_redial_that_fails_with_an_os_error_is_a_miss_not_a_crash(
    late: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    late.clients.refusals = [TimeoutError("declare send timed out")]
    late.run()
    assert late.lifecycle.reaps == 0


def test_a_stop_during_the_grace_wait_reaps_nothing(wedged: _Rig) -> None:
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert wedged.clients.reconnects.waits == [1.0]  # one grace poll, no pause


def test_a_stop_during_the_respawn_pause_reaps_nothing(wedged: _Rig) -> None:
    # The first look finds the Display gone at once, so the only wait is the pause.
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_reconnect_during_the_respawn_pause_reaps_nothing(wedged: _Rig) -> None:
    def reconnect(_seconds: float) -> None:
        wedged.clients.reconnects.generation += 1

    wedged.clients.reconnects.on_wait = reconnect
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_reconnect_before_the_last_failed_redial_is_already_judged_by_it(
    wedged: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A gone Display is watched from the grace deadline, with its last redial."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    waits: list[float] = []

    def reconnect_then_expire(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 1:  # inside the grace wait
            wedged.clients.reconnects.generation += 1
            wedged.clock[0] = 100.0  # and the grace is over

    wedged.clients.reconnects.on_wait = reconnect_then_expire
    wedged.run()
    assert wedged.lifecycle.reaps == 1


def test_a_dial_that_is_not_unresponsive_is_left_alone(wedged: _Rig) -> None:
    wedged.run(fake_dial("display"))
    assert (wedged.lifecycle.reaps, wedged.clients.reconnects.waits) == (0, [])


def test_a_remote_display_that_answers_a_new_dial_is_late_and_forgiven(
    late: _Rig,
) -> None:
    dial = fake_dial("unresponsive", cross_host=True)
    late.leave_death(dial)
    late.run(dial)
    assert (late.lifecycle.reaps, late.deaths.take()) == (0, None)


def test_a_remote_display_that_accepts_nothing_is_never_charged_or_killed(
    late: _Rig,
) -> None:
    for _ in range(2 * LATE_VERDICT_LIMIT):
        dial = fake_dial("unresponsive", cross_host=True)
        late.leave_death(dial)
        late.run(dial)
    assert (late.lifecycle.reaps, late.charged()) == (0, [])


def test_a_remote_display_that_refuses_every_dial_is_forgiven_at_once(
    wedged: _Rig,
) -> None:
    dial = fake_dial("unresponsive", cross_host=True)
    wedged.leave_death(dial)
    wedged.run(dial)
    assert (wedged.charged(), wedged.clients.timeouts) == ([], [])


def test_the_grace_wait_is_logged_with_its_length(
    late: _Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        late.run()
    assert any(
        "waiting up to 60s" in m and "unresponsive" in m for m in caplog.messages
    )


def test_a_value_error_from_the_redial_is_a_defect_and_kills_nothing(
    wedged: _Rig,
) -> None:
    """A ValueError out of the reconcile is a Hub bug, never a Display to kill."""
    wedged.clients.refusals = [ValueError("a programming error")]
    with pytest.raises(ValueError, match="a programming error"):
        wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_value_error_from_the_last_redial_is_a_defect_and_kills_nothing(
    wedged: _Rig,
) -> None:
    wedged.clients.reconnects.on_wait = lambda _s: wedged.clients.refusals.append(
        ValueError("a programming error")
    )
    with pytest.raises(ValueError, match="a programming error"):
        wedged.run()
    assert wedged.lifecycle.reaps == 0


def _decisions(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        m
        for m in caplog.messages
        if m.startswith(("display left running", "display terminated"))
    ]


def test_a_kill_logs_one_decision_with_the_reason_and_the_death_charged(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    wedged.clients.refusals = [DisplayNotConnectedError("refused")]
    wedged.stalls.note(_WEDGED)
    wedged.leave_death()
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    (decision,) = _decisions(caplog)
    assert decision.startswith("display terminated: no new dial after 1 attempts")
    assert "DisplayNotConnectedError: refused" in decision
    assert "last redial failed" in decision
    assert decision.endswith("death charged")


def test_a_stop_after_a_gone_verdict_logs_one_decision_and_keeps_the_death(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    wedged.lifecycle.before_abandon = lambda: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert _decisions(caplog) == ["display left running: hub stopping; death kept"]


def test_a_reconnect_logs_one_decision_and_forgives_the_death(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    wedged.lifecycle.before_abandon = lambda: setattr(
        wedged.clients.reconnects, "generation", 9
    )
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert _decisions(caplog) == [
        "display left running: display reconnected; death forgiven"
    ]


def test_a_stop_during_the_grace_logs_one_decision_and_forgives_the_death(
    wedged: _Rig, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert _decisions(caplog) == [
        "display left running: hub stopping during the grace wait; death forgiven"
    ]


def test_a_late_verdict_logs_one_decision_with_the_death_forgiven(
    late: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        late.run()
    assert _decisions(caplog) == [
        "display left running: late, not wedged (1 in a row); death forgiven"
    ]


def test_the_limit_logs_one_kill_not_two(
    late: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    caplog.clear()
    final = fake_dial("unresponsive")
    late.stalls.note(final)
    late.leave_death(final)
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        late.run(final)
    (decision,) = _decisions(caplog)
    assert decision == (
        f"display terminated: answered a new dial {LATE_VERDICT_LIMIT} times in a row "
        "over 0s but accepted no frame; death charged"
    )  # each verdict counted once: the last redial is not a fourth


def test_the_grace_start_is_a_warning(
    late: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        late.run()
    start = [r for r in caplog.records if "waiting up to" in r.getMessage()]
    assert [r.levelname for r in start] == ["WARNING"]


def test_a_late_verdict_withdraws_the_death_the_silent_dial_queued(late: _Rig) -> None:
    deaths = late.leave_death()
    late.run()
    assert deaths.take() is None


def test_a_display_reaped_for_never_serving_keeps_its_death(wedged: _Rig) -> None:
    deaths = wedged.leave_death()
    wedged.run()
    assert wedged.lifecycle.reaps == 1
    assert deaths.take() is not None


def test_late_verdicts_in_a_row_make_the_display_gone_and_keep_the_last_death(
    late: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    deaths = late.leave_death()
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        for _ in range(LATE_VERDICT_LIMIT - 1):
            fresh = fake_dial("unresponsive")
            late.leave_death(fresh)
            late.run(fresh)
            late.clock[0] += 10.0  # far enough apart for each to be logged
        assert late.lifecycle.reaps == 0
        final = fake_dial("unresponsive")
        late.leave_death(final)
        late.run(final)
    assert late.lifecycle.reaps == 1
    assert deaths.take() is not None  # the reaped Display's death is real
    levels = [
        r.levelname for r in caplog.records if "late, not wedged" in r.getMessage()
    ]
    assert levels == ["INFO", "WARNING"]  # a second late verdict is a warning


def test_an_accepted_frame_forgets_the_late_verdicts(late: _Rig) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.push_content()
    late.stalls.content_accepted()
    late.grace.observe_progress()
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 0


def test_a_new_dial_that_owes_nothing_is_not_progress(late: _Rig) -> None:
    """Only the opening frames are accepted: the Display has been sent no content."""
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.clients.accepting = True
    late.grace.observe_progress()
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 1


def test_every_grace_redial_uses_the_short_connect_timeout(
    wedged: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redial that blocks for the default 5 s would delay a stop by as long."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    wedged.clients.reconnects.on_wait = lambda s: wedged.clock.__setitem__(
        0, wedged.clock[0] + 10 * s
    )
    wedged.run()
    assert wedged.clients.timeouts
    assert set(wedged.clients.timeouts) == {GRACE_CONNECT_SECONDS}
    assert GRACE_CONNECT_SECONDS <= 1.0


def test_a_stop_during_a_slow_redial_is_seen_within_the_short_timeout(
    wedged: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    spent = [0.0]

    def slow_redial(connect_timeout: float | None) -> None:
        # A redial blocks for the whole timeout it is given, then refuses; a stop
        # arrives while it blocks.
        spent[0] += 5.0 if connect_timeout is None else connect_timeout
        wedged.clients.reconnects.stopping = True

    wedged.clients.on_ask = slow_redial
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert spent[0] <= 1.0  # the stop was noticed after one short redial


def test_a_stop_between_the_check_and_the_kill_kills_nothing(wedged: _Rig) -> None:
    wedged.lifecycle.before_abandon = lambda: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_reconnect_between_the_check_and_the_kill_kills_nothing(
    wedged: _Rig,
) -> None:
    def reconnect() -> None:
        wedged.clients.reconnects.generation += 1

    wedged.lifecycle.before_abandon = reconnect
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_reconnect_does_not_save_a_spent_run(late: _Rig) -> None:
    """A keepalive redial during the pause proves a handshake, not progress."""
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.clients.reconnects.on_wait = lambda _s: setattr(
        late.clients.reconnects, "generation", late.clients.reconnects.generation + 1
    )
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 1


def test_a_display_that_accepts_during_the_pause_saves_a_spent_run(late: _Rig) -> None:
    """Content pushed before the stall was judged is acked while the Hub pauses."""
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    deaths = late.leave_death()
    late.push_content()
    late.clients.reconnects.on_wait = lambda _s: setattr(
        late.clients, "accepting", True
    )
    late.run()
    assert (late.lifecycle.reaps, deaths.take()) == (0, None)


def test_a_kill_at_the_limit_charges_one_death_for_one_incident(late: _Rig) -> None:
    """The kill ends the dial the grace opened; that must not charge a second time."""
    for _ in range(LATE_VERDICT_LIMIT):
        dial = fake_dial("unresponsive")
        late.leave_death(dial)
        late.run(dial)
    assert late.lifecycle.reaps == 1
    charged = late.charged()
    assert len(charged) == 1
    assert SceneId("s1") in charged[0].suspects


def test_a_kill_after_a_last_redial_that_hits_the_limit_charges_one_death(
    late: _Rig,
) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        dial = fake_dial("unresponsive")
        late.leave_death(dial)
        late.run(dial)
    final = fake_dial("unresponsive")
    late.leave_death(final)
    late.clients.serving = False  # gone in the grace...
    late.clients.connected = False
    late.clients.reconnects.on_wait = lambda _s: setattr(
        late.clients, "serving", True
    )  # ...and serving again at the last redial, which is the limit
    late.run(final)
    assert late.lifecycle.reaps == 1
    assert len(late.charged()) == 1


def test_a_stop_during_the_grace_forgives_the_queued_death(
    wedged: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    deaths = wedged.leave_death()
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    wedged.run()
    assert deaths.take() is None  # a Display nobody judged is never charged


def test_a_display_that_recovers_during_the_respawn_pause_is_not_killed(
    wedged: _Rig,
) -> None:
    def recover(_seconds: float) -> None:
        wedged.clients.serving = True  # it comes back while the Hub pauses

    wedged.clients.reconnects.on_wait = recover
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_failed_last_redial_goes_ahead_to_the_kill(wedged: _Rig) -> None:
    wedged.run()
    # the first look, then the last one before the kill: both refused
    assert len(wedged.clients.timeouts) == 2
    assert wedged.lifecycle.reaps == 1


def test_a_reconnect_during_the_respawn_pause_forgives_the_death(wedged: _Rig) -> None:
    deaths = wedged.leave_death()
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects,
        "generation",
        wedged.clients.reconnects.generation + 1,
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert deaths.take() is None  # a Display that served any dial is not charged


def test_the_last_redial_runs_inside_the_abandon_check(wedged: _Rig) -> None:
    """A Display that wakes just before the kill is seen by the redial itself."""
    seen: list[str] = []
    wedged.clients.on_ask = lambda _t: seen.append("redial")
    wedged.lifecycle.before_abandon = lambda: seen.append("abandon-check")
    wedged.run()
    # first look in the grace, then the check, and the last redial inside it
    assert seen == ["redial", "abandon-check", "redial"]


def test_a_display_that_never_drains_is_still_reaped_at_the_limit(late: _Rig) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
        assert late.lifecycle.reaps == 0
    late.run(fake_dial("unresponsive"))  # the last redial serves too, and still reaps
    assert late.lifecycle.reaps == 1


def test_a_stop_after_a_gone_verdict_keeps_the_death_queued(wedged: _Rig) -> None:
    deaths = wedged.leave_death()
    wedged.lifecycle.before_abandon = lambda: setattr(
        wedged.clients.reconnects, "stopping", True
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert deaths.take() is not None  # nobody judged it alive either


def test_a_redial_inside_the_check_that_serves_forgives_the_death(
    wedged: _Rig,
) -> None:
    deaths = wedged.leave_death()
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients, "serving", True
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert deaths.take() is None  # it served below the bound: late, not charged


def test_the_snapshot_of_a_gone_display_is_taken_with_its_last_failed_redial(
    wedged: _Rig,
) -> None:
    """A reconnect after that redial, in the pause, abandons the kill."""
    wedged.clients.reconnects.on_wait = lambda _s: setattr(
        wedged.clients.reconnects,
        "generation",
        wedged.clients.reconnects.generation + 1,
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0


def test_a_kill_that_fails_logs_no_termination(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    """The owner can survive SIGKILL: the log must not say it was terminated."""

    def survives() -> None:
        msg = "owner 123 survived SIGKILL"
        raise RuntimeError(msg)

    wedged.lifecycle.on_kill = survives
    with (
        caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"),
        pytest.raises(RuntimeError, match="survived SIGKILL"),
    ):
        wedged.run()
    assert not [m for m in caplog.messages if "terminated" in m]


def test_a_kill_that_succeeds_is_logged_after_it(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    seen: list[int] = []

    def kill() -> None:
        seen.append(len([m for m in caplog.messages if "terminated" in m]))

    wedged.lifecycle.on_kill = kill
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert seen == [0]  # nothing said while the kill was still to happen
    assert len([m for m in caplog.messages if "terminated" in m]) == 1


def test_a_stop_during_the_final_redial_that_then_fails_kills_nothing(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    """The latch was clear when the final redial began; it is read again after."""
    calls: list[float | None] = []

    def stop_during_the_second_redial(_timeout: float | None) -> None:
        calls.append(_timeout)
        if len(calls) == 2:  # the final redial, inside the abandon check
            wedged.clients.reconnects.stopping = True

    wedged.clients.on_ask = stop_during_the_second_redial
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert wedged.lifecycle.reaps == 0
    # The grace had ended gone, so the death stays charged.
    assert "display left running: hub stopping; death kept" in caplog.messages


def test_a_kill_that_was_abandoned_does_not_advance_the_respawn_backoff(
    wedged: _Rig,
) -> None:
    wedged.lifecycle.before_abandon = lambda: setattr(
        wedged.clients.reconnects, "generation", 9
    )
    wedged.run()
    assert wedged.lifecycle.reaps == 0
    assert wedged.respawn.current_delay == 1.0  # nothing was recorded


def test_a_confirmed_kill_advances_the_respawn_backoff(wedged: _Rig) -> None:
    wedged.run()
    assert wedged.lifecycle.reaps == 1
    assert wedged.respawn.current_delay == 2.0


def test_a_kill_the_owner_check_declined_logs_nothing_and_records_nothing(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    """The owner changed while deciding: nothing was signalled, so nothing happened."""
    wedged.lifecycle.declines = True
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert not [m for m in caplog.messages if "terminated" in m]
    assert wedged.respawn.current_delay == 1.0


def _verdicts_at(rig: _Rig, *seconds: float) -> None:
    """One late verdict at each of ``seconds`` on the rig's clock."""
    for at in seconds:
        rig.clock[0] = at
        rig.run(fake_dial("unresponsive"))


@pytest.fixture
def timed(late: _Rig, monkeypatch: pytest.MonkeyPatch) -> _Rig:
    """A Display that serves every dial, judged against a 60 s grace."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    return late


def test_a_busy_display_is_not_killed_however_many_verdicts_inside_the_grace(
    timed: _Rig,
) -> None:
    for at in range(0, 21, 3):
        timed.clock[0] = float(at)
        dial = fake_dial("unresponsive")
        timed.leave_death(dial)
        timed.run(dial)
    assert timed.lifecycle.reaps == 0
    assert timed.charged() == []


def test_a_display_still_undrained_at_the_grace_is_killed(
    timed: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    _verdicts_at(timed, 100.0, 103.0, 159.9)
    assert timed.lifecycle.reaps == 0
    final = fake_dial("unresponsive")
    timed.stalls.note(final)
    timed.leave_death(final)
    timed.clock[0] = 160.0
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        timed.run(final)
    assert timed.lifecycle.reaps == 1
    assert _decisions(caplog)[-1] == (
        "display terminated: answered a new dial 4 times in a row "
        "over 60s but accepted no frame; death charged"
    )


def test_the_grace_alone_does_not_kill_below_the_verdict_limit(timed: _Rig) -> None:
    _verdicts_at(timed, 0.0, 100.0)
    assert timed.lifecycle.reaps == 0


def test_an_accepted_frame_forgets_when_the_late_verdicts_began(timed: _Rig) -> None:
    _verdicts_at(timed, 0.0, 3.0)
    timed.push_content()
    timed.stalls.content_accepted()
    timed.grace.observe_progress()
    _verdicts_at(timed, 70.0, 73.0, 76.0)
    assert timed.lifecycle.reaps == 0


def test_a_verdict_counted_at_the_last_redial_starts_the_clock(timed: _Rig) -> None:
    timed.clients.serving = False  # refuses throughout the grace...
    timed.clients.reconnects.on_wait = lambda s: timed.clock.__setitem__(
        0, timed.clock[0] + 10 * s
    )
    timed.lifecycle.before_abandon = lambda: setattr(timed.clients, "serving", True)
    timed.run(fake_dial("unresponsive"))  # ...and serves at the last redial
    served = timed.clock[0]
    _verdicts_at(timed, served + 3, served + 59)
    assert timed.lifecycle.reaps == 0
    _verdicts_at(timed, served + 60)
    assert timed.lifecycle.reaps == 1


def test_a_new_window_after_old_late_verdicts_is_not_killed_on_its_first_stall(
    timed: _Rig,
) -> None:
    _verdicts_at(timed, 0.0, 3.0)
    timed.clock[0] = 10.0
    timed.run(fake_dial("display"))  # the window quits: no verdict
    _verdicts_at(timed, 3600.0)
    assert timed.lifecycle.reaps == 0


def test_a_new_window_is_judged_from_its_own_first_stall(timed: _Rig) -> None:
    _verdicts_at(timed, 0.0, 3.0)
    _verdicts_at(timed, 3600.0, 3603.0, 3659.0)
    assert timed.lifecycle.reaps == 0
    _verdicts_at(timed, 3660.0)
    assert timed.lifecycle.reaps == 1


def test_a_stuck_window_retried_at_the_slowest_disconnected_pace_is_killed(
    timed: _Rig,
) -> None:
    _verdicts_at(timed, 0.0, 130.0)
    assert timed.lifecycle.reaps == 0
    _verdicts_at(timed, 260.0)
    assert timed.lifecycle.reaps == 1


def test_a_window_alternating_refusing_and_serving_is_killed_at_both_bounds(
    timed: _Rig,
) -> None:
    """The time spent refusing inside a wait does not count against the run."""

    def refuse_then_serve(at: float) -> None:
        timed.clock[0] = at
        timed.clients.refusals = [DisplayNotConnectedError("refused")]
        timed.run(fake_dial("unresponsive"))

    timed.clients.reconnects.on_wait = lambda _s: timed.clock.__setitem__(
        0, timed.clock[0] + 59.0
    )
    refuse_then_serve(0.0)  # counted at 59
    refuse_then_serve(209.0)  # 150 s later, counted at 268
    assert timed.lifecycle.reaps == 0
    refuse_then_serve(272.0)
    assert timed.lifecycle.reaps == 1


def _listed(rig: _Rig) -> tuple[StallBook, DeathQueue]:
    """The rig's watched stall book, holding back its deaths."""
    rig.deaths.hold_for(rig.stalls)
    return rig.stalls, rig.deaths


def _stall(rig: _Rig, book: StallBook) -> DialRef:
    """A dial the keepalive gave up on: listed, then its death queued."""
    dial = fake_dial("unresponsive")
    book.note(dial)
    rig.leave_death(dial)
    return dial


def test_a_listed_stall_holds_its_death_until_it_is_judged(late: _Rig) -> None:
    book, deaths = _listed(late)
    _stall(late, book)
    assert deaths.take() is None
    assert len(book.pending()) == 1


def test_a_held_death_does_not_hold_back_the_others(late: _Rig) -> None:
    book, deaths = _listed(late)
    _stall(late, book)
    late.clients.book.settle(  # a second dial, which the display ended
        Settlement((SceneId("s2"),), False, "display"), "pair-1", "ended-by-display"
    )
    death = deaths.take()
    assert death is not None
    assert death.cause == "display"


def test_a_listed_stall_judged_late_is_released_and_forgiven(late: _Rig) -> None:
    book, deaths = _listed(late)
    _stall(late, book)
    late.grace.judge_stalls(late.respawn)
    assert (book.pending(), deaths.take()) == ((), None)


def test_a_death_that_arrives_after_its_dial_was_forgiven_is_dropped(
    late: _Rig,
) -> None:
    book, deaths = _listed(late)
    dial = fake_dial("unresponsive")
    book.note(dial)
    late.grace.judge_stalls(late.respawn)
    late.leave_death(dial)  # the dial settled only now
    assert deaths.take() is None


def test_a_stall_on_a_cross_host_dial_is_judged_and_released(late: _Rig) -> None:
    book, deaths = _listed(late)
    dial = fake_dial("unresponsive", cross_host=True)
    book.note(dial)
    late.leave_death(dial)
    late.grace.judge_stalls(late.respawn)
    assert (late.lifecycle.reaps, book.pending(), deaths.take()) == (0, (), None)


def test_a_kill_forgives_the_other_stalls_of_the_killed_display(
    wedged: _Rig,
) -> None:
    book, _deaths = _listed(wedged)
    for _ in range(3):
        _stall(wedged, book)
    wedged.grace.judge_stalls(wedged.respawn)
    assert wedged.lifecycle.reaps == 1
    assert len(wedged.charged()) == 1


def test_a_judgement_that_raises_still_releases_the_stall(wedged: _Rig) -> None:
    def survives() -> None:
        msg = "owner 123 survived SIGKILL"
        raise RuntimeError(msg)

    book, deaths = _listed(wedged)
    _stall(wedged, book)
    wedged.lifecycle.on_kill = survives
    with pytest.raises(RuntimeError, match="survived SIGKILL"):
        wedged.grace.judge_stalls(wedged.respawn)
    assert book.pending() == ()
    assert deaths.take() is None  # the Display survived: nothing to charge


def test_a_book_nobody_judges_lists_nothing() -> None:
    book = StallBook()
    book.note(fake_dial("unresponsive"))
    assert book.pending() == ()


def test_drained_on_a_dial_already_ended_is_not_progress(late: _Rig) -> None:
    """A settled dial's ledger is empty whatever the Display read."""
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.clients.accepting = True
    late.clients.connected = True
    late.clients.current = fake_dial("unresponsive")
    late.stalls.content_sent(late.clients.current.connection_id)
    late.grace.observe_progress()
    late.clients.accepting = False
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 1


def test_a_run_logs_its_late_verdicts_at_most_every_ten_seconds(
    timed: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        _verdicts_at(timed, *range(25))
    said = [m for m in caplog.messages if "late, not wedged" in m]
    waited = [m for m in caplog.messages if "waiting up to" in m]
    assert (len(said), len(waited)) == (3, 3)  # at 0 s, 10 s and 20 s


def test_a_new_run_logs_its_first_late_verdict_at_once(
    timed: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    _verdicts_at(timed, 0.0)
    timed.push_content()
    timed.stalls.content_accepted()
    timed.grace.observe_progress()
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        _verdicts_at(timed, 1.0)
    assert [m for m in caplog.messages if "late, not wedged" in m]


@pytest.mark.parametrize("cross_host", [False, True])
def test_only_a_killed_display_is_said_to_hold_nothing(
    wedged: _Rig, cross_host: bool
) -> None:
    wedged.run(fake_dial("unresponsive", cross_host=cross_host))
    assert wedged.stalls.take_killed() is not cross_host


def _stall_carrying(rig: _Rig, *owed: str) -> None:
    """One silent dial that owed ``owed``, judged."""
    dial = fake_dial("unresponsive")
    rig.clients.book.settle(
        Settlement(tuple(map(SceneId, owed)), False, "unresponsive"),
        "pair-1",
        dial.connection_id,
    )
    rig.run(dial)


def _survives() -> None:
    msg = "owner 123 survived SIGKILL"
    raise RuntimeError(msg)


@pytest.mark.parametrize("how", ["declined", "raised"])
def test_scenes_are_charged_once_after_a_kill_that_did_not_happen(
    wedged: _Rig, how: str
) -> None:
    if how == "declined":
        wedged.lifecycle.declines = True
        _stall_carrying(wedged, "s1", "s2", "s3")
    else:
        wedged.lifecycle.on_kill = _survives
        with pytest.raises(RuntimeError):
            _stall_carrying(wedged, "s1", "s2", "s3")
    wedged.lifecycle.declines = False
    wedged.lifecycle.on_kill = _ignore_call

    _stall_carrying(wedged)  # the next silent dial owes nothing but the carried

    (death,) = wedged.charged()
    assert death.suspects == {SceneId("s1"), SceneId("s2"), SceneId("s3")}


def test_a_display_found_not_running_keeps_one_death_and_holds_nothing(
    wedged: _Rig,
) -> None:
    class _NotRunning:
        def reap_unless(
            self, abandon: Callable[[int], bool], timeout: float = 2.0
        ) -> bool:
            return False

    grace = LateDisplayGrace(
        cast("ClientProvider", wedged.clients),
        cast("DisplayLifecycle", _NotRunning()),
    )
    grace.watch(wedged.stalls)
    dial = fake_dial("unresponsive")
    wedged.leave_death(dial)

    grace.wait_out_or_reap(dial, wedged.respawn)

    assert (len(wedged.charged()), wedged.stalls.take_killed()) == (1, True)


def _verdict_of(rig: _Rig, pid: int, at: float) -> None:
    """One late verdict at ``at`` on a dial to process ``pid``."""
    rig.clock[0] = at
    rig.run(fake_dial("unresponsive", pid=pid))


def test_a_restarted_window_is_not_killed_on_its_first_stall(timed: _Rig) -> None:
    for at in (0.0, 3.0, 40.0):
        _verdict_of(timed, 100, at)
    timed.clients.replace_display(200)
    _verdict_of(timed, 200, 65.0)
    assert timed.lifecycle.reaps == 0


def test_a_dial_that_cannot_name_its_process_does_not_start_a_new_run(
    timed: _Rig,
) -> None:
    _verdict_of(timed, 100, 0.0)
    _verdicts_at(timed, 3.0, 61.0)
    assert timed.lifecycle.reaps == 1


@pytest.mark.parametrize("restarted", ["in the grace", "in the pause"])
def test_a_window_that_replaced_the_stalled_one_is_not_killed_for_its_run(
    timed: _Rig, restarted: str
) -> None:
    timed.clients.pid = 100
    _verdict_of(timed, 100, 0.0)
    _verdict_of(timed, 100, 3.0)

    def restart(_waited: float = 0.0) -> None:
        timed.clients.replace_display(200)

    if restarted == "in the grace":
        restart()
    else:
        timed.clients.reconnects.on_wait = restart
    deaths = timed.leave_death(late_dial := fake_dial("unresponsive", pid=100))
    timed.clock[0] = 65.0
    timed.run(late_dial)
    assert (timed.lifecycle.reaps, deaths.take()) == (0, None)


@pytest.mark.parametrize(("respawned", "deaths"), [(False, 1), (True, 2)])
def test_one_killed_process_leaves_one_death_whatever_dials_opened_meanwhile(
    late: _Rig, respawned: bool, deaths: int
) -> None:
    def another_thread_dials_before_the_signal_lands() -> None:
        if respawned:  # the supervisor was quicker: that death is a new window's
            late.clients.replace_display(200)
        late.clients.connected = False
        late.clients.asks()
        late.clients.book.settle(
            Settlement((SceneId("s1"),), False, "display"),
            "pair-1",
            late.clients.dial.connection_id,
            late.clients.dial.process,
        )

    late.clients.pid = 100
    late.lifecycle.on_kill = another_thread_dials_before_the_signal_lands
    for _ in range(LATE_VERDICT_LIMIT):
        dial = fake_dial("unresponsive", pid=100)
        late.leave_death(dial)
        late.run(dial)
    assert late.lifecycle.reaps == 1
    assert len(late.charged()) == deaths


def test_content_accepted_since_the_last_late_verdict_ends_the_run(
    timed: _Rig,
) -> None:
    _verdicts_at(timed, 0.0, 3.0)
    timed.push_content()
    timed.stalls.content_accepted()  # one frame taken, more still owed
    timed.grace.observe_progress()
    _verdicts_at(timed, 70.0)
    assert timed.lifecycle.reaps == 0


def test_content_accepted_before_the_next_stall_is_judged_ends_the_run(
    timed: _Rig,
) -> None:
    _verdicts_at(timed, 0.0, 3.0)
    timed.stalls.content_accepted()  # no idle cycle ran before the next stall
    _verdicts_at(timed, 70.0)
    assert timed.lifecycle.reaps == 0


def test_content_accepted_during_the_pause_saves_a_spent_run(late: _Rig) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    deaths = late.leave_death()
    late.clients.reconnects.on_wait = lambda _s: late.stalls.content_accepted()
    late.run()
    assert (late.lifecycle.reaps, deaths.take()) == (0, None)


def test_the_first_refused_redial_is_said_when_the_wait_line_was_paced_away(
    timed: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    _verdicts_at(timed, 0.0)
    timed.clients.refusals = [DisplayNotConnectedError("refused")]
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        _verdicts_at(timed, 2.0)
    assert any("refused a new dial" in m for m in caplog.messages)


def test_a_display_found_not_running_is_said_and_ends_the_run(
    timed: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    class _NotRunning:
        def reap_unless(
            self, abandon: Callable[[int], bool], timeout: float = 2.0
        ) -> bool:
            return False

    grace = LateDisplayGrace(
        cast("ClientProvider", timed.clients),
        cast("DisplayLifecycle", _NotRunning()),
    )
    grace.watch(timed.stalls)
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        for at in (0.0, 3.0, 61.0, 64.0, 130.0):
            timed.clock[0] = at
            dial = fake_dial("unresponsive")
            timed.stalls.note(dial)
            grace.wait_out_or_reap(dial, timed.respawn)
    assert len([m for m in caplog.messages if "was not running" in m]) == 1
    assert not [m for m in caplog.messages if "death charged" in m]


@pytest.mark.parametrize("owed", [True, False])
def test_a_kill_says_a_death_was_charged_only_if_one_was(
    wedged: _Rig, caplog: pytest.LogCaptureFixture, owed: bool
) -> None:
    dial = fake_dial("unresponsive")
    wedged.stalls.note(dial)
    if owed:
        wedged.leave_death(dial)
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run(dial)
    (decision,) = _decisions(caplog)
    assert decision.endswith("; death charged") is owed


def test_a_forgiven_death_that_arrives_late_has_its_suspects_named(
    late: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    dial = fake_dial("unresponsive")
    late.run(dial)
    with caplog.at_level("INFO", logger="punt_lux.hub.death_queue"):
        late.leave_death(dial)
    assert any("s1" in m for m in caplog.messages)


def test_the_pause_before_a_kill_is_said_with_its_length(
    wedged: _Rig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        wedged.run()
    assert any("killing it in 1s" in m for m in caplog.messages)


_MUTE = """
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); s.listen(64)
print("up", flush=True); time.sleep(60)
"""


def test_a_replacement_that_refuses_the_dial_is_not_killed(wedged: _Rig) -> None:
    path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
    with subprocess.Popen(  # the restarted window: listening, refusing this Hub
        [sys.executable, "-c", _MUTE, str(path)], stdout=subprocess.PIPE
    ) as child:
        try:
            assert child.stdout is not None
            child.stdout.readline()
            grace = LateDisplayGrace(
                cast("ClientProvider", wedged.clients), DisplayPaths(path)
            )
            grace.watch(wedged.stalls)
            dial = fake_dial("unresponsive", pid=child.pid + 1)  # the old window
            wedged.stalls.note(dial)
            wedged.leave_death(dial)
            grace.wait_out_or_reap(dial, wedged.respawn)
            assert (child.poll(), wedged.charged()) == (None, [])
        finally:
            child.kill()
