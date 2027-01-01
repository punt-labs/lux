"""Bind a Display menu click to one show by its listening client."""

from __future__ import annotations

import secrets
from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

from punt_lux.hub.show_answered_error import ExpiredLaunchError
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.store_lock import StoreLock
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.scope import Scope


class RoomLookup(Protocol):
    """Resolve a resident at the instant the Hub creates its frame."""

    def room_for(self, scope: Scope) -> str | None: ...


@runtime_checkable
class PlacedStore(Protocol):
    """A Hub with a local record of Display decisions."""

    @property
    def rooms(self) -> RoomLookup: ...


@dataclass(frozen=True, slots=True)
class _Click:
    owner: ConnectionId
    connected: float
    room: str
    deadline: float

    def matches(self, owner: ConnectionId, connected: float, now: float) -> bool:
        return (
            self.owner == owner and self.connected == connected and now < self.deadline
        )


@final
class ClickLaunches:
    """Issue opaque handles. Never infer a launch from the client's next write."""

    _pending: OrderedDict[str, _Click]
    _clients: HubClientRegistry
    _lock: StoreLock
    _clock: Callable[[], float]
    __slots__ = ("_clients", "_clock", "_lock", "_pending")

    def __new__(
        cls, clients: HubClientRegistry, lock: StoreLock, clock: Callable[[], float]
    ) -> Self:
        self = super().__new__(cls)
        self._clients, self._lock, self._clock = clients, lock, clock
        self._pending = OrderedDict()
        return self

    def issue(self, owner: ConnectionId, room: str) -> str:
        """Give a live session one minute to show the window it was asked for."""
        with self._lock.write():
            client = self._clients.session_of(owner)
            if client is None or not room:
                return ""
            key = secrets.token_urlsafe(32)
            self._pending[key] = _Click(
                owner, client.connected_at, room, self._clock() + 60
            )
            if len(self._pending) > 1024:
                self._pending.popitem(last=False)
            return key

    def resolve(self, store: object, scope: Scope) -> str | None:
        """Consume exactly this click, or copy a resident's current placement.

        Raises:
            ExpiredLaunchError: the supplied handle is unusable by this session.
        """
        if not scope.launch:
            if isinstance(store, PlacedStore):
                room = store.rooms.room_for(scope)
                return "" if scope.origin and not room else room
            return None
        with self._lock.write():
            client = self._clients.session_of(scope.connection_id)
            click = self._pending.get(scope.launch)
            if (
                client
                and click
                and click.matches(
                    scope.connection_id, client.connected_at, self._clock()
                )
            ):
                return self._pending.pop(scope.launch).room
            raise ExpiredLaunchError

    def supplies_seat(self, scope: Scope, frame_id: str) -> bool:
        """Distinguish a launched window from an independent output panel.

        A terminal link uses the same registered window as its menu command.
        Registration alone grants no Room to the listening process.
        """
        if scope.launch:
            return True
        if not scope.origin:
            return False
        client = self._clients.session_of(scope.connection_id)
        return client is not None and any(
            entry.frame_id is not None
            and ConnectionScopedId.compose(scope.connection_id, entry.frame_id)
            == frame_id
            for entry in client.callbacks
        )
