"""OwnedFrameGrace — the period an owned frame outlives its owner's presence.

An owner that declared a frame ``owned`` tied its content to its connection. When
that owner goes, by losing the leg it is asked on or by its session departing, the
content is not removed at once: a daemon that restarts reconnects as the same
identity within seconds and expects its windows still there. The frame is
scheduled for removal one :class:`GracePeriod` out; the owner's return
cancels it. Detached frames are never scheduled.

This component owns only the deadlines, on the monotonic clock, beside the TTL
deadlines of :class:`~punt_lux.hub.frame_expiry.FrameExpiry`; the caller holds the
store lock, so scheduling, cancelling and sweeping are atomic against a show.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.released_elements import ReleasedElements
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from punt_lux.hub.frame_expiry import FrameExpiry
    from punt_lux.hub.grace_setting import GraceSetting
    from punt_lux.hub.owner import Owner
    from punt_lux.hub.scene_contents import SceneContents
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["OwnedFrameGrace"]


@final
class OwnedFrameGrace:
    """Schedule, cancel and report the removal of an absent owner's frames."""

    _frames: ScenePresentationRegistry
    _deadlines: FrameExpiry
    _scenes: SceneContents
    _period: GraceSetting
    _released: ReleasedElements
    __slots__ = ("_deadlines", "_frames", "_period", "_released", "_scenes")

    def __new__(
        cls,
        frames: ScenePresentationRegistry,
        deadlines: FrameExpiry,
        scenes: SceneContents,
        period: GraceSetting,
    ) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._deadlines = deadlines
        self._scenes = scenes
        self._period = period
        self._released = ReleasedElements(frames, scenes)
        return self

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Schedule removal of every owned frame ``connection_id`` created.

        A frame already scheduled keeps its first deadline: a second departure
        signal (the leg's detach, then the session's removal) never extends it.

        The elements ``connection_id`` owns in those frames are remembered with the
        scheduled removal, so a return can take back exactly them. The memory is
        not ownership: it holds keys, and ends with the removal or the return.
        """
        frame_ids = self._frames.owned_frame_ids(
            connection_id, self._scenes.holds_roots
        )
        for frame_id in frame_ids:
            if not self._deadlines.is_armed(frame_id):
                self._deadlines.arm(frame_id, self._period.seconds)
        self._released.remember(frame_ids, connection_id)

    def owner_returned(self, owner: Owner) -> None:
        """Cancel the scheduled removal of every frame ``owner`` created.

        ``owner`` takes back the elements it owned when it left, those still
        unowned; an element another connection claimed or contributed keeps its
        owner or stays unowned. A frame whose period already ran out stays
        scheduled: its owner was gone for the whole period, so a reconnect that
        beats the sweep by moments must not keep it, and gets nothing back.
        """
        for frame_id in sorted(self._cancellable(owner.connection_id)):
            self._deadlines.disarm(frame_id)
            for scene_id, held in self._released.take(frame_id).items():
                self._scenes.adopt(scene_id, held, owner)

    def _cancellable(self, connection_id: ConnectionId) -> frozenset[str]:
        """Return ``connection_id``'s scheduled frames whose period has not run out."""
        prefix = f"{connection_id}{ID_SEPARATOR}"
        pending = self._deadlines.armed_frames() - self._deadlines.due_frames()
        return frozenset(f for f in pending if f.startswith(prefix))

    def disarm(self, frame_id: str) -> None:
        """Forget ``frame_id``'s scheduled removal and what it remembered."""
        self._deadlines.disarm(frame_id)
        self._released.forget(frame_id)

    def due_frames(self) -> frozenset[str]:
        """Return the frames whose owner has been away for the whole period."""
        return self._deadlines.due_frames()

    def cleanup_due(self) -> frozenset[str]:
        """Return absent owners' frames ready for removal."""
        return self._deadlines.cleanup_due()

    def defer_cleanup(self, frame_id: str) -> None:
        """Delay removal without extending the owner's grace period."""
        self._deadlines.defer_cleanup(frame_id)

    def seconds_until_next(self) -> float | None:
        """Return the wait until the soonest scheduled removal, or None."""
        return self._deadlines.seconds_until_next()
