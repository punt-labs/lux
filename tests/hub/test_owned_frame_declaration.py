"""An owned frame is shown on a live leg, has one owner, and keeps its declaration."""

from __future__ import annotations

import threading
from typing import Self

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Leg, Rig

_A = ConnectionId("a")
_B = ConnectionId("b")
_RACES = 200


class _Provider(Leg):
    """A leg that serves calls and counts how often its calls were ended."""

    ended: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.ended = 0
        return self

    def end_calls(self) -> None:
        self.ended += 1


def test_owned_show_without_listen_leg_is_refused_push_required() -> None:
    rig = Rig(GracePeriod.default())

    shown = rig.show(_A, "s1")

    assert isinstance(shown, OpError)
    assert shown.code == "push_required"
    assert not rig.holds_content(_A, "s1")


def test_owned_show_with_listen_leg_is_accepted() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_A)

    shown = rig.show(_A, "s1")

    assert not isinstance(shown, OpError)
    assert rig.holds_content(_A, "s1")


def test_a_detached_show_needs_no_listen_leg() -> None:
    rig = Rig(GracePeriod.default())

    shown = rig.show(_A, "s1", lifetime="detached")

    assert not isinstance(shown, OpError)


def test_owned_frame_has_exactly_one_owner() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_A)
    rig.connect(_B)
    rig.show(_A, "s1")
    rig.show(_B, "s1")

    frames = {
        rig.factory.display.frames.presentation_for(
            SceneId(ConnectionScopedId.compose(owner, "s1"))
        ).frame_id
        for owner in (_A, _B)
    }

    assert frames == {
        ConnectionScopedId.compose(_A, "board"),
        ConnectionScopedId.compose(_B, "board"),
    }


def test_second_show_from_other_connection_gets_its_own_frame() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_A)
    rig.connect(_B)
    rig.show(_A, "s1", lifetime="owned")

    shown = rig.show(_B, "s1", lifetime="detached")

    assert not isinstance(shown, OpError)
    assert rig.scenes(_A) == [SceneId(ConnectionScopedId.compose(_A, "s1"))]
    assert rig.scenes(_B) == [SceneId(ConnectionScopedId.compose(_B, "s1"))]


def test_second_show_with_other_lifetime_is_rejected_naming_both_values() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_A)
    rig.show(_A, "s1", lifetime="owned")

    shown = rig.show(_A, "s2", lifetime="detached")

    assert isinstance(shown, OpError)
    assert shown.code == "rejected"
    assert "frame_lifetime='owned'" in shown.reason
    assert "frame_lifetime='detached'" in shown.reason


def test_refused_owned_show_releases_the_store_lock() -> None:
    rig = Rig(GracePeriod.default())
    rig.show(_A, "s1")
    taken = threading.Event()

    def take_the_lock() -> None:
        with rig.factory.display.write_lock():
            taken.set()

    worker = threading.Thread(target=take_the_lock)
    worker.start()
    worker.join(timeout=5.0)

    assert taken.is_set()


def _race_show_against_detach(owner: ConnectionId) -> Rig:
    """Run an owned show and the owner's detach at once; return the settled store."""
    rig = Rig(GracePeriod.default())
    leg = rig.connect(owner)
    go = threading.Barrier(2)

    def show() -> None:
        go.wait()
        rig.show(owner, "s1")

    def detach() -> None:
        go.wait()
        rig.disconnect(owner, leg)

    threads = [threading.Thread(target=show), threading.Thread(target=detach)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    return rig


def test_detach_cannot_fall_between_leg_check_and_frame_write() -> None:
    """Race a detach against an owned show; no owned frame is left unscheduled."""
    for attempt in range(_RACES):
        owner = ConnectionId(f"owner-{attempt}")
        rig = _race_show_against_detach(owner)

        rig.clock.now = GracePeriod.default().seconds
        rig.sweep()

        assert not rig.holds_content(owner, "s1"), (
            f"orphaned owned frame, run {attempt}"
        )


def test_detach_drops_request_in_flight_as_provider_lost() -> None:
    rig = Rig(GracePeriod.default())
    leg = _Provider()
    rig.factory.lifecycle.attach(_A, rig.identity("term"), leg, UNOBSERVED)

    rig.disconnect(_A, leg)

    assert leg.ended >= 1
