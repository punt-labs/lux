"""Define the operation port shared by publish, subscribe, and receive."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from punt_lux.wire.operations.recv_wait import RecvWait

if TYPE_CHECKING:
    from punt_lux.wire.operations import OpError, Scope
    from punt_lux.wire.operations.pubsub import PublishRequest, Received
    from punt_lux.wire.operations.pubsub_acks import (
        Published,
        Subscribed,
        Unsubscribed,
    )

__all__ = ["TopicOps"]


@runtime_checkable
class TopicOps(Protocol):
    """The ops surface the topic commands read."""

    def publish(
        self, topic: str, request: PublishRequest, *, scope: Scope
    ) -> Published | OpError:
        """Fan a payload out to a topic's subscribers (reserved topics refused)."""
        ...

    def subscribe(self, topic: str, *, scope: Scope) -> Subscribed | OpError:
        """Subscribe the caller's session to a topic (reserved topics refused)."""
        ...

    def unsubscribe(self, topic: str, *, scope: Scope) -> Unsubscribed | OpError:
        """Unsubscribe the caller's session from a topic (reserved topics refused)."""
        ...

    async def receive(self, *, scope: Scope, wait: RecvWait) -> Received | OpError:
        """Take the next business event, waiting up to ``wait`` for one."""
        ...
