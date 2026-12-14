"""OwnedFrameGrace — the period an owned frame outlives its owner's last leg (DES-109).

An owner that declared a frame ``owned`` tied its content to its connection. When
that connection's listen leg goes, the content is not removed at once: a daemon
that restarts reconnects as the same identity within seconds and expects its
windows still there. The frame is scheduled for removal one :class:`GracePeriod`
out; the owner's return cancels it. Detached frames are never scheduled.

This component owns only the deadlines, on the monotonic clock, beside the TTL
deadlines of :class:`~punt_lux.hub.frame_expiry.FrameExpiry`; the caller holds the
store lock, so scheduling, cancelling and sweeping are atomic against a show.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.frame_expiry import FrameExpiry
    from punt_lux.hub.grace_setting import GraceSetting
    from punt_lux.hub.scene_presentation import ScenePresentationRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.ids import SceneId

__all__ = ["OwnedFrameGrace"]


@final
class OwnedFrameGrace:
    """Schedule, cancel and report the removal of an absent owner's frames."""

    _frames: ScenePresentationRegistry
    _deadlines: FrameExpiry
    _holds_roots: Callable[[SceneId], bool]
    _period: GraceSetting
    __slots__ = ("_deadlines", "_frames", "_holds_roots", "_period")

    def __new__(
        cls,
        frames: ScenePresentationRegistry,
        deadlines: FrameExpiry,
        holds_roots: Callable[[SceneId], bool],
        period: GraceSetting,
    ) -> Self:
        self = super().__new__(cls)
        self._frames = frames
        self._deadlines = deadlines
        self._holds_roots = holds_roots
        self._period = period
        return self

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Schedule removal of every owned frame ``connection_id`` created.

        A frame already scheduled keeps its first deadline: a second departure
        signal (the leg's detach, then the session's removal) never extends it.
        """
        for frame_id in self._frames.owned_frame_ids(connection_id, self._holds_roots):
            if not self._deadlines.is_armed(frame_id):
                self._deadlines.arm(frame_id, self._period.seconds)

    def owner_returned(self, connection_id: ConnectionId) -> None:
        """Cancel the scheduled removal of every frame ``connection_id`` created.

        A frame whose period already ran out stays scheduled: its owner was gone for
        the whole period, so a reconnect that beats the sweep by moments must not
        keep it.
        """
        prefix = f"{connection_id}{ID_SEPARATOR}"
        for frame_id in self._deadlines.armed_frames() - self._deadlines.due_frames():
            if frame_id.startswith(prefix):
                self._deadlines.disarm(frame_id)

    def disarm(self, frame_id: str) -> None:
        """Forget ``frame_id``'s scheduled removal; its frame is gone."""
        self._deadlines.disarm(frame_id)

    def due_frames(self) -> frozenset[str]:
        """Return the frames whose owner has been away for the whole period."""
        return self._deadlines.due_frames()

    def seconds_until_next(self) -> float | None:
        """Return the wait until the soonest scheduled removal, or None."""
        return self._deadlines.seconds_until_next()
