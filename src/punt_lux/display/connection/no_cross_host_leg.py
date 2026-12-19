"""NoCrossHostLeg -- the leg of a Display that never opted into cross-host."""

from __future__ import annotations

import socket
from typing import final

__all__ = ["NoCrossHostLeg"]


@final
class NoCrossHostLeg:
    """Nothing to pump or close: no listener is configured (fail closed)."""

    __slots__ = ()

    @property
    def wait_seconds(self) -> float:
        """No bound of its own: the loop's idle wait applies."""
        return float("inf")

    @staticmethod
    def pump() -> tuple[socket.socket, ...]:
        """Return no sockets."""
        return ()

    def shutdown(self) -> None:
        """Do nothing: no listen socket exists."""
