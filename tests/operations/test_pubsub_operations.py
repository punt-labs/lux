"""PubSubOperations against the real Hub and session inbox."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, cast, final

import pytest

from punt_lux.hub import hub, hub_lifecycle
from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory, hub_clients
from punt_lux.hub.inbox import (
    bind_inbox,
    drop_session,
    ensure_writer,
    inbox_depth_for,
    inbox_for,
    offer,
)
from punt_lux.hub.menu_event import MENU_TOPIC, MenuSelection
from punt_lux.hub.menu_presence import MarkMenusSink
from punt_lux.hub.quarantine_record import QuarantineRecord
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId, Topic
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import AddElement
from punt_lux.wire.operations import OpError, PublishRequest
from punt_lux.wire.operations.pubsub import Received
from punt_lux.wire.operations.pubsub_acks import Published, Subscribed, Unsubscribed
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.operations.test_room_access import PATCH, SHOW, Placement
from tests.stub_session_inbox import StubSessionInbox

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.ports import BindInbox, EnsureWriter


class _ForbiddenDisplayPort:
    """A DisplayPort that fails the test if pubsub ever reaches around to it."""

    def query(self, method: str, params: object) -> object:
        msg = f"PubSub reached around to the display: query({method!r})"
        raise AssertionError(msg)

    def ping(self, wait: float | None) -> object:
        msg = f"PubSub reached around to the display: ping({wait!r})"
        raise AssertionError(msg)


def _ports(
    ensure_writer_fn: EnsureWriter = ensure_writer,
    bind_inbox_fn: BindInbox = bind_inbox,
) -> HubPorts:
    """The one Hub-ports collaborator pubsub needs, with the rest stubbed off."""
    return HubPorts(
        element_factory=hub_element_factory,
        ensure_writer=ensure_writer_fn,
        bind_inbox=bind_inbox_fn,
        inbox_depth=inbox_depth_for,
        display_port=cast("DisplayPort", _ForbiddenDisplayPort()),
    )


def _ops(lifecycle: ClientLifecycle = hub_lifecycle) -> PubSubOperations:
    """Keep the subscriber seated while the test varies transport and timing."""
    seats = Placement()
    owner = ConnectionId("anchor-pubsub")
    seats.seats[Scope.in_process(owner)] = "blue"
    for host in ("10.0.0.5", "127.0.0.1"):
        seats.seats[Scope.observed(owner, ClientHost(host))] = "blue"
    return PubSubOperations(hub, lifecycle, _ports(), seats.access)


def _receive(ops: PubSubOperations, scope: Scope, seconds: float = 0.0) -> Received:
    """Run one ``receive`` to completion and return its event outcome."""
    result = asyncio.run(ops.receive(scope=scope, wait=RecvWait(seconds)))
    assert isinstance(result, Received)
    return result


@pytest.fixture
def scope() -> Iterator[Scope]:
    connection = ConnectionId("anchor-pubsub")
    yield Scope.in_process(connection)
    hub.on_disconnect(connection)
    drop_session(connection)


def test_subscribe_publish_receive_roundtrip(scope: Scope) -> None:
    ops = _ops()
    subscribed = ops.subscribe("work.saved", scope=scope)
    assert isinstance(subscribed, Subscribed)
    assert subscribed.topic == "work.saved"

    published = ops.publish(
        "work.saved", PublishRequest(payload={"id": "b1"}), scope=scope
    )
    assert isinstance(published, Published)
    assert published.delivered == 1

    received = _receive(ops, scope)
    assert received.event is not None
    assert received.event.topic == "work.saved"
    assert received.event.payload == {"id": "b1"}

    assert _receive(ops, scope).event is None


def test_room_return_discards_queued_event_even_after_resubscribe(scope: Scope) -> None:
    class Seats(Placement):
        def revision_for(self, scope: Scope) -> int:
            return self.serial

    seats = Seats()
    seats.seats[scope] = "blue"
    ops = PubSubOperations(hub, hub_lifecycle, _ports(), seats.access)
    assert isinstance(ops.subscribe("saved", scope=scope), Subscribed)
    ops.publish("saved", PublishRequest(payload={"old": True}), scope=scope)
    del seats.seats[scope]
    seats.serial += 1
    seats.seats[scope] = "blue"
    assert isinstance(ops.subscribe("saved", scope=scope), Subscribed)
    assert _receive(ops, scope).event is None
    ops.publish("saved", PublishRequest(payload={"fresh": True}), scope=scope)
    event = _receive(ops, scope).event
    assert event and event.payload == {"fresh": True}


def test_resident_receives_scene_and_quarantine_but_not_after_move(
    scope: Scope,
) -> None:
    p = Placement()
    p.seats[scope] = "blue"
    ops = PubSubOperations(hub, hub_lifecycle, _ports(), p.access)
    scenes = SceneOperations(
        SceneOperationsDeps(p.store, p, hub_element_factory, hub), p.access
    )
    scenes.render(SHOW, scope=scope)
    sid = p.store.all_scene_ids()[0]
    ops.subscribe("pressed", scope=scope)
    ops.subscribe("scene:panel:quarantined", scope=scope)
    hub.publish(scope.connection_id, Topic("pressed"), {"scene_id": "panel"})
    assert _receive(ops, scope).event is not None
    p.store.quarantine(
        sid, QuarantineRecord(death_count=2, last_death_at=1, render_error="error")
    )
    scenes.update("panel", PATCH, scope=scope)
    event = _receive(ops, scope).event
    assert event and event.payload["status"] == "quarantined"
    p.seats[scope] = "gold"
    assert (
        hub.publish(scope.connection_id, Topic("pressed"), {"scene_id": "panel"}) == 0
    )
    assert isinstance(scenes.update("panel", PATCH, scope=scope), OpError)
    assert _receive(ops, scope).event is None


def test_denied_recv_does_not_take_ordinary_work(scope: Scope) -> None:
    p = Placement()
    p.seats[scope] = "blue"
    ops = PubSubOperations(hub, hub_lifecycle, _ports(), p.access)
    ops.subscribe("saved", scope=scope)
    ops.publish("saved", PublishRequest(payload={"page": 1}), scope=scope)
    del p.seats[scope]
    assert isinstance(asyncio.run(ops.receive(scope=scope, wait=RecvWait(0))), OpError)
    assert inbox_depth_for(scope.connection_id) == 1


def test_publish_with_no_subscribers_delivers_zero(scope: Scope) -> None:
    published = _ops().publish("no.one", PublishRequest(), scope=scope)
    assert isinstance(published, Published)
    assert published.delivered == 0


def test_unsubscribe_without_a_writer_is_a_noop(scope: Scope) -> None:
    result = _ops().unsubscribe("ghost", scope=scope)
    assert isinstance(result, Unsubscribed)
    assert result.topic == "ghost"


def test_receive_drains_without_blocking(scope: Scope) -> None:
    """recv passes timeout 0.0 so it takes what is queued now, never blocks."""
    inbox = StubSessionInbox()
    ops = PubSubOperations(hub, hub_lifecycle, _ports(bind_inbox_fn=inbox.bind))
    result = _receive(ops, scope)
    assert result.event is None
    assert inbox.timeouts == [0.0]


@final
class _Clock:
    """A hand-advanced monotonic clock, so lease expiry is deterministic."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def test_a_pubsub_only_client_keeps_its_scene_ownership_past_its_ttl() -> None:
    """A client that shows once then only unsubscribes must not self-reap.

    Every pubsub operation is authenticated, connection-scoped contact --
    unsubscribe included, even though it is the one call here with no
    writer to touch. Advancing the clock past the lease and running the
    reap sweep between calls mirrors the background timer ticking while
    the client sits between two ordinary unsubscribe calls.
    """
    clock = _Clock()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock)
    display = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    owner = ConnectionId("pubsub-only")
    lifecycle.arrive(owner, UNOBSERVED)
    scene_id = SceneId("pubsub-scene")
    display.apply(
        Scope.in_process(owner),
        AddElement(
            scene_id=scene_id, element=TextElement(id="t", content="x"), parent_id=None
        ),
    )
    ops = PubSubOperations(
        Hub(), lifecycle, _ports(lambda _c, _h: None, StubSessionInbox().bind)
    )

    for _ in range(3):
        clock.advance(1801.0)  # past the 1800s unidentified-session lease
        ops.unsubscribe("some.topic", scope=Scope.in_process(owner))
        assert lifecycle.depart_lapsed(frozenset()) == frozenset()

    assert clients.session_of(owner) is not None
    assert display.owner_of(scene_id, ElementId("t")) == owner


def test_unsubscribing_on_behalf_of_a_lapsed_owner_does_not_revive_it() -> None:
    """Only the owner reaching the Hub renews its lease, whichever verb it is."""
    clock = _Clock()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock)
    owner = ConnectionId("quiet")
    factory.lifecycle.arrive(owner, UNOBSERVED)
    ops = PubSubOperations(Hub(), factory.lifecycle, _ports(lambda _c, _h: None))
    clock.advance(1801.0)  # past the 1800s unidentified-session lease

    ops.unsubscribe("some.topic", scope=Scope.on_behalf_of(owner))

    assert owner not in factory.clients.live_sessions()


def test_subscribe_to_reserved_topic_is_refused(scope: Scope) -> None:
    result = _ops().subscribe(MENU_TOPIC, scope=scope)
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert MENU_TOPIC in result.reason
    # The refusal is total: no subscription was recorded.
    assert not hub.has_writer(scope.connection_id)


def test_publish_to_reserved_topic_is_refused_and_delivers_nothing(
    scope: Scope,
) -> None:
    # A listener is armed on the reserved topic so a leaked publish would land.
    ensure_writer(scope.connection_id, UNOBSERVED)
    result = _ops().publish(
        MENU_TOPIC, PublishRequest(payload={"spoof": 1}), scope=scope
    )
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    # Nothing was fanned out onto the inbox — the spoof never reached recv().
    assert _receive(_ops(), scope).event is None


def test_unsubscribe_from_reserved_topic_is_refused(scope: Scope) -> None:
    result = _ops().unsubscribe("lux.future", scope=scope)
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"


def test_genuine_hub_menu_click_still_lands_on_recv(scope: Scope) -> None:
    # The reserved gate closes only the public publish/subscribe path. A genuine
    # menu selection is enqueued by the Hub directly on the inbox and must still
    # be drained by recv() under the reserved lux.menu topic.
    ensure_writer(scope.connection_id, UNOBSERVED)
    delivered = offer(
        scope.connection_id,
        MenuSelection.of("save", {"menu": "File"}).observer_message(),
    )
    assert delivered is True

    received = _receive(_ops(), scope)
    assert received.event is not None
    assert received.event.topic == MENU_TOPIC
    assert received.event.payload == {"menu": "File", "item": "save"}


def test_non_reserved_topic_is_unaffected(scope: Scope) -> None:
    ops = _ops()
    subscribed = ops.subscribe("openTicket", scope=scope)
    assert isinstance(subscribed, Subscribed)
    assert subscribed.topic == "openTicket"
    published = ops.publish(
        "openTicket", PublishRequest(payload={"id": "t1"}), scope=scope
    )
    assert isinstance(published, Published)
    assert published.delivered == 1


def test_an_unidentified_session_that_only_subscribes_lists_its_host(
    scope: Scope,
) -> None:
    observed = Scope.observed(scope.connection_id, ClientHost("10.0.0.5"))

    _ops().subscribe("work.saved", scope=observed)

    session = hub_clients.session_of(scope.connection_id)
    assert session is not None
    assert session.client_hosts.names == ("10.0.0.5",)


def test_a_later_contact_from_a_second_host_is_listed_after_the_first(
    scope: Scope,
) -> None:
    ops = _ops()
    ops.subscribe(
        "work.saved", scope=Scope.observed(scope.connection_id, ClientHost("10.0.0.5"))
    )

    _receive(ops, Scope.observed(scope.connection_id, ClientHost("127.0.0.1")))

    session = hub_clients.session_of(scope.connection_id)
    assert session is not None
    assert session.client_hosts.names == ("10.0.0.5", "127.0.0.1")


async def _parked(connection_id: ConnectionId, count: int = 1) -> None:
    """Return once ``count`` waits are registered on the connection's inbox."""
    deadline = time.monotonic() + 5.0
    while inbox_for(connection_id).waiting() < count:
        assert time.monotonic() < deadline, "no wait parked within 5s"
        await asyncio.sleep(0.005)


_SESSION_GONE = (
    "the session ended, or never subscribed or called menu_set; "
    "subscribe again and call menu_set again"
)


def _message() -> ObserverMessage:
    return ObserverMessage(topic="t", payload={})


async def _wait_task(ops: PubSubOperations, scope: Scope, seconds: float) -> object:
    return await ops.receive(scope=scope, wait=RecvWait(seconds))


def test_a_parked_wait_returns_the_event_a_producer_thread_publishes(
    scope: Scope,
) -> None:
    """The wait is visibly parked before the event is published from another thread."""

    async def scenario() -> object:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        wait = asyncio.create_task(_wait_task(ops, scope, 5.0))
        await _parked(scope.connection_id)
        await asyncio.to_thread(
            ops.publish,
            "form.submit",
            PublishRequest(payload={"ok": True}),
            scope=scope,
        )
        return await wait

    result = asyncio.run(scenario())
    assert isinstance(result, Received)
    assert result.event is not None
    assert result.event.payload == {"ok": True}


def test_a_wait_cancelled_before_the_next_publish_leaves_it_for_the_retry(
    scope: Scope,
) -> None:
    """Start a wait, cancel it, start a second wait, publish: the second gets it."""

    async def scenario() -> object:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        first = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert inbox_for(scope.connection_id).waiting() == 0
        second = asyncio.create_task(_wait_task(ops, scope, 5.0))
        await _parked(scope.connection_id)
        ops.publish("form.submit", PublishRequest(payload={"n": 2}), scope=scope)
        return await second

    result = asyncio.run(scenario())
    assert isinstance(result, Received)
    assert result.event is not None
    assert result.event.payload == {"n": 2}


def test_a_wait_cancelled_after_it_was_handed_an_event_gives_the_event_back(
    scope: Scope,
) -> None:
    """The publish and the cancel land before the waiting task runs again.

    The producer hands the event to the parked waiter and schedules its wake; the
    cancel is delivered before the task resumes, so the task never returns the
    event. It must go back to the front of the queue for the next call.
    """

    async def scenario() -> object:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        first = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        ops.publish("form.submit", PublishRequest(payload={"n": 1}), scope=scope)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        return await ops.receive(scope=scope, wait=RecvWait())

    result = asyncio.run(scenario())
    assert isinstance(result, Received)
    assert result.event is not None
    assert result.event.payload == {"n": 1}


def test_a_cancelled_wait_hands_its_event_to_the_next_parked_wait(
    scope: Scope,
) -> None:
    async def scenario() -> object:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        first = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        second = asyncio.create_task(_wait_task(ops, scope, 5.0))
        await _parked(scope.connection_id, count=2)
        ops.publish("form.submit", PublishRequest(payload={"n": 1}), scope=scope)
        first.cancel()  # first was handed the event; second is still parked
        with pytest.raises(asyncio.CancelledError):
            await first
        return await second

    result = asyncio.run(scenario())
    assert isinstance(result, Received)
    assert result.event is not None
    assert result.event.payload == {"n": 1}


def test_receive_times_out_cleanly_when_nothing_arrives(scope: Scope) -> None:
    ops = _ops()
    ops.subscribe("form.submit", scope=scope)
    started = time.monotonic()
    received = _receive(ops, scope, 0.1)
    assert received.event is None
    assert time.monotonic() - started >= 0.09
    assert inbox_for(scope.connection_id).waiting() == 0


def test_receive_passes_the_wait_budget_to_the_inbox(scope: Scope) -> None:
    inbox = StubSessionInbox()
    ops = PubSubOperations(hub, hub_lifecycle, _ports(bind_inbox_fn=inbox.bind))
    _receive(ops, scope, 2.5)
    assert inbox.timeouts == [2.5]


def test_a_wait_whose_session_ends_is_told_so_not_none(scope: Scope) -> None:
    async def scenario() -> object:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        wait = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        await asyncio.to_thread(drop_session, scope.connection_id)
        return await wait

    result = asyncio.run(scenario())
    assert isinstance(result, OpError)
    assert result.code == "not_found"
    assert "session ended" in result.reason


@final
class _ContactSpy:
    """A lifecycle that records each contact; only ``contact`` is reached."""

    def __init__(self) -> None:
        self.contacts = 0

    def contact(self, scope: Scope) -> None:
        del scope
        self.contacts += 1


def test_a_wait_renews_the_lease_once_before_it_parks(scope: Scope) -> None:
    """The lease is renewed before the wait; nothing awaits while an event is held."""
    spy = _ContactSpy()
    ops = PubSubOperations(hub, cast("ClientLifecycle", spy), _ports())
    ops.subscribe("form.submit", scope=scope)
    spy.contacts = 0

    _receive(ops, scope, 0.05)

    assert spy.contacts == 1


@final
class _BlockingContact:
    """A lifecycle whose ``contact`` blocks, once armed, until it is released."""

    def __init__(self) -> None:
        self._armed = threading.Event()
        self._entered = threading.Event()
        self._release = threading.Event()

    def arm(self) -> None:
        self._armed.set()

    def wait_until_held(self) -> bool:
        """Block until a ``contact`` is held; ``False`` if none arrives."""
        return self._entered.wait(timeout=10.0)

    def release(self) -> None:
        self._release.set()

    def contact(self, scope: Scope) -> None:
        del scope
        if self._armed.is_set():
            self._entered.set()
            self._release.wait(timeout=10.0)


def test_a_recv_from_a_session_with_no_inbox_still_renews_its_lease(
    scope: Scope,
) -> None:
    spy = _ContactSpy()
    ops = PubSubOperations(hub, cast("ClientLifecycle", spy), _ports())

    result = asyncio.run(ops.receive(scope=scope, wait=RecvWait(0.0)))

    assert isinstance(result, OpError)
    assert result.code == "not_found"
    assert spy.contacts == 1


@final
class _FailableClock:
    """A Hub clock the test moves, and can make fail."""

    def __init__(self) -> None:
        self.now = 0.0
        self.is_failing = False

    def __call__(self) -> float:
        if self.is_failing:
            msg = "clock bug"
            raise RuntimeError(msg)
        return self.now


@final
class _Marker:
    """A menu marker that fails once armed; scene marks are ignored."""

    def __init__(self) -> None:
        self.is_armed = False

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        if self.is_armed:
            msg = "announce bug"
            raise AttributeError(msg)


_PAST_ANY_LEASE = 10_000.0
_NOT_FOUND_LOG = "recv ends as not_found"


def _agent_session(
    connection: ConnectionId,
) -> tuple[ClientLifecycle, _FailableClock, _Marker]:
    """A real lifecycle holding ``connection`` as a live agent session.

    An agent earns a menu entry on its kind alone, so a lapsed one that is
    renewed is a gain the menu must be told of.
    """
    clock, marker = _FailableClock(), _Marker()
    lifecycle = HubStoreFactory(
        GraceSetting(GracePeriod.default()), clock, Hub()
    ).lifecycle
    lifecycle.present_as(marker, MarkMenusSink(marker))
    identity = ClientIdentity(kind="mcp-session", name="claude", repo="/w/lux")
    lifecycle.identify(connection, identity, UNOBSERVED)
    return lifecycle, clock, marker


def _logged_not_found(caplog: pytest.LogCaptureFixture) -> bool:
    return any(_NOT_FOUND_LOG in r.getMessage() for r in caplog.records)


def test_a_lease_store_failure_in_a_recv_with_no_inbox_surfaces(
    scope: Scope, caplog: pytest.LogCaptureFixture
) -> None:
    lifecycle, clock, _ = _agent_session(scope.connection_id)
    clock.is_failing = True
    ops = PubSubOperations(hub, lifecycle, _ports())

    with (
        caplog.at_level(logging.INFO, logger="punt_lux.operations.pubsub"),
        pytest.raises(RuntimeError, match="clock bug"),
    ):
        asyncio.run(ops.receive(scope=scope, wait=RecvWait(0.0)))

    assert not _logged_not_found(caplog)


def test_a_failure_announcing_a_revived_session_in_a_recv_with_no_inbox_surfaces(
    scope: Scope, caplog: pytest.LogCaptureFixture
) -> None:
    lifecycle, clock, marker = _agent_session(scope.connection_id)
    clock.now = _PAST_ANY_LEASE
    marker.is_armed = True
    ops = PubSubOperations(hub, lifecycle, _ports())

    with (
        caplog.at_level(logging.INFO, logger="punt_lux.operations.pubsub"),
        pytest.raises(AttributeError, match="announce bug"),
    ):
        asyncio.run(ops.receive(scope=scope, wait=RecvWait(0.0)))

    assert not _logged_not_found(caplog)


def test_a_recv_with_no_inbox_logs_the_cause_without_the_connection_id(
    scope: Scope, caplog: pytest.LogCaptureFixture
) -> None:
    ops = _ops()

    with caplog.at_level(logging.INFO, logger="punt_lux.operations.pubsub"):
        asyncio.run(ops.receive(scope=scope, wait=RecvWait(0.0)))

    [record] = [r for r in caplog.records if r.name == "punt_lux.operations.pubsub"]
    assert record.levelno == logging.INFO
    assert "no inbox" in record.getMessage()
    assert str(scope.connection_id) not in record.getMessage()


def test_a_wait_whose_inbox_closes_logs_the_cause_without_the_connection_id(
    scope: Scope, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        ops = _ops()
        ops.subscribe("form.submit", scope=scope)
        wait = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        await asyncio.to_thread(drop_session, scope.connection_id)
        await wait

    with caplog.at_level(logging.INFO, logger="punt_lux.operations.pubsub"):
        asyncio.run(scenario())

    [record] = [r for r in caplog.records if r.name == "punt_lux.operations.pubsub"]
    assert "closed" in record.getMessage()
    assert str(scope.connection_id) not in record.getMessage()


def test_a_wait_held_in_its_lease_renewal_never_takes_a_reconnected_sessions_event(
    scope: Scope,
) -> None:
    """The inbox a wait parks on is the one it found when the call began.

    A same-identity reconnect while the call is held in its lease renewal must
    not move the old wait onto the new session's inbox: it ends as the session
    ended, and the new session gets its own event.
    """

    async def scenario() -> object:
        blocker = _BlockingContact()
        old = _ops(cast("ClientLifecycle", blocker))
        old.subscribe("form.submit", scope=scope)
        blocker.arm()
        wait = asyncio.create_task(_wait_task(old, scope, 5.0))
        assert await asyncio.to_thread(blocker.wait_until_held)
        await asyncio.to_thread(hub.on_disconnect, scope.connection_id)
        await asyncio.to_thread(drop_session, scope.connection_id)
        new = _ops()
        new.subscribe("form.submit", scope=scope)
        new.publish("form.submit", PublishRequest(payload={"n": 1}), scope=scope)
        blocker.release()
        return await wait

    result = asyncio.run(scenario())

    assert isinstance(result, OpError)
    assert result.code == "not_found"
    assert inbox_depth_for(scope.connection_id) == 1


def test_a_wait_cancelled_after_it_was_handed_an_event_never_loses_it(
    scope: Scope,
) -> None:
    """Block any contact after the hand-off, cancel the task: the event survives.

    Whatever the wait does once it holds an event, a cancel at that moment must
    leave the event either returned by that call or waiting for the next one.
    """

    async def scenario() -> list[object]:
        spy = _BlockingContact()
        ops = _ops(cast("ClientLifecycle", spy))
        ops.subscribe("form.submit", scope=scope)
        first = asyncio.create_task(_wait_task(ops, scope, 30.0))
        await _parked(scope.connection_id)
        ops.publish("form.submit", PublishRequest(payload={"n": 1}), scope=scope)
        spy.arm()
        await asyncio.sleep(0.2)
        first.cancel()
        first_outcome = (await asyncio.gather(first, return_exceptions=True))[0]
        spy.release()
        retry = await ops.receive(scope=scope, wait=RecvWait())
        return [first_outcome, retry]

    outcomes = asyncio.run(scenario())
    delivered = [r for r in outcomes if isinstance(r, Received) and r.event]
    assert len(delivered) == 1


def test_a_wait_right_after_its_session_was_dropped_is_told_so(scope: Scope) -> None:
    """The drop lands between the call's start and its park; it must not park fresh."""
    ops = _ops()
    ops.subscribe("form.submit", scope=scope)
    drop_session(scope.connection_id)

    result = asyncio.run(ops.receive(scope=scope, wait=RecvWait(5.0)))

    assert isinstance(result, OpError)
    assert result.code == "not_found"
    assert offer(scope.connection_id, _message()) is False


def test_a_receive_never_revives_a_session_that_lapsed_between_calls(
    scope: Scope,
) -> None:
    """The lapsed session's subscriptions are gone: say so, do not return none."""
    ops = _ops()
    ops.subscribe("form.submit", scope=scope)
    drop_session(scope.connection_id)  # the lapse sweep's departure sink

    result = asyncio.run(ops.receive(scope=scope, wait=RecvWait()))

    assert isinstance(result, OpError)
    assert "subscribe again" in result.reason
    assert offer(scope.connection_id, _message()) is False


def test_subscribing_again_after_the_session_ended_works(scope: Scope) -> None:
    ops = _ops()
    ops.subscribe("form.submit", scope=scope)
    drop_session(scope.connection_id)
    asyncio.run(ops.receive(scope=scope, wait=RecvWait()))

    ops.subscribe("form.submit", scope=scope)
    ops.publish("form.submit", PublishRequest(payload={"n": 3}), scope=scope)

    assert _receive(ops, scope).event is not None


def test_a_menu_only_session_that_lapsed_is_told_to_call_menu_set_again(
    scope: Scope,
) -> None:
    """Menu clicks need no subscription, so "subscribe again" alone cannot recover."""
    ensure_writer(scope.connection_id, UNOBSERVED)  # what menu_set arms
    drop_session(scope.connection_id)

    result = asyncio.run(_ops().receive(scope=scope, wait=RecvWait()))

    assert isinstance(result, OpError)
    assert result.reason == _SESSION_GONE


def test_a_session_that_never_subscribed_or_called_menu_set_gets_the_same_reason(
    scope: Scope,
) -> None:
    result = asyncio.run(_ops().receive(scope=scope, wait=RecvWait()))

    assert isinstance(result, OpError)
    assert result.reason == _SESSION_GONE
