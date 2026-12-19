"""ConnectGates -- the cross-host checks a Connect passes before it identifies."""

from __future__ import annotations

import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.cross_host_verification import CrossHostVerification

if TYPE_CHECKING:
    import socket

    from punt_lux.wire.model import ConnectMessage
    from punt_lux.wire.model.identity import HubId

__all__ = ["ConnectGates"]


@final
class ConnectGates:
    """T6 and Gate 2: a Connect either passes or is refused with a reason.

    Both close the connection before it can become an identified client, the
    state content-bearing messages require. A same-host (``AF_UNIX``) connection
    is untouched by either.
    """

    _verification: CrossHostVerification
    __slots__ = ("_verification",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._verification = CrossHostVerification()
        return self

    def refusal(
        self, sock: socket.socket, message: ConnectMessage, hub: HubId
    ) -> str | None:
        """Return why ``message`` from ``sock`` must be refused; ``None`` to pass.

        T6: a TLS peer may never declare ``kind="test"``; that backdoor rests on
        the local socket's ``0700`` permission, which a network does not carry.
        Gate 2: a TLS peer's declared ``hub_id`` must match the hostname its
        handshake verified.
        """
        if isinstance(sock, ssl.SSLSocket) and message.kind == "test":
            return "cross-host test-kind connect refused"
        if self._verification.reject_unless_verified(sock, hub):
            return f"cross-host hostname verification failed (hub_id={hub.hostname!r})"
        return None
