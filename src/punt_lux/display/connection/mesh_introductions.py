"""Introduce enrolled, consenting Hubs after the Display's identity gates."""

from __future__ import annotations

import logging
import ssl
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import TYPE_CHECKING, Self, final

from cryptography import x509

from punt_lux.display.connection.arrivals import ClientIdentified
from punt_lux.display.connection.mesh_membership import MeshMembership
from punt_lux.display.connection.outbound import Reply
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.wire.model.messages.connect_message import (
    ConnectMessage,
    MeshRefused,
    MeshRosterMessage,
)

if TYPE_CHECKING:
    from punt_lux.display.connection.client_connection import ClientConnection
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.frame_handler import FrameDecision
    from punt_lux.display.connection.outbox import Outbox
    from punt_lux.wire.model import Message
    from punt_lux.wire.model.messages.connect_message import MeshDeclaration

__all__ = ["MeshIntroductions"]
logger = logging.getLogger(__name__)


@final
class _Directory:
    """One serialized writer; only committed snapshots go to the outbox."""

    __slots__ = ("_outbox", "_owners", "_rooms")
    _owners: dict[str, ClientGeneration]
    _rooms: RoomsFile
    _outbox: Outbox

    def __new__(cls, outbox: Outbox) -> Self:
        self = super().__new__(cls)
        self._rooms = RoomsFile.at_home()
        self._owners = {}
        self._outbox = outbox
        return self

    def refuse(self, generation: ClientGeneration, refusal: MeshRefused) -> None:
        """Report a mesh-only refusal to the requesting connection."""
        self._outbox.post(Reply(generation, refusal))

    def update(
        self,
        declaration: MeshDeclaration,
        generation: ClientGeneration,
        listeners: dict[ClientGeneration, MeshDeclaration],
    ) -> None:
        """Apply only the declaring node's change and publish the entire list."""
        layout = self._rooms.read().get("layout_id")
        if layout != declaration.layout_id:
            raise ValueError("wrong Display layout")
        membership = MeshMembership(self._rooms.path.parent, declaration.layout_id)
        self._retain_owners(listeners)
        node = declaration.peer.instance_id
        if node in self._owners and self._owners[node] != generation:
            raise ValueError("store already represented by a live Hub")
        old = membership.revision
        roster = membership.apply(declaration)
        if declaration.action == "join":
            self._owners[node] = generation
        message = MeshRosterMessage(roster)
        for target in self._owners.values():
            if not membership.consents(listeners[target]):
                continue
            if roster.revision != old or target == generation:
                self._outbox.post(Reply(target, message))

    def _retain_owners(
        self, listeners: dict[ClientGeneration, MeshDeclaration]
    ) -> None:
        """Release disconnected generations without removing their durable entries."""
        self._owners = {
            node: generation
            for node, generation in self._owners.items()
            if generation in listeners
            and listeners[generation].peer.instance_id == node
        }


@final
class MeshIntroductions:
    """Track live return addresses separately from persistent membership."""

    __slots__ = ("_directory", "_listeners", "_pool", "_slots")
    _directory: _Directory
    _listeners: dict[ClientGeneration, MeshDeclaration]
    _pool: ThreadPoolExecutor
    _slots: BoundedSemaphore

    def __new__(cls, outbox: Outbox) -> Self:
        self = super().__new__(cls)
        self._directory = _Directory(outbox)
        self._listeners = {}
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lux-roster")
        self._slots = BoundedSemaphore(128)
        return self

    def observe(
        self, conn: ClientConnection, message: Message, decision: FrameDecision
    ) -> None:
        """Accept declarations only after this TLS connection passed both gates."""
        if not isinstance(message, ConnectMessage):
            return
        self.departed(conn.generation)
        if message.mesh is None or not isinstance(conn.socket, ssl.SSLSocket):
            return
        if conn.socket.context.verify_mode != ssl.CERT_REQUIRED:
            return
        for arrival in decision.arrivals:
            if isinstance(arrival, ClientIdentified):
                if message.mesh.action == "join" and not self._dual_role(conn.socket):
                    self._directory.refuse(arrival.generation, MeshRefused("identity"))
                    return
                self._identify(arrival, message.mesh)

    @staticmethod
    def _dual_role(sock: ssl.SSLSocket) -> bool:
        raw = sock.getpeercert(binary_form=True)
        if not raw or sock.version() != "TLSv1.3":
            return False
        try:
            leaf = x509.load_der_x509_certificate(raw)
            roles = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            return x509.OID_SERVER_AUTH in roles and x509.OID_CLIENT_AUTH in roles
        except (ValueError, x509.ExtensionNotFound):
            return False

    def _identify(
        self, arrival: ClientIdentified, declaration: MeshDeclaration
    ) -> None:
        peer = declaration.peer
        if (
            peer.hostname != arrival.hub.hostname
            or peer.instance_id != arrival.hub_instance_id
        ):
            logger.warning("Refused mismatched Room peer identity")
            self._directory.refuse(arrival.generation, MeshRefused("identity"))
            return
        if not self._slots.acquire(blocking=False):
            logger.warning("Room introduction queue full")
            self._directory.refuse(arrival.generation, MeshRefused("busy"))
            return
        if declaration.action == "join":
            self._listeners[arrival.generation] = declaration
        self._pool.submit(
            self._publish, declaration, arrival.generation, self._listeners.copy()
        )

    def _publish(
        self,
        declaration: MeshDeclaration,
        generation: ClientGeneration,
        listeners: dict[ClientGeneration, MeshDeclaration],
    ) -> None:
        try:
            self._directory.update(declaration, generation, listeners)
        except (ValueError, OSError, RecursionError):
            self._directory.refuse(generation, MeshRefused("registration"))
            logger.warning(
                "Room introduction refused; check layout, roster and peer identity"
            )
        finally:
            self._slots.release()

    def departed(self, generation: ClientGeneration) -> None:
        """A disconnected peer remains available for offline introductions."""
        self._listeners.pop(generation, None)

    def close(self) -> None:
        """Finish queued writes before releasing this Display's directory."""
        self._pool.shutdown(wait=True)
