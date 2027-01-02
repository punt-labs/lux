"""An owned frame is removed 5 minutes after its owner's last leg goes (DES-109)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_expiry import FrameExpiry
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.owned_frame_grace import OwnedFrameGrace
from punt_lux.hub.owner import Owner
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_ending import FrameEnding
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Leg, Rig as _Rig

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.element import Element

_A = ConnectionId("a")
_B = ConnectionId("b")
_FIVE_MINUTES = 300.0
_SCENE = SceneId(ConnectionScopedId.compose(_A, "s"))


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


@final
class _Contents:
    """One scene whose elements are owned by whoever the test says."""

    owned: frozenset[ElementId]
    adopted: list[tuple[ElementId, ...]]
    __slots__ = ("adopted", "owned")

    def __new__(cls, owned: frozenset[ElementId]) -> Self:
        self = super().__new__(cls)
        self.owned = owned
        self.adopted = []
        return self

    def holds_roots(self, scene_id: SceneId) -> bool:
        _ = scene_id
        return True

    def elements_owned_by(
        self, connection_id: ConnectionId
    ) -> Mapping[SceneId, Mapping[ElementId, Element]]:
        _ = connection_id
        return {_SCENE: {i: TextElement(id=str(i), content="") for i in self.owned}}

    def adopt(
        self, scene_id: SceneId, held: Mapping[ElementId, Element], owner: Owner
    ) -> None:
        _ = (scene_id, owner)
        self.adopted.append(tuple(sorted(held)))


def _zero_clock() -> float:
    return 0.0


def _grace_with_a_departed_owner() -> tuple[OwnedFrameGrace, _Contents, str]:
    contents = _Contents(frozenset({ElementId("a"), ElementId("b")}))
    frames = ScenePresentationRegistry()
    frame_id = ConnectionScopedId.compose(_A, "f")
    frames.record(
        _SCENE,
        ScenePresentation(frame_id, ending=FrameEnding(lifetime="owned")),
    )
    grace = OwnedFrameGrace(
        frames, FrameExpiry(_zero_clock), contents, GraceSetting(GracePeriod.default())
    )
    grace.owner_left(_A)
    return grace, contents, frame_id


def test_cleanup_backoff_never_extends_grace() -> None:
    deadlines = FrameExpiry(_zero_clock)
    contents = _Contents(frozenset({ElementId("a")}))
    grace = OwnedFrameGrace(
        ScenePresentationRegistry(),
        deadlines,
        contents,
        GraceSetting(GracePeriod.default()),
    )
    deadlines.arm(_SCENE, 0)
    grace.defer_cleanup(_SCENE)
    grace.owner_returned(Owner(_A))
    assert grace.due_frames() == {_SCENE}
    assert not grace.cleanup_due()
    assert grace.seconds_until_next() == 0.25


def test_a_return_takes_back_what_the_owner_held_when_it_left() -> None:
    grace, contents, _ = _grace_with_a_departed_owner()

    grace.owner_returned(Owner(_A))

    assert contents.adopted == [(ElementId("a"), ElementId("b"))]


def test_a_second_return_regrants_nothing() -> None:
    grace, contents, _ = _grace_with_a_departed_owner()
    grace.owner_returned(Owner(_A))

    contents.owned = frozenset()
    grace.owner_left(_A)
    grace.owner_returned(Owner(_A))

    assert contents.adopted == [(ElementId("a"), ElementId("b")), ()]


def test_a_removed_frame_leaves_nothing_to_regrant_when_its_owner_leaves_again() -> (
    None
):
    grace, contents, frame_id = _grace_with_a_departed_owner()

    grace.disarm(frame_id)
    contents.owned = frozenset()
    grace.owner_left(_A)
    grace.owner_returned(Owner(_A))

    assert contents.adopted == [()]
