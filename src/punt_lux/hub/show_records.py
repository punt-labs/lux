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

from collections import defaultdict
from contextlib import suppress
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_gone_error import FrameGoneError
from punt_lux.hub.owner_shows import OwnerShows
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.operations.show_outcome import ShowOutcome

__all__ = ["ShowRecords"]


@final
class ShowRecords:
    """Show outcomes per owner identity, and the held push number per frame."""

    _shows: defaultdict[ConnectionId, OwnerShows]
    _pushes: dict[str, PushNumber]
    __slots__ = ("_pushes", "_shows")

    def __new__(cls, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._shows = defaultdict(lambda: OwnerShows(clock))
        self._pushes = {}
        return self

    def recording(
        self,
        owner: ConnectionId,
        request: ShowRequestId | None,
        apply: Callable[[], FrameGeneration],
    ) -> FrameGeneration:
        """Run ``apply`` for a show, and record what became of ``request``.

        The caller holds the store lock, so nothing answers the request between its
        admission and its record. A request already answered unknown is refused
        before ``apply`` runs; one whose ``apply`` raises is dropped. A show that
        named no request just runs.

        Raises:
            ShowAnsweredError: ``request`` was answered unknown; nothing is applied.
        """
        if request is None:
            return apply()
        return self._shows[owner].recording(request, apply)

    def refused(self, owner: ConnectionId, request: ShowRequestId | None) -> None:
        """Note that a show was refused before it reached the store."""
        if request is not None:
            self._shows[owner].refused(request)

    def outcome(
        self,
        owner: ConnectionId,
        request: ShowRequestId,
        kept: tuple[KeptFrame, ...],
    ) -> ShowOutcome:
        """Answer what became of ``request``, finally; the answer is read once."""
        return self._shows[owner].resolve(request, kept)

    def admit_push(
        self, frame_id: str, number: PushNumber, *, has_content: bool
    ) -> bool:
        """Take ``number`` as the frame's held push number if it is newer.

        A number under another nonce is another owner process, whose counter starts
        again, so it applies whatever its value and replaces the one held.

        Raises:
            FrameGoneError: the frame holds no content: a push updates a frame and
                never opens one.
        """
        self._require_content(has_content=has_content)
        held = self._pushes.get(frame_id)
        if held is not None and not number.supersedes(held):
            return False
        self._pushes[frame_id] = number
        return True

    @staticmethod
    def _require_content(*, has_content: bool) -> None:
        """Refuse a push into a frame that holds nothing for it to update."""
        if not has_content:
            raise FrameGoneError

    def showing_again(self, frame_id: str) -> None:
        """Forget the held push number: a new showing starts a new run of numbers."""
        self._pushes.pop(frame_id, None)

    def forget_owners_of(self, frame_ids: Iterable[str]) -> None:
        """Drop everything held for the owner of each frame whose grace has expired.

        A frame id no connection composed names no owner, and is skipped.
        """
        for frame_id in frame_ids:
            with suppress(ValueError):
                owner = ConnectionScopedId.from_composed(frame_id).connection_id
                self._shows.pop(owner, None)
