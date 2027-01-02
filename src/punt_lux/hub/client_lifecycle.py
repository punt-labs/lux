"""ClientLifecycle — every transition of a connection's registration, one step each.

A connection arrives, declares who it is, takes a listener slot, gets an inbox,
registers and withdraws callbacks, makes contact that renews its lease, and departs.
Each is one critical section under the store's write lock: the registry write, then
what it owes the rest of the Hub. A departure releases ownership and runs the cascade
tail, the sinks included. A write that changes who the Projects menu lists marks the
menus and binds the one shared sink, so no caller is trusted to remember either. The
registry never calls out of its own lock; the store lock is always taken first.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.callback_ports import CallProvider
from punt_lux.hub.listener_slot import ListenerSlot
from punt_lux.hub.menu_presence import MenuPresence
from punt_lux.hub.owner import Owner
from punt_lux.hub.owner_presence_port import NoOwnedFrames
from punt_lux.hub.service_directory import ServiceDirectory
from punt_lux.wire.model.messages.end_notices import OwedEnd
from punt_lux.wire.model.messages.listen import ReadyFrame

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.hub.callback_ports import CallbackListener
    from punt_lux.hub.departure_cascade import DepartureCascade
    from punt_lux.hub.departure_sinks import DepartureSink
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.menu_listing import PresenceChange
    from punt_lux.hub.owner_presence_port import OwnerPresencePort
    from punt_lux.hub.owner_tracker import OwnerTracker
    from punt_lux.hub.presence_writes import PresenceWrites
    from punt_lux.hub.registry_outcomes import (
        CallbackRegistration,
        ListenerDetachment,
    )
    from punt_lux.hub.replicator_ports import DirtyMarker
    from punt_lux.hub.service_directory import ServiceRegistration
    from punt_lux.hub.service_registry import ServiceKey
    from punt_lux.hub.session_write import SessionWrite
    from punt_lux.hub.store_lock import StoreLock
    from punt_lux.kernel.client_host import ClientHost
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.messages.end_notices import AckEndFrame
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.model.session_callback import SessionCallback

__all__ = ["ClientLifecycle"]


@final
class ClientLifecycle:
    """Arrival, contact, and departure of the Hub's clients, under the store lock."""

    _clients: HubClientRegistry
    _writes: PresenceWrites
    _owners: OwnerTracker
    _cascade: DepartureCascade
    _lock: StoreLock
    _presence: MenuPresence
    _services: ServiceDirectory
    _frames: OwnerPresencePort
    _disconnected: Callable[[ConnectionId], None]
    __slots__ = (
        "_cascade",
        "_clients",
        "_disconnected",
        "_frames",
        "_lock",
        "_owners",
        "_presence",
        "_services",
        "_writes",
    )

    def __new__(
        cls,
        clients: HubClientRegistry,
        owners: OwnerTracker,
        cascade: DepartureCascade,
        lock: StoreLock,
        clock: Callable[[], float],
    ) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._services = ServiceDirectory(clients, clock)
        self._writes = clients.take_writes()
        self._owners = owners
        self._cascade = cascade
        self._lock = lock
        self._presence = MenuPresence.silent()
        self._frames = NoOwnedFrames()
        self._disconnected = lambda _owner: None
        return self

    def watch_disconnects(self, notify: Callable[[ConnectionId], None]) -> None:
        """Invalidate pending requests before a caller can return under the same id."""
        with self._lock.write():
            self._disconnected = notify

    def exclusive(self) -> AbstractContextManager[bool]:
        """Hold the store lock across a door step and the Hub step beside it.

        The lock every method here takes, reentrant. A caller that must bind a
        Hub writer or an inbox in the same step as a door transition holds it so a
        departure cannot interleave.
        """
        return self._lock.write()

    def present_as(self, marker: DirtyMarker, sink: DepartureSink) -> None:
        """Wire the marker and the one shared menu sink presence changes pay to."""
        with self._lock.write():
            self._presence = MenuPresence(marker, sink)

    def watch_owners(self, frames: OwnerPresencePort) -> None:
        """Wire the frame store told when an owner's leg goes or returns."""
        with self._lock.write():
            self._frames = frames

    def ready_frame(self, connection_id: ConnectionId) -> ReadyFrame:
        """Build the handshake that tells the connection's owner where it stands.

        The ends it has not acknowledged and the frames the Hub kept for it are read
        in one hold of the lock, so both describe the same instant.
        """
        with self._lock.read():
            return ReadyFrame(
                connection_id=str(connection_id),
                owed_ends=self._frames.owed_ends(connection_id),
                kept_frames=self._frames.kept_frames(connection_id),
            )

    def apply_ack(self, connection_id: ConnectionId, ack: AckEndFrame) -> None:
        """Forget the end ``ack`` names: the connection's end handler ran for it."""
        self.claim_end(
            connection_id,
            OwedEnd(frame_id=ack.frame_id, generation=ack.generation),
        )

    def claim_end(self, connection_id: ConnectionId, end: OwedEnd) -> bool:
        """Take ``end`` as heard by the connection; say whether it was still owed."""
        with self._lock.write():
            return self._frames.acknowledge_end(connection_id, end)

    def arrive(self, connection_id: ConnectionId, host: ClientHost) -> None:
        """Record the connection's own arrival, and the host it came from."""
        with self._lock.write():
            self._settle(connection_id, self._writes.record(connection_id, None, host))

    def identify(
        self,
        connection_id: ConnectionId,
        identity: ClientIdentity,
        host: ClientHost,
    ) -> None:
        """Record the identity the connection declared, and the host it came from."""
        with self._lock.write():
            self._settle(
                connection_id, self._writes.record(connection_id, identity, host)
            )

    def attach(
        self,
        connection_id: ConnectionId,
        identity: ClientIdentity,
        listener: CallbackListener,
        host: ClientHost,
    ) -> None:
        """Take the connection's listener slot, recording ``identity`` and ``host``."""
        with self._lock.write():
            attachment = self._writes.attach(connection_id, identity, listener, host)
            self._frames.owner_returned(Owner(connection_id, identity))
            if attachment.displaced is not None:
                self._disconnected(connection_id)
                self._end_calls_of(attachment.displaced)
                self._services.withdraw(connection_id)
            self._announce(connection_id, attachment.presence)
            self._resend_scenes(connection_id, owed=attachment.restated)

    def inbox_opened(self, connection_id: ConnectionId) -> None:
        """Take back a session that can hear again: its windows, and what it is owed.

        The counterpart of ``attach`` for a session that hears through an inbox.
        The inbox must already exist, so the ends still owed have somewhere to go.
        """
        with self._lock.write():
            session = self._clients.session_of(connection_id)
            self._frames.owner_returned(Owner.from_session(connection_id, session))
            self._frames.post_owed_ends(connection_id)
            self._resend_scenes(connection_id, owed=True)

    def _renew(self, connection_id: ConnectionId, host: ClientHost) -> None:
        """Renew the lease iff registered; every revival is announced and retitled.

        The contact's ``host`` is recorded on the session it renews.
        """
        with self._lock.write():
            write = self._writes.renew_if_registered(connection_id, host)
            if write is not None:
                self._settle(connection_id, write)

    def contact(self, scope: Scope) -> None:
        """Renew the scope's connection if the scope is its own contact.

        A Hub-internal act under an owner's name is not the owner reaching the
        Hub, so it renews nothing.
        """
        if scope.is_contact:
            self._renew(scope.connection_id, scope.client_host)

    def register_callback(
        self,
        connection_id: ConnectionId,
        callback: SessionCallback,
        host: ClientHost,
    ) -> CallbackRegistration:
        """Register ``callback`` on the connection's own leg, and pay what it owes.

        Contact first: the registration renews the lease, and reviving a lapsed
        session retitles its scenes. The leg is read and written under the one
        store hold, so no teardown or reconnect lands between the two. A
        connection with no leg is refused as ``superseded``.
        """
        with self._lock.write():
            self._renew(connection_id, host)
            registration = self._writes.register_callback(connection_id, callback)
            self._announce(connection_id, registration.presence)
            return registration.outcome

    def unregister_callback(
        self, connection_id: ConnectionId, callback_id: str, host: ClientHost
    ) -> None:
        """Withdraw the connection's own ``callback_id`` and pay what that owes.

        Contact first, and both under one store hold, as registration is.
        """
        with self._lock.write():
            self._renew(connection_id, host)
            change = self._writes.unregister_callback(connection_id, callback_id)
            self._announce(connection_id, change)

    def register_service(
        self, connection_id: ConnectionId, service: str, host: ClientHost
    ) -> ServiceRegistration:
        """Register ``service`` for the connection, keyed by the host it declared.

        Contact first, as a callback registration does: the registration renews
        the lease. The directory reads the leg and the identity under this same
        store hold, so no teardown or reconnect lands between the check and the
        write.
        """
        with self._lock.write():
            self._renew(connection_id, host)
            return self._services.register(connection_id, service)

    def service_leg(self, key: ServiceKey) -> CallbackListener | None:
        """Return the leg that registered ``key``, or ``None`` if nothing does."""
        with self._lock.write():
            return self._services.leg_serving(key)

    def hosts_serving(self, service: str) -> tuple[str, ...]:
        """Return the hosts that serve ``service``, in order."""
        with self._lock.write():
            return self._services.hosts_serving(service)

    def services(self) -> tuple[tuple[ServiceKey, ConnectionId], ...]:
        """Return every registration, ordered by key."""
        with self._lock.write():
            return self._services.listing()

    def detach(
        self, connection_id: ConnectionId, listener: CallbackListener
    ) -> ListenerDetachment:
        """Release the connection's leg and callbacks, and mark the withdrawal.

        The session, its lease and its sink survive: a reconnect within the lease
        heals a transient drop. The mark is owed whatever the lease says, since an
        entry a lapse left on the Display is still on it.

        Losing a leg that only accompanies an inbox is not the session leaving, so
        its windows stay; they go when the session itself departs.
        """
        with self._lock.write():
            detachment = self._writes.detach(connection_id, listener)
            if detachment.outcome != "kept":
                self._disconnected(connection_id)
                self._services.withdraw(connection_id)
                if ListenerSlot(listener).takes_end_requests:
                    self._frames.owner_left(connection_id)
                self._end_calls_of(listener)
            self._announce(connection_id, detachment.presence)
            return detachment.outcome

    def arm(self, connection_id: ConnectionId) -> None:
        """Bind the one shared menu sink for the connection; repeating is a no-op."""
        with self._lock.write():
            self._presence.arm(connection_id, self._cascade)

    def bind_sink(self, connection_id: ConnectionId, sink: DepartureSink) -> None:
        """Register ``sink`` as the connection's transport-owned cleanup."""
        with self._lock.write():
            self._cascade.bind_sink(connection_id, sink)

    def depart(self, connection_id: ConnectionId) -> None:
        """Atomically deregister and release everything the connection owned.

        The one step every departure trigger funnels through.
        """
        with self._lock.write():
            departure = self._writes.discard(connection_id)
            self._disconnected(connection_id)
            self._services.withdraw(connection_id)
            self._frames.owner_left(connection_id)
            if departure.leg is not None:
                self._end_calls_of(departure.leg)
            self._owners.release_all(connection_id)
            self._cascade.run(connection_id)
            self._presence.retitle_scenes(self._owners.scenes_of(departure.relabelled))

    def depart_lapsed(
        self, exclude: frozenset[ConnectionId]
    ) -> frozenset[ConnectionId]:
        """Depart every lapsed connection except ``exclude``; return who left."""
        with self._lock.write():
            reaped = self._writes.reap_lapsed(exclude)
            for connection_id in reaped.lapsed:
                self._disconnected(connection_id)
                self._services.withdraw(connection_id)
                self._frames.owner_left(connection_id)
            for leg in reaped.legs:
                self._end_calls_of(leg)
            self._owners.release_departed(reaped.lapsed)
            self._cascade.run_all(reaped.lapsed)
            self._presence.retitle_scenes(self._owners.scenes_of(reaped.relabelled))
            return reaped.lapsed

    @staticmethod
    def _end_calls_of(leg: CallbackListener) -> None:
        """Resolve the calls pending on ``leg`` as lost, if it serves calls."""
        if isinstance(leg, CallProvider):
            leg.end_calls()

    def _announce(self, connection_id: ConnectionId, change: PresenceChange) -> None:
        """Pay a presence change's debt -- mark and sink -- in the same step."""
        self._presence.announce(change, connection_id, self._cascade)

    def _settle(self, connection_id: ConnectionId, write: SessionWrite) -> None:
        """Pay what a registry write owes: the menu, and a resend if it restated."""
        if write.revived:
            self._disconnected(connection_id)
        self._presence.announce(write.presence, connection_id, self._cascade)
        if write.restated:
            self._presence.retitle_scenes(self._owners.scenes_of((connection_id,)))

    def _resend_scenes(self, connection_id: ConnectionId, *, owed: bool) -> None:
        """Mark the connection's own scenes dirty if the write restated its session."""
        if owed:
            self._presence.retitle_scenes(self._owners.scenes_of((connection_id,)))
