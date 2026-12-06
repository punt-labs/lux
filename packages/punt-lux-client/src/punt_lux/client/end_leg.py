"""EndLeg — the listen-leg side of an owner's end handling (DES-109).

The Hub's relayed ``frame.end`` requests arrive on the owner's listen leg and are
served as tasks, one each, so the receive loop keeps reading and renewing the lease.
When a handshake's owed end could not be handled, the owner leaves the leg and
retries; this object also keeps count of those failures, so the wait between
attempts grows instead of looping.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.client.request_server import RequestServer

if TYPE_CHECKING:
    from punt_lux.client.request_server import RequestHandler
    from punt_lux.wire.model.messages.relay_frames import RequestFrame

__all__ = ["EndLeg", "Sender"]

# The wait after a handshake whose owed end failed doubles from the first to the cap.
_BASE_RETRY_SECONDS = 0.1
_MAX_RETRY_SECONDS = 5.0


class Sender(Protocol):
    """The one method of a connection an owner's end handling needs."""

    async def send(self, text: str, /) -> None:
        """Send one text frame."""
        ...


@final
class EndLeg:
    """Serve relayed end requests, and pace the retries of a failed handshake."""

    _requests: RequestServer
    _failures: int
    __slots__ = ("_failures", "_requests")

    def __new__(cls, serve: RequestHandler) -> Self:
        self = super().__new__(cls)
        self._requests = RequestServer(serve)
        self._failures = 0
        return self

    def bind(self, connection: Sender) -> None:
        """Answer on ``connection`` from now on; each session binds its own."""
        self._requests.bind(connection)

    def start(self, frame: RequestFrame) -> None:
        """Serve one relayed end request as a task; the receive loop goes on."""
        self._requests.start(frame)

    def cancel_all(self) -> None:
        """Cancel the requests still in flight when the session ends."""
        self._requests.cancel_all()

    def retry_delay(self) -> float:
        """Count a handshake whose owed end failed; return the wait before the next."""
        self._failures += 1
        return float(min(_BASE_RETRY_SECONDS * 2**self._failures, _MAX_RETRY_SECONDS))

    def settled(self) -> None:
        """Note that every owed end of a handshake was handled."""
        self._failures = 0
