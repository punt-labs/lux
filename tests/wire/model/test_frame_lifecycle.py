"""FrameLifecycle expiry is tear-down-safe: a failing tear-down strands no frame.

``expire_due`` peeks the due frames, tears each down, and disarms it only after a
successful tear-down. So a tear-down that raises leaves that frame's deadline
armed to be retried on the next sweep, and frames the loop had not yet reached
keep their deadlines too — none is consumed-but-not-torn-down. These cases drive
that with a remover that raises for a chosen scene.
"""

from __future__ import annotations

from typing import Self, final

from punt_lux.hub.frame_lifecycle import FrameLifecycle, OwnerChannels
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.hub.store_lock import StoreLock
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.wire.model.held_scenes import HeldScenes


@final
class FakeClock:
    """A settable monotonic clock: the test moves time by ``advance``."""

    _now: float
    __slots__ = ("_now",)

    def __new__(cls, start: float = 0.0) -> Self:
        self = super().__new__(cls)
        self._now = start
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


@final
class _Remover:
    """A subtree remover that records tear-downs and can raise for one scene."""

    _fail_on: SceneId | None
    _torn: list[SceneId]
    __slots__ = ("_fail_on", "_torn")

    def __new__(cls, fail_on: SceneId | None = None) -> Self:
        self = super().__new__(cls)
        self._fail_on = fail_on
        self._torn = []
        return self

    @property
    def torn(self) -> list[SceneId]:
        return self._torn

    def stop_failing(self) -> None:
        self._fail_on = None

    def drop_scene_roots(self, scene_id: SceneId) -> None:
        if scene_id == self._fail_on:
            msg = f"tear-down boom for {scene_id}"
            raise RuntimeError(msg)
        self._torn.append(scene_id)


def _lifecycle(clock: FakeClock, remover: _Remover) -> FrameLifecycle:
    return FrameLifecycle(
        ScenePresentationRegistry(),
        remover,
        clock,
        GraceSetting(GracePeriod.default()),
        StoreLock(),
        HeldScenes(),
        OwnerChannels(lambda _owner: False, lambda _owner, _message: False),
    )


def test_expire_due_leaves_a_failed_frame_armed_and_returns_nothing() -> None:
    clock = FakeClock()
    remover = _Remover(fail_on=SceneId("s"))
    fl = _lifecycle(clock, remover)
    fl.present(SceneId("s"), ScenePresentation(frame_id="f"), 1.0)

    clock.advance(1.0)
    # The tear-down fails; it is caught, so expire_due returns nothing (the frame
    # is not in the repaint set) and the deadline is left armed — not consumed.
    assert fl.expire_due() == frozenset()

    remover.stop_failing()
    assert fl.expire_due() == frozenset({SceneId("s")})  # retried and retired


def test_a_failed_teardown_still_repaints_the_other_frames() -> None:
    clock = FakeClock()
    remover = _Remover(fail_on=SceneId("bad"))
    fl = _lifecycle(clock, remover)
    fl.present(SceneId("good"), ScenePresentation(frame_id="fg"), 1.0)
    fl.present(SceneId("bad"), ScenePresentation(frame_id="fb"), 1.0)

    clock.advance(1.0)
    # The bad frame's tear-down fails, but the good frame is torn down AND returned
    # — so the caller repaints it. A failure on one frame never strands another
    # (torn down on the Hub yet dropped from the repaint set), whatever the order.
    returned = fl.expire_due()
    assert returned == frozenset({SceneId("good")})
    assert SceneId("good") in remover.torn
    assert SceneId("bad") not in remover.torn

    remover.stop_failing()
    assert fl.expire_due() == frozenset({SceneId("bad")})  # bad retried, retired


def test_frame_id_for_local_reads_through_to_the_registry() -> None:
    # raise_frame's id resolution, exercised through the lock this class adds
    # over the registry's own frame_id_for_local (see test_scene_presentation.py
    # for the resolution behavior itself).
    clock = FakeClock()
    fl = _lifecycle(clock, _Remover())
    fl.present(SceneId("c1\x1fboard"), ScenePresentation(frame_id="c1\x1fboard"), None)

    c1 = ConnectionId("c1")
    assert fl.frame_id_for_local("board", connection=c1) == "c1\x1fboard"
    assert fl.frame_id_for_local("never-shown", connection=c1) is None


def test_scenes_in_frame_reads_the_registrys_entry_order() -> None:
    lifecycle = _lifecycle(FakeClock(), _Remover())
    lifecycle.record(SceneId("s1"), ScenePresentation(frame_id="f"))
    lifecycle.record(SceneId("s2"), ScenePresentation(frame_id="f"))

    assert lifecycle.scenes_in_frame("f") == [SceneId("s1"), SceneId("s2")]
