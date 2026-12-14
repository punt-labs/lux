"""An owned frame is removed 5 minutes after its owner's last leg goes (DES-109)."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Leg, Rig as _Rig

_A = ConnectionId("a")
_B = ConnectionId("b")
_FIVE_MINUTES = 300.0


def _owned_and_left(rig: _Rig, owner: ConnectionId = _A) -> Leg:
    leg = rig.connect(owner)
    shown = rig.show(owner, "s1")
    assert not isinstance(shown, OpError), shown
    rig.disconnect(owner, leg)
    return leg


def test_grace_period_is_five_minutes() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    rig.clock.now = _FIVE_MINUTES - 1.0
    assert rig.sweep() == frozenset(), "removed a second early"
    rig.clock.now = _FIVE_MINUTES
    assert rig.sweep() != frozenset(), "still held at exactly five minutes"
    assert GracePeriod.default().seconds == _FIVE_MINUTES


def test_detach_removes_nothing_at_once() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    assert rig.sweep() == frozenset()
    assert rig.holds_content(_A, "s1")


def test_owned_frame_removed_after_grace() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    rig.clock.now = _FIVE_MINUTES
    removed = rig.sweep()

    assert removed == {SceneId(ConnectionScopedId.compose(_A, "s1"))}
    assert not rig.holds_content(_A, "s1")


def test_detached_frame_survives_owner_departure_and_grace() -> None:
    rig = _Rig(GracePeriod.default())
    leg = rig.connect(_A)
    rig.show(_A, "s1", lifetime="detached")
    rig.disconnect(_A, leg)

    rig.clock.now = 10 * _FIVE_MINUTES

    assert rig.sweep() == frozenset()
    assert rig.holds_content(_A, "s1")


def test_detach_schedules_removal_of_owned_frames_only() -> None:
    rig = _Rig(GracePeriod.default())
    leg = rig.connect(_A)
    rig.show(_A, "kept", frame="detached-frame", lifetime="detached")
    rig.show(_A, "gone", frame="owned-frame", lifetime="owned")
    rig.disconnect(_A, leg)

    rig.clock.now = _FIVE_MINUTES
    rig.sweep()

    assert rig.holds_content(_A, "kept")
    assert not rig.holds_content(_A, "gone")


def test_another_owners_frames_are_left_alone() -> None:
    rig = _Rig(GracePeriod.default())
    leg_a = rig.connect(_A)
    rig.connect(_B)
    rig.show(_A, "s1")
    rig.show(_B, "s1")
    rig.disconnect(_A, leg_a)

    rig.clock.now = _FIVE_MINUTES
    rig.sweep()

    assert not rig.holds_content(_A, "s1")
    assert rig.holds_content(_B, "s1")


def test_reconnect_within_grace_cancels_removal() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    rig.clock.now = _FIVE_MINUTES - 1.0
    rig.connect(_A)
    rig.clock.now = 10 * _FIVE_MINUTES

    assert rig.sweep() == frozenset()
    assert rig.holds_content(_A, "s1")


def test_daemon_restart_within_grace_keeps_content() -> None:
    rig = _Rig(GracePeriod.default())
    old = rig.connect(_A)
    rig.show(_A, "s1")

    new = rig.connect(_A)
    rig.disconnect(_A, old)
    rig.clock.now = 10 * _FIVE_MINUTES

    assert new is not old
    assert rig.sweep() == frozenset()
    assert rig.holds_content(_A, "s1")


def test_a_second_departure_signal_does_not_extend_the_period() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    rig.clock.now = 200.0
    rig.factory.lifecycle.depart(_A)
    rig.clock.now = _FIVE_MINUTES

    assert rig.sweep() != frozenset()


def test_lease_lapse_schedules_removal_of_owned_frames() -> None:
    rig = _Rig(GracePeriod.default())
    rig.connect(_A)
    rig.show(_A, "s1")

    rig.clock.now = 10_000.0
    rig.factory.lifecycle.depart_lapsed(frozenset())
    rig.clock.now = 10_000.0 + _FIVE_MINUTES

    assert rig.sweep() != frozenset()
    assert not rig.holds_content(_A, "s1")


def test_a_reconnect_after_the_period_does_not_revive_an_overdue_frame() -> None:
    rig = _Rig(GracePeriod.default())
    _owned_and_left(rig)

    rig.clock.now = _FIVE_MINUTES + 1.0  # overdue, and no sweep has run yet
    rig.connect(_A)

    assert rig.sweep() != frozenset()
    assert not rig.holds_content(_A, "s1")


def test_a_hub_with_no_setting_runs_the_default_period() -> None:
    assert GracePeriod.from_environment({}).seconds == GracePeriod.default().seconds


def test_the_hubs_environment_sets_the_period() -> None:
    environ = {GracePeriod.ENVIRONMENT: "2.5"}

    assert GracePeriod.from_environment(environ).seconds == 2.5


@pytest.mark.parametrize("raw", ["soon", "", "0", "-1", "inf", "nan"])
def test_an_unusable_setting_stops_the_hub_naming_the_setting(raw: str) -> None:
    with pytest.raises(ValueError, match=GracePeriod.ENVIRONMENT):
        GracePeriod.from_environment({GracePeriod.ENVIRONMENT: raw})


def test_a_configured_period_governs_the_removal() -> None:
    rig = _Rig(GracePeriod(10.0))
    _owned_and_left(rig)

    rig.clock.now = 9.0
    assert rig.sweep() == frozenset(), "removed before the configured period"
    rig.clock.now = 10.0
    assert rig.sweep() != frozenset(), "held past the configured period"


def test_a_setting_changed_after_the_store_was_built_governs_later_departures() -> None:
    rig = _Rig(GracePeriod.default())
    rig.grace.use(GracePeriod(10.0))
    _owned_and_left(rig)

    rig.clock.now = 9.0
    assert rig.sweep() == frozenset(), "removed before the period in use"
    rig.clock.now = 10.0
    assert rig.sweep() != frozenset(), "held past the period in use"
