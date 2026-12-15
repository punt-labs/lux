"""PubSubOperations against the real Hub and session inbox."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from typing import TYPE_CHECKING, cast, final

import pytest

from punt_lux.hub import hub, hub_lifecycle
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory, hub_clients
from punt_lux.hub.inbox import (
    drop_session,
    ensure_writer,
    inbox_depth_for,
    next_event,
    offer,
)
from punt_lux.hub.menu_event import MENU_TOPIC, MenuSelection
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import AddElement
from punt_lux.wire.operations import OpError, PublishRequest
from punt_lux.wire.operations.pubsub import Received
from punt_lux.wire.operations.pubsub_acks import Published, Subscribed, Unsubscribed
from punt_lux.wire.operations.recv_wait import RecvWait

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.ports import EnsureWriter, NextEvent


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
    next_event_fn: NextEvent = next_event,
) -> HubPorts:
    """The one Hub-ports collaborator pubsub needs, with the rest stubbed off."""
    return HubPorts(
        element_factory=hub_element_factory,
        ensure_writer=ensure_writer_fn,
        next_event=next_event_fn,
        inbox_depth=inbox_depth_for,
        display_port=cast("DisplayPort", _ForbiddenDisplayPort()),
    )


def _ops() -> PubSubOperations:
    return PubSubOperations(hub, hub_lifecycle, _ports())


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

    received = ops.receive(scope=scope, wait=RecvWait())
    assert received.event is not None
    assert received.event.topic == "work.saved"
    assert received.event.payload == {"id": "b1"}

    assert ops.receive(scope=scope, wait=RecvWait()).event is None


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
    seen: list[float] = []

    def _record(_connection_id: ConnectionId, timeout: float) -> None:
        seen.append(timeout)
        return

    ops = PubSubOperations(hub, hub_lifecycle, _ports(next_event_fn=_record))
    result = ops.receive(scope=scope, wait=RecvWait())
    assert result.event is None
    assert seen == [0.0]


@final
class _Clock:
    """A hand-advanced monotonic clock, so lease expiry is deterministic."""

    def __init__(self, now: float = 0.0) -> None:
        self._now = now

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _no_event(_connection_id: ConnectionId, _timeout: float) -> ObserverMessage | None:
    return None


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
    ops = PubSubOperations(Hub(), lifecycle, _ports(lambda _c, _h: None, _no_event))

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
    assert _ops().receive(scope=scope, wait=RecvWait()).event is None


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

    received = _ops().receive(scope=scope, wait=RecvWait())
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

    ops.receive(
        scope=Scope.observed(scope.connection_id, ClientHost("127.0.0.1")),
        wait=RecvWait(),
    )

    session = hub_clients.session_of(scope.connection_id)
    assert session is not None
    assert session.client_hosts.names == ("10.0.0.5", "127.0.0.1")


def test_receive_waits_for_an_event_published_during_the_wait(scope: Scope) -> None:
    """One bounded wait returns the event that arrives after the wait began."""
    ops = _ops()
    ops.subscribe("form.submit", scope=scope)
    # The publisher runs only once the receiver is parked in the wait, so the
    # event arrives strictly between "inbox checked empty" and "wait ended".
    waiting = threading.Event()
    real_next_event = next_event

    def _signalling(
        connection_id: ConnectionId, timeout: float
    ) -> ObserverMessage | None:
        waiting.set()
        return real_next_event(connection_id, timeout)

    waiter = PubSubOperations(hub, hub_lifecycle, _ports(next_event_fn=_signalling))
    results: list[Received] = []
    thread = threading.Thread(
        target=lambda: results.append(waiter.receive(scope=scope, wait=RecvWait(5.0)))
    )
    thread.start()
    assert waiting.wait(timeout=5.0)
    ops.publish("form.submit", PublishRequest(payload={"ok": True}), scope=scope)
    thread.join(timeout=5.0)

    assert not thread.is_alive()
    assert results[0].event is not None
    assert results[0].event.payload == {"ok": True}


def test_receive_times_out_cleanly_when_nothing_arrives(scope: Scope) -> None:
    started = time.monotonic()
    received = _ops().receive(scope=scope, wait=RecvWait(0.1))
    assert received.event is None
    assert time.monotonic() - started >= 0.09


def test_receive_passes_the_wait_budget_to_the_inbox(scope: Scope) -> None:
    seen: list[float] = []

    def _record(_connection_id: ConnectionId, timeout: float) -> None:
        seen.append(timeout)

    ops = PubSubOperations(hub, hub_lifecycle, _ports(next_event_fn=_record))
    ops.receive(scope=scope, wait=RecvWait(2.5))
    assert seen == [2.5]
