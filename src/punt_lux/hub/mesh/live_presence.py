"""Bridge the locked Hub store to its mesh event loop for one server lifetime."""

from __future__ import annotations

import asyncio
import re
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.wire.operations.room_status import RemoteParticipant

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.hub.mesh.dispatch import BoardHandler, ReadHandler
    from punt_lux.hub.room_placement import RoomPlacements


@final
class LivePresence:
    """Wake a dispatcher from Display or HTTP threads without blocking them."""

    _rooms: RoomPlacements
    _dispatch: MeshDispatch
    _loop: asyncio.AbstractEventLoop
    _active: bool
    __slots__ = ("_active", "_dispatch", "_loop", "_rooms")

    def __new__(
        cls,
        rooms: RoomPlacements,
        board: BoardHandler | None = None,
        *,
        reads: ReadHandler | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._dispatch = MeshDispatch(rooms.placements, board, reads=reads)
        self._active = False
        return self

    @contextmanager
    def running(self) -> Generator[MeshDispatch]:
        """Bind before serving peers and detach before closing the Hub loop."""
        self._loop = asyncio.get_running_loop()
        self._active = True
        self._rooms.bind_presence(self._changed, self._remote)
        try:
            yield self._dispatch
        finally:
            self._active = False
            self._rooms.bind_presence(lambda _layout: None, lambda _layout, _room: ())

    def _changed(self, layout: str) -> None:
        if self._active and layout:
            self._loop.call_soon_threadsafe(self._wake, layout)

    def _wake(self, layout: str) -> None:
        if self._active:
            self._dispatch.changed(layout)

    def _remote(self, layout: str, room: str) -> tuple[RemoteParticipant, ...]:
        if not self._active or not layout or not room:
            return ()
        return tuple(
            RemoteParticipant(hub_id=hub, lifetime=key)
            for hub, key in sorted(self._dispatch.residents(layout, room))
            if re.fullmatch("[a-f0-9]{32}", key)
        )
