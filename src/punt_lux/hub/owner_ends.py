"""OwnerEnds — what the close button of an ``owner`` frame means.

A frame declared ``owner`` is ended by its owner. This object holds what that takes:
each frame's generation, the showing each owner was asked about, and the ends owed to
owners that could not be asked. An owner holding a leg to ask is asked once per
showing and the content stays until it clears its scenes; an owner with none is
never waited on, so the caller removes the content and the end stays owed until
acknowledged. An owed owner with an inbox is told there as well, at once or when
its inbox is next created.

It holds no lock: ``FrameLifecycle`` calls it under the store lock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.asked_showings import AskedShowings
from punt_lux.hub.frame_closed import FrameClosed
from punt_lux.hub.frame_end_outcome import FrameEndRefused, FrameEndRelayed
from punt_lux.hub.owed_end_notices import OwedEndNotices
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.messages.end_notices import OwedEnd

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.frame_generations import FrameGenerations
    from punt_lux.hub.owner_inbox_port import PostToOwner
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_ending import FrameEnding
    from punt_lux.wire.model.ids import SceneId

__all__ = ["OwnerEnds", "UserClose"]


@dataclass(slots=True, eq=False)
class UserClose:
    """Clicks queued behind one Display close share its fate under the store lock."""

    request: FrameEndRelayed
    cancelled: bool = False


@final
class OwnerEnds:
    """Generations, pending asks and owed ends for the frames owners declared."""

    _generations: FrameGenerations
    _owed: OwedEndNotices
    _asked: AskedShowings
    _owner_has_leg: Callable[[ConnectionId], bool]
    _post: PostToOwner
    _presses: dict[str, UserClose]
    __slots__ = (
        "_asked",
        "_generations",
        "_owed",
        "_owner_has_leg",
        "_post",
        "_presses",
    )

    def __new__(
        cls,
        generations: FrameGenerations,
        owner_has_leg: Callable[[ConnectionId], bool],
        post: PostToOwner,
    ) -> Self:
        self = super().__new__(cls)
        self._generations = generations
        self._owed = OwedEndNotices()
        self._asked = AskedShowings()
        self._presses = {}
        self._owner_has_leg = owner_has_leg
        self._post = post
        return self

    def decide(
        self, ending: FrameEnding, frame_id: str, scenes: list[SceneId]
    ) -> FrameEndRelayed | FrameEndRefused | None:
        """Decide what closing ``frame_id`` does when its end action is ``owner``.

        Returns ``None`` when the caller is to remove the content: the end action
        is not ``owner``, or the owner has no listen leg and is now owed the end.
        """
        if ending.end_action != "owner":
            return None
        owner = ConnectionScopedId.from_composed(frame_id)
        generation = self._generations.generation_of(frame_id)
        if not self._owner_has_leg(owner.connection_id):
            self._owe(
                owner.connection_id,
                OwedEnd(frame_id=owner.local_id, generation=generation),
            )
            return None
        if not self._asked.ask(frame_id, generation):
            return FrameEndRefused(
                frame_id, "the owner was already asked to end it", tuple(scenes)
            )
        return FrameEndRelayed(
            frame_id, owner.connection_id, owner.local_id, generation
        )

    def owe_lost(self, request: FrameEndRelayed) -> bool:
        """Owe the end to an owner that left before answering; say whether it is owed.

        Nothing is owed when the frame was shown again since the request: the end
        describes a frame that no longer exists.
        """
        if self._generations.generation_of(request.frame_id) != request.generation:
            return False
        self._owe(
            request.owner,
            OwedEnd(frame_id=request.owner_frame, generation=request.generation),
        )
        return True

    def pressed(self, request: FrameEndRelayed) -> None:
        """Record only a Display press accepted for relay to the owner."""
        self._presses[request.frame_id] = UserClose(request)

    def pending_close(self, frame_id: str) -> UserClose | None:
        """Return the user close that a later menu click can wait for."""
        return self._presses.get(frame_id)

    def answered(self, request: FrameEndRelayed, *, still_open: bool) -> None:
        """Free the showing ``request`` asked about: its owner answered or failed.

        An answer for an older showing leaves a newer showing's pending ask alone.
        """
        self._asked.answered(request.frame_id, request.generation)
        press = self._presses.get(request.frame_id)
        if press is not None and press.request is request:
            press.cancelled = still_open
            del self._presses[request.frame_id]

    def reshown(self, frame_id: str) -> None:
        """Drop the ends owed for ``frame_id``: a new showing makes them stale.

        An end names the showing the user closed. Once the frame id is shown again
        that showing is gone, and telling the owner it ended would end the new one.
        """
        self._presses.pop(frame_id, None)
        try:
            owner = ConnectionScopedId.from_composed(frame_id)
        except ValueError:
            return  # a frame no connection composed has no owner to be owed an end
        self._owed.drop_frame(owner.connection_id, owner.local_id)

    def forget(self, frame_id: str) -> None:
        """Drop ``frame_id``'s pending ask: the frame is gone, whatever its showing."""
        self._asked.forget(frame_id)
        self._presses.pop(frame_id, None)

    def owed_to(self, owner: ConnectionId) -> tuple[OwedEnd, ...]:
        """Return every end ``owner`` has not acknowledged."""
        return self._owed.owed_to(owner)

    def post_owed(self, owner: ConnectionId) -> None:
        """Put every end still owed to ``owner`` in its inbox, if it has one."""
        for end in self._owed.owed_to(owner):
            self._tell(owner, end)

    def acknowledge(self, owner: ConnectionId, end: OwedEnd) -> bool:
        """Forget ``end`` for ``owner``; say whether it was still owed."""
        return self._owed.acknowledge(owner, end)

    def _owe(self, owner: ConnectionId, end: OwedEnd) -> None:
        """Keep ``end`` for ``owner``, and post it to the owner's inbox if any."""
        self._owed.owe(owner, end)
        self._tell(owner, end)

    def _tell(self, owner: ConnectionId, end: OwedEnd) -> None:
        """Post ``end`` to ``owner``'s inbox; the debt stays until it is heard."""
        self._post(owner, FrameClosed(end).observer_message())
