"""TopicOps -- the Protocol every topic (pub-sub) command implementer satisfies."""

from __future__ import annotations

import asyncio

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.operations import (
    OpError,
    Published,
    Scope,
    Subscribed,
    Unsubscribed,
)
from punt_lux.wire.operations.pubsub import PublishRequest, Received
from punt_lux.wire.operations.recv_wait import RecvWait
from punt_lux.wire.ops.topic import TopicOps


class _Implementer:
    """Satisfies ``TopicOps`` by shape alone -- no explicit inheritance."""

    def publish(
        self, topic: str, request: PublishRequest, *, scope: Scope
    ) -> Published:
        del topic, request, scope
        return Published(delivered=0)

    def subscribe(self, topic: str, *, scope: Scope) -> Subscribed:
        del scope
        return Subscribed(topic=topic)

    def unsubscribe(self, topic: str, *, scope: Scope) -> Unsubscribed:
        del scope
        return Unsubscribed(topic=topic)

    async def receive(self, *, scope: Scope, wait: RecvWait) -> Received | OpError:
        del scope, wait
        return Received(event=None)


def test_a_matching_shape_satisfies_the_protocol_structurally() -> None:
    assert isinstance(_Implementer(), TopicOps)


def test_an_object_missing_every_method_does_not_satisfy_it() -> None:
    assert not isinstance(object(), TopicOps)


def test_receive_takes_scope_and_a_wait() -> None:
    result = asyncio.run(
        _Implementer().receive(
            scope=Scope.in_process(ConnectionId("c1")), wait=RecvWait()
        )
    )
    assert result == Received(event=None)
