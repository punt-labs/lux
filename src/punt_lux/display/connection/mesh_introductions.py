"""Introduce enrolled, consenting Hubs after the Display's identity gates."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.mesh_admission import MeshAdmission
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
    _owners: dict[str, tuple[ClientGeneration, MeshDeclaration]]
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
        live: frozenset[ClientGeneration],
    ) -> None:
        """Apply only the declaring node's change and publish the entire list."""
        layout = self._rooms.read().get("layout_id")
        if layout != declaration.layout_id:
            raise ValueError("wrong Display layout")
        membership = MeshMembership(self._rooms.path.parent, declaration.layout_id)
        self._retain_owners(live)
        node = declaration.peer.instance_id
        if node in self._owners and self._owners[node][0] != generation:
            raise ValueError("store already represented by a live Hub")
        old = membership.revision
        roster = membership.apply(declaration)
        if declaration.action == "join":
            self._owners[node] = generation, declaration
        else:
            self._owners.pop(node, None)
        message = MeshRosterMessage(roster)
        self._broadcast(membership, generation, message, changed=roster.revision != old)

    def _broadcast(
        self,
        membership: MeshMembership,
        generation: ClientGeneration,
        message: MeshRosterMessage,
        *,
        changed: bool,
    ) -> None:
        for target, consent in self._owners.values():
            if not membership.consents(consent):
                continue
            if changed or target == generation:
                self._outbox.post(Reply(target, message))

    def _retain_owners(self, live: frozenset[ClientGeneration]) -> None:
        """Release disconnected generations without removing their durable entries."""
        self._owners = {
            node: owner for node, owner in self._owners.items() if owner[0] in live
        }


@final
class MeshIntroductions:
    """Track live return addresses separately from persistent membership."""

    __slots__ = ("_admission", "_directory", "_pool", "_slots")
    _directory: _Directory
    _admission: MeshAdmission
    _pool: ThreadPoolExecutor
    _slots: BoundedSemaphore

    def __new__(cls, outbox: Outbox) -> Self:
        self = super().__new__(cls)
        self._directory = _Directory(outbox)
        self._admission = MeshAdmission()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lux-roster")
        self._slots = BoundedSemaphore(128)
        return self

    def rejects(self, generation: ClientGeneration, message: Message) -> bool:
        """Refuse attempts to evict a sibling before ordinary Connect handling."""
        if not isinstance(message, ConnectMessage):
            return False
        if not self._admission.reassigns(generation, message):
            return False
        self._directory.refuse(generation, MeshRefused("identity"))
        return True

    def observe(
        self, conn: ClientConnection, message: Message, decision: FrameDecision
    ) -> None:
        """Accept declarations only after this TLS connection passed both gates."""
        if not isinstance(message, ConnectMessage):
            return
        arrival = self._admission.identify(conn.socket, decision)
        if arrival is None or message.mesh is None:
            return
        if not self._admission.permits(conn.socket, arrival, message.mesh):
            logger.warning("Refused mismatched Room peer identity")
            self._directory.refuse(arrival.generation, MeshRefused("identity"))
            return
        self._submit(arrival.generation, message.mesh)

    def _submit(
        self, generation: ClientGeneration, declaration: MeshDeclaration
    ) -> None:
        if not self._slots.acquire(blocking=False):
            logger.warning("Room introduction queue full")
            self._directory.refuse(generation, MeshRefused("busy"))
            return
        self._pool.submit(
            self._publish, declaration, generation, self._admission.live()
        )

    def _publish(
        self,
        declaration: MeshDeclaration,
        generation: ClientGeneration,
        live: frozenset[ClientGeneration],
    ) -> None:
        try:
            self._directory.update(declaration, generation, live)
        except (ValueError, OSError, RecursionError):
            self._directory.refuse(generation, MeshRefused("registration"))
            logger.warning(
                "Room introduction refused; check layout, roster and peer identity"
            )
        finally:
            self._slots.release()

    def departed(self, generation: ClientGeneration) -> None:
        """Keep a disconnected peer available for offline introductions."""
        self._admission.departed(generation)

    def close(self) -> None:
        """Finish queued writes before releasing this Display's directory."""
        self._pool.shutdown(wait=True)
