"""LateDisplayGrace — wait out a late Display, reap a gone one, never reap on a stop."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Literal, Self, cast

import pytest

from punt_lux.hub.backoff_config import BackoffConfig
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
    __slots__ = (
        "book",
        "connected",
        "current",
        "on_ask",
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
        return self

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
            self.current = fake_dial()
            self.reconnects.generation += 1
        return self


class _Lifecycle:
    """Records reaps."""

    reaps: int
    before_abandon: Callable[[], None]
    on_kill: Callable[[], None]
    declines: bool
    __slots__ = ("before_abandon", "declines", "on_kill", "reaps")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.reaps = 0
        self.before_abandon = _ignore_call
        self.on_kill = _ignore_call
        self.declines = False
        return self

    def reap_unless(self, abandon: Callable[[], bool], timeout: float = 2.0) -> bool:
        """Run the hook, then decide, as the real reap does under its lock.

        ``declines`` models an owner that changed, so nothing was signalled.
        """
        self.before_abandon()
        if abandon() or self.declines:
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
    __slots__ = ("clients", "clock", "deaths", "grace", "lifecycle", "respawn")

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
        self.respawn = RespawnBackoff(BackoffConfig(clock=lambda: 0.0))
        self.grace = LateDisplayGrace(
            cast("ClientProvider", self.clients),
            cast("DisplayLifecycle", self.lifecycle),
        )
        return self

    def _the_display_ends_its_current_dial(self) -> None:
        """A killed Display ends the dial it is serving, as its own end."""
        current = self.clients.current
        if current is not None:
            self.clients.book.settle(
                Settlement((), False, "display"), "pair-1", current.connection_id
            )

    def charged(self) -> list[DialDeath]:
        """Every death left in the queue, drained."""
        found: list[DialDeath] = []
        while (death := self.deaths.take()) is not None:
            found.append(death)
        return found

    def run(self, dial: DialRef = _WEDGED) -> None:
        self.grace.wait_out_or_reap(dial, self.respawn)

    def leave_death(self, dial: DialRef = _WEDGED) -> DeathQueue:
        """Queue the death a silent dial leaves, as the connection does on its drop."""
        self.clients.book.settle(
            Settlement((SceneId("s1"),), False, "unresponsive"),
            "pair-1",
            dial.connection_id,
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


def test_a_cross_host_dial_is_left_alone(wedged: _Rig) -> None:
    wedged.run(fake_dial("unresponsive", cross_host=True))
    assert (wedged.lifecycle.reaps, wedged.clients.reconnects.waits) == (0, [])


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
    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        late.run(fake_dial("unresponsive"))
    (decision,) = _decisions(caplog)
    assert decision == (
        f"display terminated: answered a new dial {LATE_VERDICT_LIMIT} times in a row "
        "but drained no push; death charged"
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


def test_a_clean_cycle_forgets_the_late_verdicts(late: _Rig) -> None:
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.grace.clear_late_verdicts()
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 0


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


def test_a_reconnect_after_the_last_served_redial_but_before_the_reap_kills_nothing(
    late: _Rig,
) -> None:
    """The third late verdict in a row, counted for real, then a reconnect."""
    for _ in range(LATE_VERDICT_LIMIT - 1):
        late.run(fake_dial("unresponsive"))
    late.clients.reconnects.on_wait = lambda _s: setattr(
        late.clients.reconnects, "generation", late.clients.reconnects.generation + 1
    )
    late.run(fake_dial("unresponsive"))
    assert late.lifecycle.reaps == 0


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
