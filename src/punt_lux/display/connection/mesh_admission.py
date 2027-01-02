"""Bind a TLS connection to the first Hub identity admitted by the Display."""

from __future__ import annotations

import ssl
from typing import TYPE_CHECKING, Self, final

from cryptography import x509

from punt_lux.display.connection.arrivals import ClientIdentified
from punt_lux.wire.model.identity import HubIdToken

if TYPE_CHECKING:
    import socket

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.frame_handler import FrameDecision
    from punt_lux.wire.model.messages.connect_message import (
        ConnectMessage,
        MeshDeclaration,
    )

__all__ = ["MeshAdmission"]


@final
class MeshAdmission:
    """Remember the original declaration even across re-identification and rename."""

    _bound: dict[ClientGeneration, ClientIdentified]
    __slots__ = ("_bound",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._bound = {}
        return self

    def departed(self, generation: ClientGeneration) -> None:
        """Forget a retired socket, leaving durable membership untouched."""
        self._bound.pop(generation, None)

    def live(self) -> frozenset[ClientGeneration]:
        """Snapshot return addresses for one serialized registration."""
        return frozenset(self._bound)

    def reassigns(self, generation: ClientGeneration, message: ConnectMessage) -> bool:
        """Detect a changed transport or store identity before Hub preemption."""
        original = self._bound.get(generation)
        if original is None or message.kind == "test":
            return False
        if not self._same_host(original, message):
            return False
        if message.kind != "hub" or message.hub_id != original.hub.wire_token:
            return True
        return message.hub_instance_id not in ("", original.hub_instance_id)

    @staticmethod
    def _same_host(original: ClientIdentified, message: ConnectMessage) -> bool:
        """Leave invalid names and foreign hosts to the ordinary TLS gates."""
        try:
            return (
                HubIdToken(message.hub_id).resolve().hostname == original.hub.hostname
            )
        except ValueError:
            return False

    def identify(
        self, sock: socket.socket, decision: FrameDecision
    ) -> ClientIdentified | None:
        """Use only authenticated Hub arrivals, including ordinary Connect frames."""
        if (
            not isinstance(sock, ssl.SSLSocket)
            or sock.context.verify_mode != ssl.CERT_REQUIRED
        ):
            return None
        for arrival in decision.arrivals:
            if isinstance(arrival, ClientIdentified):
                self._bound.setdefault(arrival.generation, arrival)
                return arrival
        return None

    def permits(
        self,
        sock: socket.socket,
        arrival: ClientIdentified,
        declaration: MeshDeclaration,
    ) -> bool:
        """Match the original store, current declaration and the verified host."""
        if self._bound.get(arrival.generation) != arrival:
            return False
        if (arrival.hub.hostname, arrival.hub_instance_id) != (
            declaration.peer.hostname,
            declaration.peer.instance_id,
        ):
            return False
        return declaration.action == "withdraw" or self._dual_role(sock)

    @staticmethod
    def _dual_role(sock: socket.socket) -> bool:
        if not isinstance(sock, ssl.SSLSocket) or sock.version() != "TLSv1.3":
            return False
        raw = sock.getpeercert(binary_form=True)
        if not raw:
            return False
        try:
            leaf = x509.load_der_x509_certificate(raw)
            roles = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            return {x509.OID_SERVER_AUTH, x509.OID_CLIENT_AUTH}.issubset(roles)
        except (ValueError, x509.ExtensionNotFound):
            return False
