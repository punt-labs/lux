"""OwedEndNotices — the ends the Hub owes each owner until it acknowledges them.

When the user closes a frame whose end action is ``owner``, the owner must learn it
ended: a notice is kept for that owner until the owner says its end handler ran.
Delivery is at least once. A notice is never forgotten when it is sent, only when
it is acknowledged, so a leg that drops between the two is listed again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.end_notices import OwedEnd

__all__ = ["OwedEndNotices"]


@final
class OwedEndNotices:
    """``owner → the ends it has not acknowledged``, oldest first."""

    _owed: dict[ConnectionId, dict[OwedEnd, None]]
    __slots__ = ("_owed",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._owed = {}
        return self

    def owe(self, owner: ConnectionId, end: OwedEnd) -> None:
        """Keep ``end`` for ``owner`` until it acknowledges it. Idempotent."""
        self._owed.setdefault(owner, {})[end] = None

    def owed_to(self, owner: ConnectionId) -> tuple[OwedEnd, ...]:
        """Return every end ``owner`` has not acknowledged."""
        return tuple(self._owed.get(owner, {}))

    def acknowledge(self, owner: ConnectionId, end: OwedEnd) -> bool:
        """Forget ``end`` for ``owner``; say whether it was still owed.

        An end for another generation of the same frame stays owed.
        """
        if end not in (held := self._owed.get(owner, {})):
            return False
        del held[end]
        if not held:
            del self._owed[owner]
        return True

    def drop_frame(self, owner: ConnectionId, frame_id: str) -> None:
        """Forget every end ``owner`` is owed for ``frame_id``, whatever its showing."""
        ends = filter(lambda end: end.frame_id == frame_id, self._owed.get(owner, ()))
        for end in tuple(ends):
            self.acknowledge(owner, end)
