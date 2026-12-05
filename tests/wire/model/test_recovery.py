"""SendRecovery — reap/respawn vs reconnect, the consolidated re-mark, restore.

Unit-tests the recovery policy directly against fakes, complementing the
worker-level partitions in ``test_hub_replicator``: a wedged display is reaped
and respawned (K1/K2), a dead peer only reconnects (RC1), a consumed clear is
re-marked (RC4), a best-effort shutdown flush heals nothing (SH2), a failed batch
is restored intact (RR1), and the menu is re-marked unconditionally on the heal
path — so a display that came back blank gets the bar re-pushed even when the
failed batch carried no menu change, while ``restore`` re-marks the menu only
when the batch itself did. ``recover`` no longer enumerates live scenes itself
(DES-068 consolidation onto ``ClientRegistry._connect_and_reconcile``): these
tests verify it calls ``asks()`` right after ``drop()`` — the one connect-success
hook — and re-queues only the failed batch's own scenes on top.

Also covers the crash-quarantine wiring: ``recover``
charges the deaths on record to their own dials' ledgers through a real
``CrashAttribution`` before healing, and paces a wedged respawn through a real
``RespawnBackoff`` — both against a fake port and a settable clock, so pacing and
attribution are deterministic without a real sleep.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

import pytest

from punt_lux.hub.backoff_config import BackoffConfig
from punt_lux.hub.batch_sender import BatchSendError
from punt_lux.hub.connection_closed import HubRetiredError
from punt_lux.hub.crash_attribution import CrashAttribution
from punt_lux.hub.dirty_signal import DrainedBatch
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.quarantine_record import QuarantineRecord
from punt_lux.hub.recovery import SendRecovery
from punt_lux.hub.respawn_backoff import RespawnBackoff
from punt_lux.kernel.bounded_send import TornStreamError
from punt_lux.wire.model.ids import SceneId
from tests.dial_double import fake_dial

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.dirty_signal import DirtySignal
    from punt_lux.hub.reconnect_wait import ReconnectWait
    from punt_lux.hub.replicator_ports import ClientProvider, DisplayLifecycle


class _FakeReconnects:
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

    def wait_for_reconnect(self, wait: ReconnectWait) -> bool:
        self.waits.append(wait.timeout)
        self.on_wait(wait.timeout)
        return False

    def request_stop(self) -> None:
        self.stopping = True


def _ignore(_seconds: float) -> None:
    """A wait hook that does nothing."""


class _FakeProvider:
    """Counts drops and gets, and the order they happen in."""

    drops: int
    gets: int
    calls: list[str]
    dropped: list[DialRef]
    serving: bool
    refusals: list[Exception]
    reconnects: _FakeReconnects
    __slots__ = (
        "calls",
        "dropped",
        "drops",
        "gets",
        "reconnects",
        "refusals",
        "serving",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.refusals = []
        self.reconnects = _FakeReconnects()
        self.drops = 0
        self.gets = 0
        self.calls = []
        self.dropped = []
        self.serving = True
        return self

    def asks(self) -> object:
        """Connect, or refuse like a Display whose handshake is never served."""
        if self.refusals:
            raise self.refusals.pop(0)
        if not self.serving:
            msg = "no handshake"
            raise DisplayNotConnectedError(msg)
        self.gets += 1
        self.calls.append("asks")
        return self

    def drop(self, dial: DialRef) -> None:
        self.drops += 1
        self.dropped.append(dial)
        self.calls.append("drop")


class _FakeLifecycle:
    """Records reap calls; killing is the Hub's only remaining lifecycle role."""

    calls: list[str]
    provider: _FakeProvider | None
    __slots__ = ("calls", "provider")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.calls = []
        self.provider = None
        return self

    def reap(self, timeout: float = 2.0) -> None:
        self.calls.append("reap")
        if self.provider is not None:
            self.provider.serving = True  # the service unit respawned it


class _FakeSignal:
    """Records the re-marks a recovery makes."""

    menu_marks: int
    added: list[SceneId]
    __slots__ = ("added", "menu_marks")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.menu_marks = 0
        self.added = []
        return self

    def mark_menus(self) -> None:
        self.menu_marks += 1

    def add_all(self, scenes: Iterable[SceneId]) -> None:
        self.added.extend(scenes)


class _FakePort:
    """Records every quarantine call, for asserting attribution ran.

    The observer registrar is a no-op — recovery tests do not exercise the
    quarantine-cleared cascade — but the method is present so ``_FakePort``
    still satisfies the ``QuarantinePort`` protocol structurally.
    """

    records: dict[SceneId, QuarantineRecord]
    __slots__ = ("records",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.records = {}
        return self

    def quarantine(self, scene_id: SceneId, record: QuarantineRecord) -> None:
        self.records[scene_id] = record

    def is_quarantined(self, scene_id: SceneId) -> bool:
        return scene_id in self.records

    def add_quarantine_cleared_observer(self, observer: object) -> None:
        """No-op: recovery tests do not drive the quarantine-cleared cascade."""


def _recovery(
    *, wedged: bool = False, backoff: RespawnBackoff | None = None
) -> tuple[SendRecovery, _FakeProvider, _FakeLifecycle, _FakeSignal, CrashAttribution]:
    provider = _FakeProvider()
    provider.serving = not wedged
    lifecycle = _FakeLifecycle()
    lifecycle.provider = provider
    signal = _FakeSignal()
    attribution = CrashAttribution(_FakePort(), lambda: 0.0)
    recovery = SendRecovery(
        cast("ClientProvider", provider),
        cast("DisplayLifecycle", lifecycle),
        cast("DirtySignal", signal),
        backoff or RespawnBackoff(BackoffConfig(clock=lambda: 0.0)),
    )
    return recovery, provider, lifecycle, signal, attribution


_SCENE = SceneId("s1")
_DIAL = fake_dial("display")
_WEDGED = fake_dial("unresponsive")


_BATCH = DrainedBatch(frozenset({_SCENE}), shutting=False)
_SHUTTING_BATCH = DrainedBatch(frozenset({_SCENE}), shutting=True)
_MENU_BATCH = DrainedBatch(frozenset({_SCENE}), shutting=False, menus_dirty=True)


@pytest.fixture(autouse=True)
def _no_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make a Display that refuses the handshake count as gone at the first look."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 0.0)


def _no_sleep(_seconds: float) -> None:
    """A ``time.sleep`` stand-in that returns instantly, for deterministic tests."""


def test_a_wedged_display_is_reaped_then_respawned_then_remarked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, provider, lifecycle, signal, _attribution = _recovery(wedged=True)
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    assert lifecycle.calls == ["reap"]  # kill; the service unit respawns it
    assert provider.drops == 1
    assert signal.added == [_SCENE]  # the failed batch's own scenes re-marked


def test_a_dead_peer_reconnects_without_reaping() -> None:
    recovery, provider, lifecycle, signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(OSError("reset"), _DIAL))
    assert lifecycle.calls == []  # nothing killed
    assert provider.drops == 1
    assert signal.added == [_SCENE]


def test_recover_calls_get_right_after_drop() -> None:
    """DES-068 consolidation: asks() is the one connect-success hook.

    Calling it here (rather than waiting for the next send cycle) is what makes
    ``ClientRegistry._connect_and_reconcile`` the single place that declares the
    manifest and marks every live scene dirty on a fresh connect.
    """
    recovery, provider, _lifecycle, _signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(OSError("reset"), _DIAL))
    assert provider.calls == ["drop", "asks"]


def test_recovery_re_marks_the_menu_even_for_a_scene_only_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The headline fix at the recovery unit: a scene-only failure (the batch carried
    # no menu change) still re-marks the menu, so a display that came back blank gets
    # the agent bar re-pushed. The worker's fresh registry read at send time supplies
    # the current bar (or a harmless blank if none is set).
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, _provider, _lifecycle, signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    assert signal.menu_marks == 1  # the menu is re-marked anyway
    assert signal.added == [_SCENE]


def test_a_shutdown_flush_heals_nothing() -> None:
    # SH2: a send that fails during the shutting cycle is best-effort — the batch
    # carries shutting, so recover leaves the display as-is: no reap, no drop, no
    # re-mark, since the process is going away. recover reads the flag itself, so
    # the caller cannot bypass the policy.
    recovery, provider, lifecycle, signal, attribution = _recovery()
    recovery.recover(_SHUTTING_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    assert lifecycle.calls == []
    assert provider.drops == 0
    assert provider.gets == 0
    assert signal.added == []
    assert not attribution.is_quarantined(_SCENE)  # a shutdown flush is not a crash


def test_restore_re_queues_the_exact_batch() -> None:
    recovery, _provider, _lifecycle, signal, _attribution = _recovery()
    recovery.restore(_MENU_BATCH)
    assert signal.menu_marks == 1  # restore re-queues exactly what the batch carried
    assert signal.added == [_SCENE]  # the batch's own scenes


def test_restore_re_queues_the_menu_flag_the_batch_carried() -> None:
    # restore is the generic-failure path: it does not replace the display, so it
    # re-queues exactly what the batch carried — the menu flag only when the batch
    # itself set it, unlike the heal path which always re-marks the menu.
    recovery, _provider, _lifecycle, signal, _attribution = _recovery()
    recovery.restore(_MENU_BATCH)
    assert signal.menu_marks == 1  # the batch carried a menu change

    recovery, _provider, _lifecycle, signal, _attribution = _recovery()
    recovery.restore(_BATCH)  # no menu flag on this batch
    assert signal.menu_marks == 0  # restore does not manufacture one


def test_a_wedged_recovery_paces_the_respawn(monkeypatch: pytest.MonkeyPatch) -> None:
    recovery, provider, _lifecycle, _signal, _attribution = _recovery(wedged=True)
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    provider.serving = False  # it wedged again after the respawn
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    assert provider.reconnects.waits == [1.0, 2.0]  # paced, not a flat delay


def test_reset_backoff_if_stable_is_a_no_op_when_time_never_advances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The fake clock is pinned at 0.0, so no interval ever elapses: the backoff
    # keeps climbing across respawns exactly as if reset_backoff_if_stable were
    # never called — proving it never resets early.
    backoff = RespawnBackoff(BackoffConfig(clock=lambda: 0.0))
    recovery, provider, _lifecycle, _signal, _attribution = _recovery(
        wedged=True, backoff=backoff
    )
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    backoff.reset_if_stable()
    provider.serving = False  # it wedged again after the respawn
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))
    assert provider.reconnects.waits == [1.0, 2.0]


def test_recovery_drops_the_dial_the_failed_send_went_out_on() -> None:
    recovery, provider, _lifecycle, _signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(OSError("reset"), _DIAL))
    assert provider.dropped == [_DIAL]  # that dial, never "whatever is current"


def test_recovery_with_no_dial_drops_nothing_but_still_reconnects() -> None:
    recovery, provider, _lifecycle, signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(OSError("reset"), None))
    assert provider.dropped == []
    assert provider.gets == 1
    assert signal.added == [_SCENE]


def test_a_dial_the_hub_retired_is_reconnected_without_blaming_a_scene() -> None:
    # The Hub's own policy ended the dial (a query timeout, a reply out of order):
    # the display did not die, so no strike, no reap, no drop of a dial already gone.
    recovery, provider, lifecycle, signal, attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(HubRetiredError("retired"), _DIAL))
    recovery.recover(_BATCH, BatchSendError(HubRetiredError("retired"), _DIAL))
    assert not attribution.is_quarantined(_SCENE)
    assert lifecycle.calls == []
    assert provider.dropped == []
    assert provider.calls == ["asks", "asks"]
    assert signal.added == [_SCENE, _SCENE]  # the batch is repainted
    assert signal.menu_marks == 2


def test_a_shutdown_flush_does_not_reconnect_a_retired_dial() -> None:
    recovery, provider, _lifecycle, signal, _attribution = _recovery()
    recovery.recover(
        _SHUTTING_BATCH,
        BatchSendError(HubRetiredError("retired"), _DIAL),
    )
    assert provider.gets == 0
    assert signal.added == []


@pytest.mark.parametrize("cause", [BlockingIOError(), TornStreamError("cut off")])
def test_a_dial_recorded_unresponsive_is_reaped_whatever_exception_carried_it(
    monkeypatch: pytest.MonkeyPatch, cause: OSError
) -> None:
    """A torn write and an untouched one left the same record: the same recovery."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, provider, lifecycle, _signal, _attribution = _recovery(wedged=True)

    recovery.recover(_BATCH, BatchSendError(cause, _WEDGED))

    assert (lifecycle.calls, provider.dropped) == (["reap"], [_WEDGED])


def test_the_dials_own_record_decides_not_the_exception_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, _provider, lifecycle, _signal, _attribution = _recovery(wedged=True)

    recovery.recover(_BATCH, BatchSendError(OSError("reset"), _WEDGED))  # recorded
    assert lifecycle.calls == ["reap"]

    recovery, _provider, lifecycle, _signal, _attribution = _recovery()
    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _DIAL))  # not recorded
    assert lifecycle.calls == []


def test_a_cross_host_dial_is_dropped_but_never_reaps_the_local_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recovery, provider, lifecycle, _signal, _attribution = _recovery()
    remote = fake_dial("unresponsive", cross_host=True)

    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), remote))

    waits = provider.reconnects.waits
    assert (lifecycle.calls, waits, provider.dropped) == ([], [], [remote])


def test_a_display_that_answers_a_new_dial_is_late_not_wedged_and_is_not_reaped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stalled main thread misses the write deadline but still serves a handshake."""
    recovery, provider, lifecycle, signal, _attribution = _recovery()  # serving

    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []  # never killed
    assert provider.reconnects.waits == []  # and no respawn pause either
    assert provider.dropped == [_WEDGED]  # the stalled dial is still retired
    assert signal.added == [_SCENE]  # and the batch repainted on the new one


def test_a_display_that_answers_only_within_the_grace_is_not_reaped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    clock = [0.0]
    monkeypatch.setattr(
        "punt_lux.hub.late_display_grace.time.monotonic", lambda: clock[0]
    )
    recovery, provider, lifecycle, _signal, _attribution = _recovery(wedged=True)

    def wait(seconds: float) -> None:
        clock[0] += 10.0 * seconds
        if clock[0] >= 30.0:
            provider.serving = True  # the stall ended

    provider.reconnects.on_wait = wait

    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []


def test_a_redial_that_fails_with_an_os_error_is_not_yet_serving_not_a_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The declare send of a stalled Display times out: that is lateness, not death."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    recovery, provider, lifecycle, signal, _attribution = _recovery()
    provider.refusals = [TimeoutError("declare send timed out")]

    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []
    assert signal.added == [_SCENE]


def test_a_stop_during_the_grace_wait_returns_without_reaping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    recovery, provider, lifecycle, _signal, _attribution = _recovery(wedged=True)
    provider.reconnects.on_wait = lambda _s: provider.reconnects.request_stop()

    # recover's own redial still finds the Display down; the replicator, which is
    # stopping too, absorbs that.
    with pytest.raises(DisplayNotConnectedError):
        recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []  # not reaped
    assert provider.reconnects.waits == [1.0]  # one grace poll, no pacing pause


def test_a_stop_during_the_respawn_pause_does_not_reap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, provider, lifecycle, _signal, _attribution = _recovery(wedged=True)
    # The grace is 0 s here, so the verdict is "gone" and the only wait left is the
    # pause before the reap.
    provider.reconnects.on_wait = lambda _s: provider.reconnects.request_stop()

    with pytest.raises(DisplayNotConnectedError):
        recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []
    assert provider.reconnects.waits == [1.0]  # the pause went through the signal


def test_a_reconnect_during_the_respawn_pause_means_no_reap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.time.sleep", _no_sleep)
    recovery, provider, lifecycle, _signal, _attribution = _recovery(wedged=True)

    def reconnect(_seconds: float) -> None:
        provider.reconnects.generation += 1  # the Display came back on its own
        provider.serving = True

    provider.reconnects.on_wait = reconnect

    recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert lifecycle.calls == []


def test_the_grace_wait_is_logged_with_its_length(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 60.0)
    recovery, _provider, _lifecycle, _signal, _attribution = _recovery()

    with caplog.at_level("INFO", logger="punt_lux.hub.late_display_grace"):
        recovery.recover(_BATCH, BatchSendError(BlockingIOError(), _WEDGED))

    assert any(
        "waiting up to 60s" in m and "unresponsive" in m for m in caplog.messages
    )
