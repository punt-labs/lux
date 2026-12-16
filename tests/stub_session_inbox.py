"""``StubSessionInbox`` -- a bound session inbox that returns one preset message."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["StubSessionInbox"]


@final
class StubSessionInbox:
    """An inbox whose every wait returns ``message`` and records its timeout."""

    _message: ObserverMessage | None
    _timeouts: list[float]
    __slots__ = ("_message", "_timeouts")

    def __new__(cls, message: ObserverMessage | None = None) -> Self:
        self = super().__new__(cls)
        self._message = message
        self._timeouts = []
        return self

    @property
    def timeouts(self) -> list[float]:
        """Return the timeout of each wait taken so far, in order."""
        return self._timeouts

    def bind(self, connection_id: ConnectionId) -> StubSessionInbox:
        """Serve as the ``bind_inbox`` port: every connection gets this inbox."""
        del connection_id
        return self

    async def take(self, timeout: float) -> ObserverMessage | None:
        """Return the preset message, recording ``timeout``."""
        self._timeouts.append(timeout)
        return self._message
