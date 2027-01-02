"""NewClients -- where the connection loop's new clients come from."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    import socket

    from punt_lux.display.connection.cross_host_leg import CrossHostLeg
    from punt_lux.display.connection.no_cross_host_leg import NoCrossHostLeg

logger = logging.getLogger(__name__)

__all__ = ["NewClients"]


@final
class NewClients:
    """The Unix listener and the cross-host leg, offered to the loop as one source."""

    _listener: socket.socket
    _cross_host: CrossHostLeg | NoCrossHostLeg
    __slots__ = ("_cross_host", "_listener")

    def __new__(
        cls, listener: socket.socket, cross_host: CrossHostLeg | NoCrossHostLeg
    ) -> Self:
        self = super().__new__(cls)
        listener.settimeout(0.0)
        self._listener = listener
        self._cross_host = cross_host
        return self

    @property
    def listener(self) -> socket.socket:
        """The Unix socket the loop waits on for new clients."""
        return self._listener

    @property
    def wait_seconds(self) -> float:
        """The longest the cross-host leg lets the loop sleep."""
        return self._cross_host.wait_seconds

    def accept(self, readable: list[socket.socket]) -> list[socket.socket]:
        """Return the new clients: Unix ones if ready, then verified TLS ones."""
        arrived = self._unix_clients() if self._listener in readable else []
        return [*arrived, *self._cross_host.pump()]

    def shutdown(self) -> None:
        """Close the cross-host leg's own sockets."""
        self._cross_host.shutdown()

    def _unix_clients(self) -> list[socket.socket]:
        accepted: list[socket.socket] = []
        while True:
            try:
                sock, _ = self._listener.accept()
            except (BlockingIOError, InterruptedError):
                return accepted
            except OSError:
                logger.exception("accept failed")
                return accepted
            accepted.append(sock)
