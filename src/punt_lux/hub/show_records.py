"""ShowRecords — what the Hub remembers of owners' shows and pushes.

Two memories, both about what an owner process sent into frames it owns. One is the
outcome of each show request, kept per owner identity (:class:`OwnerShows`). The
other is the push number the Hub holds for each frame, so a replay that arrives
after a newer push is a no-op and a restarted owner's first push is not mistaken
for an old one.

The record outlives the owner's leg and ends when the identity's reconnect grace
expires: the frames it describes are removed then. It holds no lock; the caller
holds the store lock.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.owner_shows import OwnerShows

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.operations.show_outcome import ShowOutcome

__all__ = ["ShowRecords"]


@final
class ShowRecords:
    """Show outcomes per owner identity, and the held push number per frame."""

    _clock: Callable[[], float]
    _shows: dict[ConnectionId, OwnerShows]
    _pushes: dict[str, PushNumber]
    __slots__ = ("_clock", "_pushes", "_shows")

    def __new__(cls, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._shows = {}
        self._pushes = {}
        return self

    def admit_show(self, owner: ConnectionId, request: ShowRequestId) -> bool:
        """Take ``request`` as pending, or refuse it: it was answered unknown."""
        return self._of(owner).admit(request)

    def show_applied(
        self, owner: ConnectionId, request: ShowRequestId, generation: FrameGeneration
    ) -> None:
        """Record that ``request`` installed ``generation``."""
        self._of(owner).applied(request, generation)

    def show_dropped(self, owner: ConnectionId, request: ShowRequestId) -> None:
        """Record that ``request`` was refused and will never be applied."""
        self._of(owner).dropped(request)

    def still_wanted(self, owner: ConnectionId, request: ShowRequestId) -> bool:
        """Return whether nobody dropped ``request`` since it was admitted."""
        return self._of(owner).still_pending(request)

    def outcome(
        self,
        owner: ConnectionId,
        request: ShowRequestId,
        kept: tuple[KeptFrame, ...],
    ) -> ShowOutcome:
        """Answer what became of ``request``, finally; the answer is read once."""
        return self._of(owner).resolve(request, kept)

    def admit_push(self, frame_id: str, number: PushNumber) -> bool:
        """Take ``number`` as the frame's held push number if it is newer.

        A number under another nonce is another owner process, whose counter starts
        again, so it applies whatever its value and replaces the one held.
        """
        held = self._pushes.get(frame_id)
        if held is not None and not number.supersedes(held):
            return False
        self._pushes[frame_id] = number
        return True

    def showing_again(self, frame_id: str) -> None:
        """Forget the held push number: a new showing starts a new run of numbers."""
        self._pushes.pop(frame_id, None)

    def forget_owner(self, owner: ConnectionId) -> None:
        """Drop everything held for ``owner``: its reconnect grace has expired."""
        self._shows.pop(owner, None)

    def _of(self, owner: ConnectionId) -> OwnerShows:
        return self._shows.setdefault(owner, OwnerShows(self._clock))
