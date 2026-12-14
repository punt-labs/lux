"""A replacement owner that arrives after the lease lapsed still holds the windows.

The terminal menu helper declares a 30 s lease and owns one window per session.
When the daemon and helper die and no replacement connects before the lease
lapses, the lease sweep releases the scenes' owner records. A replacement with the
same identity that connects inside the 300 s grace period must then be able to
account for those windows, either as the owner of them or because the Hub still
removes them when the period ends. Otherwise the window outlives every owner.
"""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import AddElement, RemoveElement
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Leg, Rig

_LEASE_S = 30.0
_LAPSE_SWEEP_AT_S = 45.0
_REPLACEMENT_AT_S = 60.0
_GRACE_S = 300.0
_HELPER = ClientIdentity(kind="app", name="luxd-pty", lease_ttl=_LEASE_S)
_FRAMES = ("window-1", "window-2")


def _helper_id() -> ConnectionId:
    return _HELPER.connection_id


def _scene(frame: str) -> SceneId:
    return SceneId(ConnectionScopedId.compose(_helper_id(), frame))


def _attach(rig: Rig, identity: ClientIdentity = _HELPER) -> Leg:
    leg = Leg()
    rig.factory.lifecycle.attach(identity.connection_id, identity, leg, UNOBSERVED)
    return leg


def _two_windows_then_death_and_lapse(lifetime: str = "owned") -> Rig:
    """Show two windows, drop the helper's leg, and let its lease lapse."""
    rig = Rig(GracePeriod.default())
    leg = _attach(rig)
    for frame in _FRAMES:
        shown = rig.show(_helper_id(), frame, frame=frame, lifetime=lifetime)
        assert not isinstance(shown, OpError), shown
    rig.disconnect(_helper_id(), leg)

    rig.clock.now = _LAPSE_SWEEP_AT_S
    departed = rig.factory.lifecycle.depart_lapsed(frozenset())
    assert departed == {_helper_id()}, "the lease sweep did not reap the helper"
    return rig


def _holds(rig: Rig, frame: str) -> bool:
    return bool(rig.factory.display.scene_roots(_scene(frame)))


def test_the_lapse_leaves_the_windows_in_the_hub() -> None:
    rig = _two_windows_then_death_and_lapse()

    assert all(_holds(rig, frame) for frame in _FRAMES)


def test_a_same_identity_replacement_after_the_lapse_owns_the_old_windows() -> None:
    rig = _two_windows_then_death_and_lapse()

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    declared = {
        frame: [
            owner.identity for owner in rig.factory.display.scene_owners(_scene(frame))
        ]
        for frame in _FRAMES
    }
    assert declared == {frame: [_HELPER] for frame in _FRAMES}, (
        "after the lease lapsed and the same identity returned, the old windows "
        f"are owned by {declared}, so the replacement does not count them as its own"
    )


def test_no_window_outlives_the_grace_period_without_an_owner() -> None:
    rig = _two_windows_then_death_and_lapse()
    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    rig.clock.now = 10 * _GRACE_S
    rig.sweep()

    stranded = [
        frame
        for frame in _FRAMES
        if _holds(rig, frame) and not rig.factory.display.scene_owners(_scene(frame))
    ]
    assert not stranded, (
        f"windows {stranded} are still held {10 * _GRACE_S:.0f} s after their owner "
        "died, with no owner and no scheduled removal"
    )


def _owners(rig: Rig) -> dict[str, list[ClientIdentity | None]]:
    return {
        frame: [
            owner.identity for owner in rig.factory.display.scene_owners(_scene(frame))
        ]
        for frame in _FRAMES
    }


def test_a_return_after_the_grace_period_ran_out_regrants_nothing() -> None:
    rig = _two_windows_then_death_and_lapse()

    rig.clock.now = _GRACE_S + 1.0
    _attach(rig)

    assert _owners(rig) == {frame: [] for frame in _FRAMES}
    rig.sweep()
    assert not any(_holds(rig, frame) for frame in _FRAMES)


def test_a_different_identity_regrants_nothing_and_the_sweep_removes_the_windows() -> (
    None
):
    rig = _two_windows_then_death_and_lapse()

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig, ClientIdentity(kind="app", name="luxd-pty-next", lease_ttl=_LEASE_S))

    assert _owners(rig) == {frame: [] for frame in _FRAMES}
    rig.clock.now = _GRACE_S
    rig.sweep()
    assert not any(_holds(rig, frame) for frame in _FRAMES)


def test_a_detached_window_is_not_regranted() -> None:
    rig = _two_windows_then_death_and_lapse(lifetime="detached")

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    assert _owners(rig) == {frame: [] for frame in _FRAMES}


def test_an_element_another_connection_claimed_after_the_lapse_keeps_its_owner() -> (
    None
):
    rig = _two_windows_then_death_and_lapse()
    claimant = ConnectionId("claimant")
    rig.factory.display.apply(
        Scope.in_process(claimant),
        AddElement(
            scene_id=_scene("window-1"),
            element=TextElement(id="claimed", content="taken"),
            parent_id=None,
        ),
    )

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    display = rig.factory.display
    assert display.owner_of(_scene("window-1"), ElementId("claimed")) == claimant
    assert display.owner_of(_scene("window-1"), ElementId("t")) == _helper_id()
    assert display.owner_of(_scene("window-2"), ElementId("t")) == _helper_id()


_OTHER = ClientIdentity(kind="app", name="other-app", lease_ttl=_LEASE_S)


def _lapse_with_a_second_contributor() -> Rig:
    """Show two windows, give window-1 a second app's root, and lapse both."""
    rig = Rig(GracePeriod.default())
    helper_leg = _attach(rig)
    other_leg = _attach(rig, _OTHER)
    for frame in _FRAMES:
        shown = rig.show(_helper_id(), frame, frame=frame, lifetime="owned")
        assert not isinstance(shown, OpError), shown
    rig.factory.display.apply(
        Scope.in_process(_OTHER.connection_id),
        AddElement(
            scene_id=_scene("window-1"),
            element=TextElement(id="other-root", content="not the helper's"),
            parent_id=None,
        ),
    )
    rig.disconnect(_helper_id(), helper_leg)
    rig.disconnect(_OTHER.connection_id, other_leg)

    rig.clock.now = _LAPSE_SWEEP_AT_S
    departed = rig.factory.lifecycle.depart_lapsed(frozenset())
    assert departed == {_helper_id(), _OTHER.connection_id}
    return rig


def test_a_return_regrants_only_what_the_lapse_released_from_that_connection() -> None:
    rig = _lapse_with_a_second_contributor()

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    display = rig.factory.display
    assert display.owner_of(_scene("window-1"), ElementId("other-root")) is None
    assert display.owner_of(_scene("window-1"), ElementId("t")) == _helper_id()
    assert display.owner_of(_scene("window-2"), ElementId("t")) == _helper_id()


def test_an_element_replaced_during_the_grace_period_is_not_regranted() -> None:
    rig = _two_windows_then_death_and_lapse()
    other = ConnectionId("other")
    display = rig.factory.display
    scene = _scene("window-1")
    display.apply(
        Scope.in_process(other),
        RemoveElement(scene_id=scene, element_id=ElementId("t")),
    )
    display.apply(
        Scope.in_process(other),
        AddElement(
            scene_id=scene,
            element=TextElement(id="t", content="replacement"),
            parent_id=None,
        ),
    )
    display.apply(
        Scope.in_process(other),
        RemoveElement(scene_id=scene, element_id=ElementId("t")),
    )
    display.apply(
        Scope.in_process(other),
        AddElement(
            scene_id=scene,
            element=TextElement(id="t", content="orphan"),
            parent_id=None,
        ),
    )
    assert display.owner_of(scene, ElementId("t")) == other, "the write was refused"
    rig.factory.lifecycle.depart(other)
    assert display.owner_of(scene, ElementId("t")) is None

    rig.clock.now = _REPLACEMENT_AT_S
    _attach(rig)

    assert display.owner_of(scene, ElementId("t")) is None


def test_an_element_a_later_app_installed_before_its_own_lapse_is_not_regranted() -> (
    None
):
    rig = _two_windows_then_death_and_lapse()
    display = rig.factory.display
    scene = _scene("window-1")
    rig.clock.now = 50.0
    other_leg = _attach(rig, _OTHER)
    other = _OTHER.connection_id
    display.apply(
        Scope.in_process(other),
        RemoveElement(scene_id=scene, element_id=ElementId("t")),
    )
    display.apply(
        Scope.in_process(other),
        AddElement(
            scene_id=scene,
            element=TextElement(id="t", content="the other app's"),
            parent_id=None,
        ),
    )
    rig.disconnect(other, other_leg)
    rig.clock.now = 100.0
    assert other in rig.factory.lifecycle.depart_lapsed(frozenset())
    assert display.owner_of(scene, ElementId("t")) is None

    rig.clock.now = 120.0
    _attach(rig)

    assert display.owner_of(scene, ElementId("t")) is None
