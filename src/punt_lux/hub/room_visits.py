"""Track the uninterrupted placement of each caller independently."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.room_writer import WriterSocket
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.scope import Scope


@final
@dataclass(frozen=True, slots=True)
class RoomContact:
    """Check a visit without recording a new host or renewing a lease."""

    scope: Scope

    def matches(self, session: ClientSession | None) -> bool:
        """Require a live caller or a locally observed, consistent REST read."""
        if self.scope.reader_identity is None:
            return session is not None
        return self._reader_matches(session)

    def _reader_matches(self, session: ClientSession | None) -> bool:
        try:
            WriterSocket.observed(self.scope)
        except ValueError:
            return False
        if session is None:
            # Placement still requires a live terminal or an explicitly placed
            # outside CLI window that survived its owner's lease.
            return True
        # In-process windows (including the demo) have no transport history.
        # A declared host is never a substitute for an observed address.
        hosts = session.client_hosts.names
        return session.identity == self.scope.reader_identity and (
            not hosts or self.scope.client_host.address in hosts
        )


@final
class RoomVisits:
    """Issue fresh revisions after a move, departure or connection replacement.

    The Hub's store lock protects all methods. A terminal origin distinguishes
    two CLI processes sharing one connection identity. Only active requests
    and observers need a revision, so visits are recorded on first lookup.
    """

    _serial: int
    _live: dict[tuple[ConnectionId, str], tuple[str, int]]
    __slots__ = ("_live", "_serial")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._serial = 0
        self._live = {}
        return self

    def revision(self, scope: Scope, window: str) -> int:
        """Return a stable number for one caller's uninterrupted visit."""
        # Service windows share a listener, but a move or close invalidates
        # only events from that particular showing. A composed window id can
        # never collide with a terminal id.
        return self._revision(
            scope, window, window if scope.files_session else scope.origin.session
        )

    def click_revision(self, scope: Scope, window: str) -> int:
        """Bind a terminal action to the clicked frame, even with two views."""
        return self._revision(scope, window, window)

    def _revision(self, scope: Scope, window: str, source: str) -> int:
        key = scope.connection_id, source
        held = self._live.get(key)
        if held and held[0] == window:
            return held[1]
        self._serial += 1
        self._live[key] = window, self._serial
        return self._serial

    def moved(self, window: str) -> None:
        """Retire every caller placed by this window and no other callers."""
        for key, (frame, _) in tuple(self._live.items()):
            if frame == window:
                del self._live[key]

    def clear(self) -> None:
        """Invalidate every stay without ever reusing a revision."""
        self._live.clear()

    def disconnect(self, owner: ConnectionId) -> None:
        """Retire calls by this connection and calls relying on its windows."""
        prefix = f"{owner}{ID_SEPARATOR}"
        for key, (frame, _) in tuple(self._live.items()):
            if key[0] == owner or frame.startswith(prefix):
                del self._live[key]
