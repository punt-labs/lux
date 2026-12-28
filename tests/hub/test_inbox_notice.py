"""Interleavings of notification, parked receive and listener replacement."""

from __future__ import annotations

import asyncio

import pytest

from punt_lux.hub.inbox_notice import InboxNotice
from punt_lux.hub.inbox_registry import InboxRegistry
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.inbox_frame import InboxFrame
from punt_lux.wire.model.messages.listen import ServerFrame
from punt_lux.wire.model.messages.observer import ObserverMessage

_OWNER = ConnectionId("notice-owner")
_PEER = ConnectionId("notice-peer")
_MESSAGE = ObserverMessage(topic="form.submit", payload={"answer": "secret"})


def test_first_new_publish_after_checkpoint_signals_despite_backlog() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        watch = InboxNotice(outbound)
        registry.watch(_OWNER, watch)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
        inbox.put(_MESSAGE)
        inbox.put(_MESSAGE)
        await asyncio.sleep(0)
        assert outbound.get_nowait() is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=1, pending=True)
        registry.checkpoint(_OWNER, watch, 1)
        assert outbound.get_nowait() is not watch
        assert await inbox.take(0) == _MESSAGE
        await asyncio.sleep(0)
        assert outbound.empty()
        for _ in range(40):
            inbox.put(_MESSAGE)
        await asyncio.sleep(0)
        assert outbound.qsize() == 1
        assert outbound.get_nowait() is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=2, pending=True)
        assert inbox.depth() == 32

    asyncio.run(exercise())


def test_closed_writer_loop_leaves_backlog_for_reconnect() -> None:
    registry = InboxRegistry()

    async def attach() -> InboxNotice:
        watch = InboxNotice(asyncio.Queue())
        registry.watch(_OWNER, watch)
        return watch

    retired = asyncio.run(attach())
    with registry.lock:
        inbox = registry.ensure(_OWNER)
    inbox.put(_MESSAGE)
    assert registry.sample(_OWNER, retired) is None

    async def reconnect() -> None:
        current = await attach()
        await asyncio.sleep(0)
        assert registry.sample(_OWNER, current) == InboxFrame(revision=1, pending=True)
        assert await inbox.take(0) == _MESSAGE

    asyncio.run(reconnect())


def test_slow_writer_coalesces_bursts_and_suppresses_drained_work() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        watch = InboxNotice(outbound)
        registry.watch(_OWNER, watch)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
            peer = registry.ensure(_PEER)
        peer.put(_MESSAGE)
        await asyncio.sleep(0)
        assert outbound.empty()
        for _ in range(100):
            inbox.put(_MESSAGE)
            assert await inbox.take(0) == _MESSAGE
        await asyncio.sleep(0)
        assert outbound.qsize() == 1
        assert outbound.get_nowait() is watch
        assert registry.sample(_OWNER, watch) is None
        for _ in range(40):
            inbox.put(_MESSAGE)
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=201, pending=True)
        assert registry.sample(_OWNER, watch) is None
        assert inbox.depth() == 32
        assert await peer.take(0) == _MESSAGE
        inbox.drain()
        inbox.put(_MESSAGE)
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=203, pending=True)

    asyncio.run(exercise())


def test_cancelled_receive_rearms_a_notice_but_a_completed_wait_never_does() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        watch = InboxNotice(outbound)
        registry.watch(_OWNER, watch)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
        for cancel in (False, True):
            waiter = asyncio.create_task(inbox.take(10))
            await asyncio.sleep(0)
            assert inbox.waiting() == 1
            inbox.put(_MESSAGE)
            if not cancel:
                assert await waiter == _MESSAGE
                assert outbound.empty()
                continue
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=1, pending=True)
        assert await inbox.take(0) == _MESSAGE
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=2, pending=False)

    asyncio.run(exercise())


def test_a_displaced_socket_is_silent_and_a_watch_outlives_its_inbox() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        old, new = InboxNotice(outbound), InboxNotice(outbound)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
        registry.watch(_OWNER, old)
        await asyncio.to_thread(inbox.put, _MESSAGE)
        registry.watch(_OWNER, new)
        registry.unwatch(_OWNER, old)
        assert await asyncio.wait_for(outbound.get(), 2) is old
        assert registry.sample(_OWNER, old) is None
        assert await asyncio.wait_for(outbound.get(), 2) is new
        assert registry.sample(_OWNER, new) == InboxFrame(revision=1, pending=True)
        await inbox.take(0)
        registry.drop(_OWNER)
        with registry.lock:
            replacement = registry.ensure(_OWNER)
        replacement.put(_MESSAGE)
        assert await asyncio.wait_for(outbound.get(), 2) is new
        assert registry.sample(_OWNER, new) == InboxFrame(revision=3, pending=True)
        assert await replacement.take(0) == _MESSAGE
        assert outbound.empty()

    asyncio.run(exercise())


def test_a_token_taken_with_no_inbox_does_not_silence_the_next_one() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        watch = InboxNotice(outbound)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
        registry.watch(_OWNER, watch)
        inbox.put(_MESSAGE)
        registry.drop(_OWNER)
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) is None
        with registry.lock:
            replacement = registry.ensure(_OWNER)
        replacement.put(_MESSAGE)
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        frame = registry.sample(_OWNER, watch)
        assert frame is not None and frame.pending

    asyncio.run(exercise())


def test_a_read_answers_nothing_for_a_listener_that_did_not_ask() -> None:
    async def exercise() -> None:
        registry = InboxRegistry()
        outbound: asyncio.Queue[ServerFrame | InboxNotice] = asyncio.Queue()
        watch = InboxNotice(outbound)
        registry.watch(_OWNER, watch)
        with registry.lock:
            inbox = registry.ensure(_OWNER)
        inbox.put(_MESSAGE)
        inbox.put(_MESSAGE)
        assert await asyncio.wait_for(outbound.get(), 2) is watch
        assert registry.sample(_OWNER, watch) == InboxFrame(revision=1, pending=True)
        assert await inbox.take(0) == _MESSAGE
        inbox.put(_MESSAGE)
        await asyncio.sleep(0)
        assert outbound.empty()

    asyncio.run(exercise())
