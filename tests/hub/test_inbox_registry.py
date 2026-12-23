"""Watching a socket cannot create an inbox."""

import asyncio

from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.inbox_registry import InboxRegistry
from punt_lux.kernel.connection_id import ConnectionId


def test_unsubscribed_watch_never_allocates() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        key = ConnectionId("unsubscribed")
        watch = InboxNotice(asyncio.Queue())
        registry.watch(key, watch)
        assert registry.sample(key, watch) is None
        with registry.lock:
            assert registry.lookup(key) is None
        registry.unwatch(key, watch)

    asyncio.run(exercise())
