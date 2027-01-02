"""PubSubOperations — the Agent Subscribe / Publish surface over the Hub."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_closed import FrameClosed
from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.hub.menu_event import MENU_TOPIC
from punt_lux.hub.room_delivery import RoomBinding
from punt_lux.operations.reserved_topics import RESERVED_TOPICS
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.pubsub_acks import Published, Subscribed, Unsubscribed
from punt_lux.wire.operations.recv_wait import RecvWait

if TYPE_CHECKING:
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.ports import HubPorts
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.operations.session_inbox import SessionInbox
    from punt_lux.wire.model.messages.observer import ObserverMessage
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.pubsub import PublishRequest

logger = logging.getLogger(__name__)

__all__ = ["PubSubOperations"]


@final
class PubSubOperations:
    """Subscribe, unsubscribe, publish, and receive within a caller's scope."""

    _hub: Hub
    _lifecycle: ClientLifecycle
    _ports: HubPorts
    _rooms: RoomAccess | None
    __slots__ = ("_hub", "_lifecycle", "_ports", "_rooms")

    def __new__(
        cls,
        hub: Hub,
        lifecycle: ClientLifecycle,
        ports: HubPorts,
        rooms: RoomAccess | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._hub, self._lifecycle, self._ports = hub, lifecycle, ports
        return self

    def subscribe(self, topic: str, *, scope: Scope) -> Subscribed | OpError:
        """Register the caller's session for ``topic``; declaration is implicit.

        A reserved (``lux.``) topic is refused before any contact: those topics
        carry Hub-owned events and are not an agent's to subscribe to.
        """
        if RESERVED_TOPICS.covers(topic):
            return RESERVED_TOPICS.rejection(topic)
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        self._contact(scope)
        if ticket:
            return ticket.commit(
                ticket.request_id, lambda: self._subscribe(scope, topic)
            )
        return self._subscribe(scope, topic)

    def _subscribe(self, scope: Scope, topic: str) -> Subscribed:
        binding = RoomBinding.register(self._rooms, scope) if self._rooms else None
        self._hub.subscribe(scope.connection_id, Topic(topic), binding=binding)
        return Subscribed(topic=topic)

    def unsubscribe(self, topic: str, *, scope: Scope) -> Unsubscribed | OpError:
        """Drop the caller's subscription to ``topic``; a no-op if absent.

        A reserved (``lux.``) topic is refused: an agent can never hold such a
        subscription, so the namespace stays uniformly closed at every verb.
        """
        if RESERVED_TOPICS.covers(topic):
            return RESERVED_TOPICS.rejection(topic)
        self._lifecycle.contact(scope)
        if self._hub.has_writer(scope.connection_id):
            self._hub.unsubscribe(scope.connection_id, Topic(topic))
        return Unsubscribed(topic=topic)

    def publish(
        self, topic: str, request: PublishRequest, *, scope: Scope
    ) -> Published | OpError:
        """Fan the payload out to ``topic``'s in-scope subscribers.

        A reserved (``lux.``) topic is refused before any contact: an agent
        cannot spoof a Hub-owned event onto an inbox by publishing it.
        """
        if RESERVED_TOPICS.covers(topic):
            return RESERVED_TOPICS.rejection(topic)
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        self._contact(scope)
        if ticket:
            return ticket.commit(
                ticket.request_id,
                lambda: self._publish(scope, topic, request, ticket.visit),
            )
        return self._publish(scope, topic, request)

    def _publish(
        self,
        scope: Scope,
        topic: str,
        request: PublishRequest,
        visit: tuple[str, int] | None = None,
    ) -> Published:
        sent = self._hub.publish(
            scope.connection_id, Topic(topic), request.payload, visit=visit
        )
        return Published(delivered=sent)

    async def receive(self, *, scope: Scope, wait: RecvWait) -> Received | OpError:
        """Take the next business event for the caller's session, or none.

        Binds the session's inbox, renews the caller's lease, then parks up to
        ``wait`` on that inbox without holding a thread or a lock. The inbox is
        bound before the renewal, so a same-identity reconnect during it cannot
        move the wait onto the new session's inbox: the old wait ends as the
        session-ended error. Nothing awaits between taking an event
        and returning it, so a cancelled call never holds one it cannot return; a
        wait cancelled before that gives back what it was handed. A zero wait takes
        what is queued now. The lease is renewed when the wait starts, so a lease
        shorter than the wait can lapse under it.

        A session with no inbox -- it ended, its lease lapsed between calls, or it
        never subscribed -- gets no new inbox from this call: its inbox is not
        recreated; its lease is renewed, which revives a lapsed registration. The
        call returns ``not_found`` naming both recoveries (subscribe, call
        ``menu_set``), and so does a wait whose inbox closes under it.
        """
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError) and self._rooms:
            return self._owner_close(scope, ticket)
        try:
            # Bind the inbox before the first await: a same-identity reconnect
            # during the lease renewal must not move this wait onto its inbox.
            inbox = self._ports.bind_inbox(scope.connection_id)
        except InboxClosedError:
            await asyncio.to_thread(self._lifecycle.contact, scope)
            return self._session_ended("the session has no inbox")
        try:
            await asyncio.to_thread(self._lifecycle.contact, scope)
            message = await self._take_current(inbox, scope.connection_id, wait)
        except InboxClosedError:
            return self._session_ended("the session's inbox closed after recv bound it")
        return self._delivery(ticket, message)

    def _owner_close(self, scope: Scope, denied: OpError) -> Received | OpError:
        """Allow a departed caller to acknowledge only its own outstanding close."""
        rooms = self._rooms
        if rooms:
            with rooms.store.write_lock():
                for end in rooms.store.frames.owed_ends(scope.connection_id):
                    if self._lifecycle.claim_end(scope.connection_id, end):
                        return Received(
                            event=self._event(FrameClosed(end).observer_message())
                        )
        return denied

    def _delivery(
        self, ticket: RoomRequest | OpError | None, message: ObserverMessage | None
    ) -> Received | OpError:
        if ticket is None or (
            message and (FrameClosed.reads(message) or message.topic == MENU_TOPIC)
        ):
            return Received(event=self._event(message))
        if isinstance(ticket, OpError):
            return ticket
        current = message if message and message.visit == ticket.visit else None
        return ticket.commit(
            ticket.request_id,
            lambda: Received(
                event=self._event(current)
                if current and ticket.allows(current)
                else None
            ),
        )

    async def _take_current(
        self, inbox: SessionInbox, connection_id: ConnectionId, wait: RecvWait
    ) -> ObserverMessage | None:  # None: nothing arrived within the wait
        """Take the next message that is still true, waiting no longer than ``wait``.

        A closed-window notice is true only while its end is owed; taking it is
        what settles the debt. The claim is synchronous, so no await separates
        taking a message from returning it.
        """
        deadline = time.monotonic() + wait.seconds
        remaining = wait.seconds
        while message := await inbox.take(remaining):
            if not FrameClosed.reads(message) or self._lifecycle.claim_end(
                connection_id, FrameClosed.from_message(message).end
            ):
                return message
            remaining = max(0.0, deadline - time.monotonic())
        return None

    @staticmethod
    def _session_ended(cause: str) -> OpError:
        logger.info("recv ends as not_found: %s", cause)
        return OpError(
            code="not_found",
            reason=(
                "the session ended, or never subscribed or called menu_set; "
                "subscribe again and call menu_set again"
            ),
        )

    @staticmethod
    def _event(message: ObserverMessage | None) -> BusEvent | None:
        if message is None:
            return None
        return BusEvent(topic=message.topic, payload=dict(message.payload))

    def _contact(self, scope: Scope) -> None:
        """Renew the caller's lease and ensure its writer: authenticated contact."""
        self._lifecycle.contact(scope)
        self._ports.ensure_writer(scope.connection_id, scope.client_host)
