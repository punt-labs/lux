"""OwnerEnds — what the close button of an ``owner`` frame means (DES-109).

A frame declared ``owner`` is ended by its owner. This object holds what that takes:
each frame's generation, the owners already asked, and the ends owed to owners that
could not be asked. An owner holding a listen leg is asked once at a time and the
content stays until it clears its scenes; an owner with none is never waited on,
so the caller removes the content and the end stays owed until acknowledged.

It holds no lock: ``FrameLifecycle`` calls it under the store lock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_end_outcome import FrameEndRefused, FrameEndRelayed
from punt_lux.hub.frame_generations import FrameGenerations
from punt_lux.hub.owed_end_notices import OwedEndNotices
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.messages.end_notices import OwedEnd

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_ending import FrameEnding
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId

__all__ = ["FrameEndRemove", "OwnerEnds"]


@final
@dataclass(frozen=True, slots=True)
class FrameEndRemove:
    """The content is to be removed now: its end needs no owner's answer.

    Either the end action is not ``owner``, or the owner holds no listen leg and is
    now owed the end. The caller removes the frame and keeps the owed end as recorded.
    """

    frame_id: str


@final
class OwnerEnds:
    """Generations, pending asks and owed ends for the frames owners declared."""

    _generations: FrameGenerations
    _owed: OwedEndNotices
    _asked: set[str]
    _owner_has_leg: Callable[[ConnectionId], bool]
    __slots__ = ("_asked", "_generations", "_owed", "_owner_has_leg")

    def __new__(cls, owner_has_leg: Callable[[ConnectionId], bool]) -> Self:
        self = super().__new__(cls)
        self._generations = FrameGenerations()
        self._owed = OwedEndNotices()
        self._asked = set()
        self._owner_has_leg = owner_has_leg
        return self

    def generation_of_show(
        self, frame_id: str, *, holds_content: bool
    ) -> FrameGeneration:
        """Return the generation a show into ``frame_id`` belongs to.

        A frame holding content keeps its generation; a show into one that holds
        none starts the next.
        """
        if holds_content:
            return self._generations.current(frame_id)
        return self._generations.next(frame_id)

    def decide(
        self, ending: FrameEnding, frame_id: str, scenes: list[SceneId]
    ) -> FrameEndRelayed | FrameEndRefused | FrameEndRemove:
        """Decide what closing ``frame_id`` does when its end action is ``owner``.

        Returns :class:`FrameEndRemove` when the caller is to remove the content: the
        end action is not ``owner``, or the owner has no listen leg and is now owed
        the end.
        """
        if ending.end_action != "owner":
            return FrameEndRemove(frame_id)
        owner = ConnectionScopedId.from_composed(frame_id)
        generation = self._generations.current(frame_id)
        if not self._owner_has_leg(owner.connection_id):
            self._owed.owe(
                owner.connection_id,
                OwedEnd(frame_id=owner.local_id, generation=generation),
            )
            return None
        if frame_id in self._asked:
            return FrameEndRefused(
                frame_id, "the owner was already asked to end it", tuple(scenes)
            )
        self._asked.add(frame_id)
        return FrameEndRelayed(
            frame_id, owner.connection_id, owner.local_id, generation
        )

    def owe_lost(self, request: FrameEndRelayed) -> bool:
        """Owe the end to an owner that left before answering; say whether it is owed.

        Nothing is owed when the frame was shown again since the request: the end
        describes a frame that no longer exists.
        """
        if self._generations.current(request.frame_id) != request.generation:
            return False
        self._owed.owe(
            request.owner,
            OwedEnd(frame_id=request.owner_frame, generation=request.generation),
        )
        return True

    def answered(self, frame_id: str) -> None:
        """Free ``frame_id`` to be asked again: its owner answered or failed."""
        self._asked.discard(frame_id)

    def owed_to(self, owner: ConnectionId) -> tuple[OwedEnd, ...]:
        """Return every end ``owner`` has not acknowledged."""
        return self._owed.owed_to(owner)

    def acknowledge(self, owner: ConnectionId, end: OwedEnd) -> None:
        """Forget ``end`` for ``owner``."""
        self._owed.acknowledge(owner, end)
