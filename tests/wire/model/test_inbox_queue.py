"""``BoundedInbox`` -- the bounded per-connection FIFO of undelivered messages.

The bound is the callback hold's backstop applied to the Agent Subscribe inbox:
under capacity the queue is a plain FIFO; at capacity a new message drops and
logs the oldest undelivered one, so the newest is always admitted and an
undrained inbox never grows without end.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from collections import deque
from collections.abc import Callable

import pytest

from punt_lux.hub import bounded_queue as bounded_queue_module
from punt_lux.hub.admitted_message import AdmittedMessage
from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.hub.inbox_queue import INBOX_CAPACITY, BoundedInbox
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage
from tests.wire.model.inbox_phase_access import open_phase

_CONN = ConnectionId("inbox-queue-test")


def _msg(topic: str) -> ObserverMessage:
    return ObserverMessage(topic=topic, payload={})


class _TearOnCheckDeque(deque[AdmittedMessage]):
    """A deque that pops once at the instant ``put`` tests its full-check.

    ``put`` reads ``len(queue) >= capacity`` and then, if full, drops the oldest.
    This deque returns the true (full) length for that check but pops one element
    as a side effect first -- deterministically reproducing an unguarded consumer
    dequeuing between put's check and its drop. put then drops against a queue a
    consumer has already made room in: the spurious drop the lock prevents.
    Armed once so only the full-check tears, not the drop's own emptiness probe.
    """

    _capacity: int
    _armed: bool

    def __init__(self, capacity: int) -> None:
        super().__init__()
        self._capacity = capacity
        self._armed = True

    def __len__(self) -> int:
        length = super().__len__()
        if self._armed and length >= self._capacity:
            self._armed = False
            super().popleft()
        return length


@pytest.mark.parametrize("capacity", [0, -1])
def test_a_non_positive_capacity_is_rejected_at_construction(capacity: int) -> None:
    with pytest.raises(ValueError, match=str(capacity)):
        BoundedInbox(_CONN, capacity=capacity)


def test_under_capacity_is_a_plain_fifo() -> None:
    inbox = BoundedInbox(_CONN, capacity=5)
    for topic in ("a", "b", "c"):
        inbox.put(_msg(topic))

    assert inbox.depth() == 3
    assert [m.topic for m in inbox.drain()] == ["a", "b", "c"]
    assert inbox.depth() == 0


def test_at_capacity_drops_the_oldest_and_keeps_the_newest() -> None:
    inbox = BoundedInbox(_CONN, capacity=2)
    inbox.put(_msg("a"))
    inbox.put(_msg("b"))
    inbox.put(_msg("c"))  # full at 2: "a" (oldest) is dropped, "c" admitted

    assert inbox.depth() == 2
    assert [m.topic for m in inbox.drain()] == ["b", "c"]


def test_a_full_inbox_warns_when_it_drops(caplog: pytest.LogCaptureFixture) -> None:
    inbox = BoundedInbox(_CONN, capacity=1)
    inbox.put(_msg("first"))

    with caplog.at_level(logging.WARNING, logger="punt_lux.hub.bounded_queue"):
        inbox.put(_msg("second"))

    assert any(
        record.levelno == logging.WARNING and "dropping" in record.getMessage()
        for record in caplog.records
    )
    assert [m.topic for m in inbox.drain()] == ["second"]


def test_take_returns_the_next_message_then_times_out() -> None:
    inbox = BoundedInbox(_CONN, capacity=3)
    inbox.put(_msg("only"))

    received = asyncio.run(inbox.take(1.0))
    assert received is not None
    assert received.topic == "only"
    assert asyncio.run(inbox.take(0.0)) is None  # empty -> no wait -> None


def test_default_capacity_is_the_shared_backstop() -> None:
    inbox = BoundedInbox(_CONN)
    for index in range(INBOX_CAPACITY + 5):
        inbox.put(_msg(f"m{index}"))

    # The queue never exceeds the backstop, and the survivors are the newest.
    assert inbox.depth() == INBOX_CAPACITY
    topics = [m.topic for m in inbox.drain()]
    assert topics[0] == "m5"
    assert topics[-1] == f"m{INBOX_CAPACITY + 4}"


def test_two_producers_at_capacity_keep_the_bound_exact() -> None:
    """Two producers hammering one full inbox never overshoot the bound.

    The inbox has two unsynchronized producers -- the ``Hub.publish`` writer
    closure and ``offer`` -- and its admission is a compound check-then-act
    (``qsize`` -> ``_drop_oldest`` -> ``put``). Without the inbox's own lock the
    two race: one pops before the other's ``qsize`` read, so the second sees a
    stale sub-capacity size, skips its drop, and both ``put`` -- overshooting the
    cap. Because every ``put`` here starts from a full queue, each must drop
    exactly one, so ``final == capacity`` iff drops equalled puts; a single
    skipped drop leaves the deficit permanently (later puts drop at most one each
    and never catch up), so ``final > capacity``. This asserts the leaf lock makes
    the bound EXACT: the queue is at ``capacity`` at the end, and no producer ever
    observed it above ``capacity``.
    """
    capacity = 4
    inbox = BoundedInbox(_CONN, capacity=capacity)
    for index in range(capacity):  # start full so every put is an at-capacity drop
        inbox.put(_msg(f"seed-{index}"))

    puts_per_producer = 3000
    start = threading.Barrier(2)
    max_observed: list[int] = []

    def hammer(tag: str) -> None:
        local_max = 0
        start.wait()
        for index in range(puts_per_producer):
            inbox.put(_msg(f"{tag}-{index}"))
            local_max = max(local_max, inbox.depth())
        max_observed.append(local_max)

    # CPython's default 5ms thread-switch interval lets each producer run whole
    # ``put`` calls uninterrupted, so a hand-off almost never lands in the narrow
    # window between the ``qsize`` check and the ``put``. Shrink the interval so
    # the GIL hands off constantly and the race is reliably exercised -- this is
    # what makes the test FAIL if the leaf lock is ever removed (verified: without
    # the lock the queue overshoots to capacity+1), and it stays deterministic
    # WITH the lock, which serializes the compound act regardless of hand-offs.
    previous_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        producers = [
            threading.Thread(target=hammer, args=(tag,)) for tag in ("writer", "offer")
        ]
        for producer in producers:
            producer.start()
        for producer in producers:
            producer.join()
    finally:
        sys.setswitchinterval(previous_interval)

    # Exact bound: no producer ever saw the queue above capacity...
    assert max(max_observed) == capacity
    # ...and it settled at exactly capacity -- drops equalled puts, one per
    # admission, never zero (overshoot) and never two (structurally impossible).
    assert inbox.depth() == capacity


def _drop_lengths(inbox: BoundedInbox, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record the deque length observed at each drop's log point.

    A drop pops the oldest, logs, then ``put`` appends -- so at log time a
    genuinely-full drop leaves ``capacity - 1`` queued, while a dequeue that tore
    into the compound leaves fewer. Patching the sole drop-site logger captures
    that length without reaching past the public drop signal.
    """
    observed: list[int] = []

    def record(*_args: object, **_kwargs: object) -> None:
        observed.append(len(open_phase(inbox)._queue))

    monkeypatch.setattr(bounded_queue_module.logger, "warning", record)
    return observed


def test_a_dequeue_between_puts_check_and_drop_causes_a_spurious_drop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unserialized dequeue makes ``put`` drop against a queue with room.

    ``put``'s admission is compound: check ``len >= capacity``, drop the oldest,
    then append. A *consumer* is a third party on the same deque, so guarding only
    the two producers is not enough (jms's model-check selected exactly this
    witness). This drives the real ``put`` over a deque that pops once at the
    full-check -- the deterministic stand-in for an unguarded ``get`` dequeuing
    between the check and the drop. put still sees "full" and drops, but the queue
    already had room, so the drop is observed at ``capacity - 2``: one message
    spuriously lost. The control -- nothing dequeuing mid-compound, which is what
    the lock guarantees for a real consumer -- leaves ``capacity - 1``.
    """
    capacity = 2

    torn = BoundedInbox(_CONN, capacity=capacity)
    open_phase(torn)._queue._items = _TearOnCheckDeque(capacity)
    for index in range(capacity):  # start full
        open_phase(torn)._queue._items.append(
            AdmittedMessage(index, _msg(f"seed-{index}"))
        )
    torn_drops = _drop_lengths(torn, monkeypatch)
    torn.put(_msg("newest"))
    # The tear: put dropped with only capacity-2 left -- a message that had room.
    assert torn_drops == [capacity - 2]

    clean = BoundedInbox(_CONN, capacity=capacity)
    for index in range(capacity):  # start full
        clean.put(_msg(f"seed-{index}"))
    clean_drops = _drop_lengths(clean, monkeypatch)
    clean.put(_msg("newest"))
    # No dequeue interleaved: the drop fired at a genuinely full queue.
    assert clean_drops == [capacity - 1]


def test_a_real_guarded_consumer_never_tears_puts_compound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real ``take`` under the lock never lands inside ``put``'s compound.

    ``take`` runs under the same lock as ``put``, so a concurrent
    consumer cannot dequeue between put's full-check and its drop. Under a
    producer and consumer hammering one inbox with the switch interval shrunk to
    force hand-offs, every drop that fires is observed at ``capacity - 1`` -- never
    the ``capacity - 2`` the unserialized dequeue produced above. The assertion
    holds whether or not any drop fired, so it never flakes; the deterministic
    witness above proves the observable is not vacuous.
    """
    capacity = 2
    puts = 4000
    inbox = BoundedInbox(_CONN, capacity=capacity)
    for index in range(capacity):  # start full
        inbox.put(_msg(f"seed-{index}"))
    observed = _drop_lengths(inbox, monkeypatch)

    start = threading.Barrier(2)
    stop = threading.Event()

    def produce() -> None:
        start.wait()
        for index in range(puts):
            inbox.put(_msg(f"m-{index}"))
        stop.set()

    def consume() -> None:
        loop = asyncio.new_event_loop()
        try:
            start.wait()
            while not stop.is_set():
                loop.run_until_complete(inbox.take(0.0))
        finally:
            loop.close()

    threads = [threading.Thread(target=produce), threading.Thread(target=consume)]
    previous_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        sys.setswitchinterval(previous_interval)

    # Every drop the guarded consumer coexisted with fired at a full queue.
    assert all(remaining == capacity - 1 for remaining in observed)


def _park(inbox: BoundedInbox, loop: asyncio.AbstractEventLoop) -> asyncio.Task[object]:
    """Start a long wait on ``inbox`` and return its task, once it is parked."""

    async def wait() -> object:
        return await inbox.take(30.0)

    task = loop.create_task(wait())
    loop.run_until_complete(_until(lambda: inbox.waiting() == 1))
    return task


async def _until(condition: Callable[[], bool]) -> None:
    for _ in range(1000):
        if condition():
            return
        await asyncio.sleep(0.005)
    msg = "condition not reached within 5s"
    raise AssertionError(msg)


def test_a_wait_on_a_closed_inbox_raises() -> None:
    inbox = BoundedInbox(_CONN)
    inbox.close()

    with pytest.raises(InboxClosedError):
        asyncio.run(inbox.take(1.0))


def test_close_ends_every_parked_wait() -> None:
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        first = _park(inbox, loop)
        second = loop.create_task(inbox.take(30.0))
        loop.run_until_complete(_until(lambda: inbox.waiting() == 2))

        inbox.close()

        for task in (first, second):
            with pytest.raises(InboxClosedError):
                loop.run_until_complete(task)
        assert inbox.waiting() == 0
    finally:
        loop.close()


def test_close_discards_the_queue_and_admits_nothing_after() -> None:
    inbox = BoundedInbox(_CONN)
    inbox.put(_msg("queued"))

    inbox.close()
    inbox.put(_msg("late"))

    assert inbox.depth() == 0


def test_a_wait_cancelled_after_close_discards_its_event() -> None:
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        task = _park(inbox, loop)
        inbox.put(_msg("handed"))  # the waiter now holds it; its wake is queued
        inbox.close()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            loop.run_until_complete(task)
        assert inbox.depth() == 0
    finally:
        loop.close()


def test_a_message_dropped_by_a_closed_inbox_is_logged_without_its_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    inbox = BoundedInbox(_CONN)
    inbox.close()

    with caplog.at_level(logging.INFO):
        inbox.put(ObserverMessage(topic="form.submit", payload={"secret": "hunter2"}))

    assert f"{_CONN}" in caplog.text
    assert "form.submit" in caplog.text
    assert "hunter2" not in caplog.text


def test_an_event_a_cancelled_wait_drops_after_close_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        task = _park(inbox, loop)
        inbox.put(ObserverMessage(topic="form.submit", payload={"secret": "hunter2"}))
        inbox.close()
        with caplog.at_level(logging.INFO):
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                loop.run_until_complete(task)
    finally:
        loop.close()

    assert "form.submit" in caplog.text
    assert "hunter2" not in caplog.text


def test_a_waiter_on_a_closed_loop_is_skipped_and_the_message_queued() -> None:
    inbox = BoundedInbox(_CONN)
    dead = asyncio.new_event_loop()
    dead.close()
    open_phase(inbox)._waits.park(dead)

    inbox.put(_msg("survives"))

    assert inbox.waiting() == 0
    assert [m.topic for m in inbox.drain()] == ["survives"]


def test_a_message_handed_to_a_waiter_wins_when_the_bound_has_passed() -> None:
    """``_settle`` returns the handed message, never ``None``, at the timeout edge."""
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        waiter = open_phase(inbox)._waits.park(loop)
        inbox.put(_msg("edge"))  # handed after the bound passed, before settle

        settled = inbox._conclude(waiter)

        assert settled is not None
        assert settled.topic == "edge"
    finally:
        loop.close()


def _cancel_all(loop: asyncio.AbstractEventLoop, *tasks: asyncio.Task[object]) -> None:
    """Cancel ``tasks`` in the given order before any of them settles, then reap."""
    for task in tasks:
        task.cancel()
    loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))


def _park_two(
    inbox: BoundedInbox, loop: asyncio.AbstractEventLoop
) -> tuple[asyncio.Task[object], asyncio.Task[object]]:
    async def wait() -> object:
        return await inbox.take(30.0)

    first = loop.create_task(wait())
    loop.run_until_complete(_until(lambda: inbox.waiting() == 1))
    second = loop.create_task(wait())
    loop.run_until_complete(_until(lambda: inbox.waiting() == 2))
    return first, second


def test_a_handed_event_survives_a_full_queue_when_its_wait_is_cancelled() -> None:
    """The returned event goes to the front and the newest queued one is evicted."""
    inbox = BoundedInbox(_CONN, capacity=2)
    loop = asyncio.new_event_loop()
    try:
        task = _park(inbox, loop)
        inbox.put(_msg("handed"))  # the waiter holds it
        inbox.put(_msg("q1"))
        inbox.put(_msg("q2"))  # the queue is full behind the hand-off

        _cancel_all(loop, task)

        assert [m.topic for m in inbox.drain()] == ["handed", "q1"]
    finally:
        loop.close()


def test_the_eviction_a_returned_event_causes_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    inbox = BoundedInbox(_CONN, capacity=1)
    loop = asyncio.new_event_loop()
    try:
        task = _park(inbox, loop)
        inbox.put(_msg("handed"))
        inbox.put(_msg("newest"))
        with caplog.at_level(logging.WARNING, logger="punt_lux.hub.bounded_queue"):
            _cancel_all(loop, task)
    finally:
        loop.close()

    assert "newest" in caplog.text


def test_events_handed_to_two_cancelled_waits_return_in_publication_order() -> None:
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        first, second = _park_two(inbox, loop)
        inbox.put(_msg("one"))
        inbox.put(_msg("two"))

        _cancel_all(loop, first, second)

        assert [m.topic for m in inbox.drain()] == ["one", "two"]
    finally:
        loop.close()


def test_returned_events_keep_order_whichever_wait_is_cancelled_first() -> None:
    inbox = BoundedInbox(_CONN)
    loop = asyncio.new_event_loop()
    try:
        first, second = _park_two(inbox, loop)
        inbox.put(_msg("one"))
        inbox.put(_msg("two"))
        inbox.put(_msg("three"))  # queued: both waits are already holding

        _cancel_all(loop, second, first)

        assert [m.topic for m in inbox.drain()] == ["one", "two", "three"]
    finally:
        loop.close()
