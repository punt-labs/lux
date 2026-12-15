"""PubSubOperations — the Agent Subscribe / Publish surface over the Hub."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.operations.reserved_topics import RESERVED_TOPICS
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.pubsub_acks import Published, Subscribed, Unsubscribed
from punt_lux.wire.operations.recv_wait import RecvWait

if TYPE_CHECKING:
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.hub import Hub
    from punt_lux.operations.ports import HubPorts
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.pubsub import PublishRequest

__all__ = ["PubSubOperations"]


@final
class PubSubOperations:
    """Subscribe, unsubscribe, publish, and receive within a caller's scope."""

    _hub: Hub
    _lifecycle: ClientLifecycle
    _ports: HubPorts
    __slots__ = ("_hub", "_lifecycle", "_ports")

    def __new__(cls, hub: Hub, lifecycle: ClientLifecycle, ports: HubPorts) -> Self:
        self = super().__new__(cls)
        self._hub, self._lifecycle, self._ports = hub, lifecycle, ports
        return self

    def subscribe(self, topic: str, *, scope: Scope) -> Subscribed | OpError:
        """Register the caller's session for ``topic``; declaration is implicit.

        A reserved (``lux.``) topic is refused before any contact: those topics
        carry Hub-owned events and are not an agent's to subscribe to.
        """
        if RESERVED_TOPICS.covers(topic):
            return RESERVED_TOPICS.rejection(topic)
        self._contact(scope)
        self._hub.subscribe(scope.connection_id, Topic(topic))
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
        self._contact(scope)
        sent = self._hub.publish(scope.connection_id, Topic(topic), request.payload)
        return Published(delivered=sent)

    async def receive(self, *, scope: Scope, wait: RecvWait) -> Received | OpError:
        """Take the next business event for the caller's session, or none.

        Parks up to ``wait`` on the session inbox without holding a thread or a
        lock; a cancelled wait gives back any event it was handed, so it never
        takes an event it cannot return. A zero wait takes what is queued now.
        Returns ``not_found`` when the session's inbox closes under the wait.

        A wait that ends is contact: it renews the caller's lease, so an agent
        that only ever waits is not swept between waits.
        """
        await asyncio.to_thread(self._contact, scope)
        try:
            message = await self._ports.take_event(scope.connection_id, wait.seconds)
        except InboxClosedError:
            return OpError(
                code="not_found",
                reason=(
                    "the session ended while waiting; subscriptions were "
                    "dropped, so subscribe again"
                ),
            )
        await asyncio.to_thread(self._lifecycle.contact, scope)
        if message is None:
            return Received(event=None)
        event = BusEvent(topic=message.topic, payload=dict(message.payload))
        return Received(event=event)

    def _contact(self, scope: Scope) -> None:
        """Renew the caller's lease and ensure its writer: authenticated contact."""
        self._lifecycle.contact(scope)
        self._ports.ensure_writer(scope.connection_id, scope.client_host)
