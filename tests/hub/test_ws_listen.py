"""The persistent WebSocket listen leg — handshake, callback push, event push.

Drives the real :class:`HubListenTransport` over fresh domain objects through
Starlette's ``TestClient``. The handshake declares identity in the same
``X-Lux-Client-*`` headers REST uses, so a callback registered under that identity
is routed to the very connection the WebSocket bound — the two legs' shared id.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import gc
import inspect
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import CellType
from typing import Self, final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from punt_lux.hub.call_outcomes import (
    Lost,
    ProviderBusyError,
    Refused,
    Replied,
    TimedOut,
)
from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.callback_menu import CallbackMenu
from punt_lux.hub.callback_ports import CallbackListener
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.departure_cascade import DepartureCascade
from punt_lux.hub.departure_sinks import DepartureSink
from punt_lux.hub.frame_end_outcome import FrameEnded, FrameEndRelayed
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_clients import HubClientRegistry
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.inbox import bind_inbox, drop_session, inbox_for, offer
from punt_lux.hub.inbox_closed_error import InboxClosedError
from punt_lux.hub.menu_presence import MarkMenusSink
from punt_lux.hub.ws_listen import HubListenSession, ListenPorts
from punt_lux.hub.ws_transport import HubListenTransport
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.connection_identity import ConnectionSeed
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_ending import FrameEnding
from punt_lux.wire.model.ids import SceneId, Topic
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.messages.listen import CallbackFrame, ServerFrames
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.messages.relay_frames import ReplyFrame
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback
from punt_lux.wire.operations.pubsub import Received
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.operations.test_pubsub_operations import _ports
from tests.operations.test_room_access import Placement

_HEADERS = {
    "X-Lux-Client-Kind": "app",
    "X-Lux-Client-Name": "voxd",
    "X-Lux-Client-Host": "test-host",
    "X-Lux-Client-Repo": "/w/vox",
}
_CONN = ConnectionSeed(
    {"kind": "app", "name": "voxd", "host": "test-host", "repo": "/w/vox"}
).connection_id


@final
class _MenuFlag:
    """A DirtyMarker recording the menu re-pushes a teardown triggers."""

    _menus: int
    __slots__ = ("_menus",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._menus = 0
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        raise AssertionError("the listen leg must never mark a scene dirty")

    def mark_menus(self) -> None:
        self._menus += 1

    @property
    def pushes(self) -> int:
        return self._menus


@final
class _Clock:
    """A monotonic clock the test advances, so a lease lapses on demand."""

    _now: float
    __slots__ = ("_now",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 0.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


@dataclass(frozen=True, slots=True)
class _Wiring:
    """One mounted listen transport and the domain objects it writes through.

    Returned whole rather than as a tuple: a test names the parts it uses, and
    the menu flag is reachable without a fifth positional element nobody reads.
    """

    client: TestClient
    hub: Hub
    clients: HubClientRegistry
    display: HubDisplay
    router: CallbackRouter
    menus: _MenuFlag
    lifecycle: ClientLifecycle
    calls: ClientCalls


def _wired(
    clock: Callable[[], float] = time.monotonic,
    call_clock: Callable[[], float] = time.monotonic,
    call_deadline_s: float = ClientCalls.DEADLINE_S,
) -> _Wiring:
    hub = Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    display = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    router = CallbackRouter(clients)
    menus = _MenuFlag()
    lifecycle.present_as(menus, MarkMenusSink(menus))
    app = FastAPI()
    calls = ClientCalls(boot="t", clock=call_clock, deadline_s=call_deadline_s)
    HubListenTransport(hub, lifecycle, router, calls).mount(app)
    return _Wiring(
        TestClient(app), hub, clients, display, router, menus, lifecycle, calls
    )


def _eventually(predicate: Callable[[], bool], *, timeout: float = 2.0) -> None:
    """Spin until ``predicate`` holds — the read loop applies frames off-thread."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition not reached within timeout")


_IDENTITY = ClientIdentity(kind="app", name="voxd", host="test-host", repo="/w/vox")


@final
class _SilentLeg:
    """A leg that holds the slot and never delivers — a socket mid-teardown."""

    def wake(self) -> None:
        """Deliberately silent: the click stays in the hold for the next connect."""


def _leg_of(clients: HubClientRegistry) -> CallbackListener | None:
    """The listen leg the connection's session holds, or none."""
    session = clients.session_of(_CONN)
    return None if session is None else session.listener


def _register(lifecycle: ClientLifecycle, callback_id: str) -> None:
    """Register a callback the way a connected app does — against its own leg."""
    outcome = lifecycle.register_callback(
        _CONN, SessionCallback(id=callback_id, label="Notes"), UNOBSERVED
    )
    assert outcome == "registered"


def test_the_handshake_readies_the_shared_connection_id() -> None:
    client = _wired().client
    with client.websocket_connect("/ws", headers=_HEADERS) as ws:
        assert ws.receive_json() == {
            "kind": "ready",
            "connection_id": str(_CONN),
            "owed_ends": [],
            "kept_frames": [],
        }


def test_inbox_listener_keeps_topic_delivery_on_mcp() -> None:
    """A listener for frame lifetime must leave the MCP inbox writer intact."""
    wired = _wired()
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=["lux.mcp-inbox"]
    ) as ws:
        assert str(ws.accepted_subprotocol) == "lux.mcp-inbox"
        assert ws.receive_json()["connection_id"] == str(_AGENT_CONN)
        wired.clients.require_listener(_AGENT_CONN)
        assert not wired.hub.has_writer(_AGENT_CONN)
        ws.send_json({"kind": "subscribe", "topics": ["test"]})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1002


_NOTICES = ["lux.mcp-inbox.notify", "lux.mcp-inbox"]


def test_scene_listener_orders_close_and_reshow_without_waking() -> None:
    """The socket carries the owner's titles, never the peer's or a stale close."""
    wired = _wired()
    protocols = ["lux.mcp-inbox.scenes", *_NOTICES]
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=protocols
    ) as ws:
        assert str(ws.accepted_subprotocol) == protocols[0]
        assert ws.receive_json()["connection_id"] == str(_AGENT_CONN)
        scene = SceneId(ConnectionScopedId.compose(_AGENT_CONN, "report"))
        frame = ConnectionScopedId.compose(_AGENT_CONN, "review")
        wired.display.show_scene(
            Scope.in_process(_CONN),
            SceneId(ConnectionScopedId.compose(_CONN, "report")),
            [TextElement(id="note", content="peer")],
            ScenePresentation(ConnectionScopedId.compose(_CONN, "review"), "Peer"),
        )
        old = wired.display.show_scene(
            Scope.in_process(_AGENT_CONN),
            scene,
            [TextElement(id="note", content="old")],
            ScenePresentation(frame, "Old"),
        )
        assert ws.receive_json() == {
            "kind": "scene",
            "scene_id": "report",
            "title": "Old",
        }
        wired.display.frames.end_frame(frame, scene, old)
        assert ws.receive_json() == {"kind": "scene_removed", "scene_id": "report"}
        wired.display.show_scene(
            Scope.in_process(_AGENT_CONN),
            scene,
            [TextElement(id="note", content="new")],
            ScenePresentation(frame, "New"),
        )
        wired.display.frames.end_frame(frame, scene, old)
        ws.send_json({"kind": "renew", "checkpoint": 1})
        notice = ServerFrames.validate_json(ws.receive_text())
        assert notice.model_dump() == {
            "kind": "scene",
            "scene_id": "report",
            "title": "New",
        }
        assert ws.receive_json() == {"kind": "checkpoint", "id": 1, "revision": 0}


def test_scene_listener_sees_removal_after_detached_owner_returns() -> None:
    """A retained frame may have unowned roots when its old connection returns."""
    wired = _wired()
    protocols = ["lux.mcp-inbox.scenes"]
    scene = SceneId(ConnectionScopedId.compose(_AGENT_CONN, "report"))
    frame = ConnectionScopedId.compose(_AGENT_CONN, "review")
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=protocols
    ) as ws:
        ws.receive_json()
        wired.display.show_scene(
            Scope.in_process(_AGENT_CONN),
            scene,
            [TextElement(id="n", content="x")],
            ScenePresentation(frame),
        )
        assert ws.receive_json()["title"] == ""
    wired.lifecycle.depart(_AGENT_CONN)
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=protocols
    ) as ws:
        ws.receive_json()
        wired.display.frames.remove_frame(frame)
        ws.send_json({"kind": "renew", "checkpoint": 1})
        assert ws.receive_json() == {"kind": "scene_removed", "scene_id": "report"}


def test_notice_is_scoped_coalesced_and_never_consumes_an_event() -> None:
    wired = _wired()
    private = ObserverMessage(topic="form.submit", payload={"answer": "private"})
    drop_session(_AGENT_CONN)
    try:
        with wired.client.websocket_connect(
            "/ws", headers=dict(_AGENT_HEADERS), subprotocols=_NOTICES
        ) as ws:
            assert str(ws.accepted_subprotocol) == _NOTICES[0]
            assert ws.receive_json()["kind"] == "ready"
            ws.send_json({"kind": "renew", "checkpoint": 1})
            assert ws.receive_json() == {"kind": "checkpoint", "id": 1, "revision": 0}
            with pytest.raises(InboxClosedError):
                bind_inbox(_AGENT_CONN)
            inbox = inbox_for(_AGENT_CONN)
            assert offer(_AGENT_CONN, private)
            assert ws.receive_json() == {
                "kind": "inbox",
                "revision": 1,
                "pending": True,
            }
            for topic in ("menu.choose", "tree.selected", "markdown.link"):
                inbox.put(ObserverMessage(topic=topic, payload={"text": "private"}))
            assert inbox.depth() == 4
            ws.send_json({"kind": "renew", "checkpoint": 2})
            assert ws.receive_json() == {"kind": "checkpoint", "id": 2, "revision": 1}
            assert inbox.depth() == 4
            assert asyncio.run(inbox.take(0)) == private
            assert len(inbox.drain()) == 3
            assert ws.receive_json() == {
                "kind": "inbox",
                "revision": 2,
                "pending": False,
            }
            assert asyncio.run(inbox.take(0)) is None
    finally:
        drop_session(_AGENT_CONN)


def test_notice_reconnect_recovers_queued_work_after_lost_hint() -> None:
    wired = _wired()
    inbox = inbox_for(_AGENT_CONN)
    inbox.put(ObserverMessage(topic="menu.choose", payload={}))
    try:
        for _ in range(2):
            with wired.client.websocket_connect(
                "/ws", headers=dict(_AGENT_HEADERS), subprotocols=_NOTICES
            ) as ws:
                assert str(ws.accepted_subprotocol) == _NOTICES[0]
                assert ws.receive_json()["kind"] == "ready"
                assert ws.receive_json()["pending"] is True
                assert inbox.depth() == 1
        assert asyncio.run(inbox.take(0)) is not None
    finally:
        drop_session(_AGENT_CONN)


def test_a_reaped_inbox_listener_cannot_revive_the_old_owner() -> None:
    """Renewing after a sweep must force a fresh pair and fresh subscriptions."""
    clock = _Clock()
    wired = _wired(clock)
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=["lux.mcp-inbox"]
    ) as ws:
        ws.receive_json()
        clock.advance(_FAR_FUTURE)
        assert _AGENT_CONN in wired.lifecycle.depart_lapsed(frozenset())
        ws.send_json(_RENEW)
        # An invalid frame also closes an unguarded socket, bounding the test.
        ws.send_text("bad")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert wired.clients.session_of(_AGENT_CONN) is None
        assert closed.value.code == 1008


def test_inbox_takeover_retires_the_old_socket_writer_before_ready() -> None:
    """A lingering socket must not get the new MCP subscriber's events."""
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=dict(_AGENT_HEADERS)) as old:
        old.receive_json()
        assert wired.hub.has_writer(_AGENT_CONN)
        with wired.client.websocket_connect(
            "/ws", headers=dict(_AGENT_HEADERS), subprotocols=["lux.mcp-inbox"]
        ) as new:
            new.receive_json()
            assert not wired.hub.has_writer(_AGENT_CONN)


def test_an_unidentified_handshake_is_refused() -> None:
    client = _wired().client
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws") as ws:
        ws.receive_json()


def test_a_routed_click_is_pushed_to_the_live_connection() -> None:
    wired = _wired()
    client, router = wired.client, wired.router
    with client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready — the leg holds the connection's slot by now
        _register(wired.lifecycle, "notes")
        assert router.route(CallbackInvocation(_CONN, "notes")) == "routed"
        assert ws.receive_json() == {"kind": "callback", "callback_id": "notes"}


def test_a_click_buffered_before_connect_is_drained_on_connect() -> None:
    """The hold outlives the leg, so a click nobody delivered survives the gap.

    A callback dies with the listener that registered it, but the hold does not:
    a click already routed when the socket goes is buffered, and the next
    connection of the same identity drains it before anything new is routed. The
    quiet leg here is a listener that took the slot and never delivers, which is
    what a socket in mid-teardown amounts to.
    """
    wired = _wired()
    client, router = wired.client, wired.router
    quiet = _SilentLeg()
    wired.lifecycle.attach(_CONN, _IDENTITY, quiet, UNOBSERVED)
    outcome = wired.lifecycle.register_callback(
        _CONN, SessionCallback(id="notes", label="Notes"), UNOBSERVED
    )
    assert outcome == "registered"
    assert router.route(CallbackInvocation(_CONN, "notes")) == "routed"

    with client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        # The buffered click drains on connect, before any new route.
        assert ws.receive_json() == {"kind": "callback", "callback_id": "notes"}


def test_a_departed_connections_menu_items_leave_with_it() -> None:
    """No ghost entries: an item whose owner is gone must not stay clickable.

    A callback outliving its listener is an entry the user can click into
    silence — the click routes "Ok", lands in a hold, and nothing ever drains
    it. The session itself survives, because the same identity reconnecting
    re-registers from ``on_connect``; only the callbacks go.
    """
    wired = _wired()
    client, clients = wired.client, wired.clients
    with client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready — the leg is up and holds the connection's slot
        _register(wired.lifecycle, "notes")
        session = clients.session_of(_CONN)
        assert session is not None
        assert session.owns_callback("notes")

    _eventually(lambda: not _owns(clients, "notes"))
    survivor = clients.session_of(_CONN)
    assert survivor is not None  # the session stays; a reconnect re-registers
    assert survivor.identity is not None


def _owns(clients: HubClientRegistry, callback_id: str) -> bool:
    session = clients.session_of(_CONN)
    return session is not None and session.owns_callback(callback_id)


def test_a_subscribed_topics_publish_is_pushed() -> None:
    wired = _wired()
    client, hub = wired.client, wired.hub
    with client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        ws.send_json({"kind": "subscribe", "topics": ["music.play"]})
        _eventually(lambda: Topic("music.play") in hub.topics_for(_CONN))
        hub.publish(_CONN, Topic("music.play"), {"album_id": "jazz-1"})
        assert ws.receive_json() == {
            "kind": "event",
            "topic": "music.play",
            "payload": {"album_id": "jazz-1"},
        }


def test_vox_subscription_stays_in_the_original_room() -> None:
    wired = _wired()
    p = Placement()
    caller = Scope.in_process(_CONN)
    p.seats[caller] = "blue"
    wired.hub.restrict(RoomAccess(wired.display, p))
    topic = Topic("music.play")
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        ws.send_json({"kind": "subscribe", "topics": [topic]})
        _eventually(lambda: topic in wired.hub.topics_for(_CONN))
        assert wired.hub.publish(_CONN, topic, {"track": 1}) == 1
        assert ws.receive_json()["payload"] == {"track": 1}
        p.seats[caller] = "gold"
        assert wired.hub.publish(_CONN, topic, {"track": 2}) == 0
        del p.seats[caller]
        assert wired.hub.publish(_CONN, topic, {"track": 3}) == 0
        p.seats[caller] = "blue"
        assert wired.hub.publish(_CONN, topic, {"track": 4}) == 1
        assert ws.receive_json()["payload"] == {"track": 4}


def test_a_non_json_frame_closes_the_connection_as_a_protocol_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = _wired().client
    with (
        caplog.at_level("INFO", logger="punt_lux.hub.ws_listen"),
        client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()  # ready
        ws.send_text("this is not a frame")
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1002  # protocol error, not a 1011 server fault
    assert "json_invalid" in caplog.text
    assert "this is not a frame" not in caplog.text


def test_a_malformed_frame_logs_the_names_of_the_fields_never_their_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = _wired().client
    with (
        caplog.at_level("INFO", logger="punt_lux.hub.ws_listen"),
        client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()  # ready
        ws.send_json({"kind": "reply", "request_id": "forged\nvalue", "payload": {}})
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 1002
    assert "request_id" in caplog.text
    assert "forged" not in caplog.text


def test_an_unknown_frame_kind_closes_the_connection_as_a_protocol_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = _wired().client
    with (
        caplog.at_level("INFO", logger="punt_lux.hub.ws_listen"),
        client.websocket_connect("/ws", headers=_HEADERS) as ws,
    ):
        ws.receive_json()  # ready
        ws.send_json({"kind": "teleport"})  # not a defined client frame
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
        assert exc.value.code == 1002
    assert "union_tag_invalid" in caplog.text
    assert "teleport" not in caplog.text


@final
class _GoneWebSocket:
    """A WebSocket whose send raises, standing in for a peer that has gone away."""

    # A socket that has gone reports no peer, as Starlette's ``client`` may.
    client = None

    def __init__(self, send_error: Exception) -> None:
        self._send_error = send_error

    async def accept(self) -> None:
        """Accepting succeeds; the peer is only discovered gone on the first write."""

    async def send_text(self, _text: str) -> None:
        raise self._send_error


def _session_over(send_error: Exception) -> HubListenSession:
    hub = Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=hub)
    lifecycle = factory.lifecycle
    clients = factory.clients
    return HubListenSession(
        _GoneWebSocket(send_error),  # type: ignore[arg-type]  # structural fake for the write path
        _CONN,
        ClientIdentity(kind="app", name="voxd", host="test-host", repo="/w/vox"),
        ListenPorts(hub, lifecycle, CallbackRouter(clients), ClientCalls()),
    )


def test_the_write_loop_ends_cleanly_when_the_peer_disconnected() -> None:
    # A send to a peer already going away raises WebSocketDisconnect; a normal
    # disconnect must not become a server error out of run().
    async def scenario() -> None:
        session = _session_over(WebSocketDisconnect(code=1006))
        session._outbound.put_nowait(CallbackFrame(callback_id="notes"))
        await session._write_loop()  # returns rather than propagating

    asyncio.run(scenario())


def test_the_write_loop_ends_cleanly_on_a_send_after_close() -> None:
    # Once starlette has seen the close, send raises RuntimeError; that too is
    # peer-gone, not a fault, so the loop ends cleanly.
    async def scenario() -> None:
        session = _session_over(RuntimeError("Cannot call send once closed"))
        session._outbound.put_nowait(CallbackFrame(callback_id="notes"))
        await session._write_loop()

    asyncio.run(scenario())


def test_a_peer_that_dies_before_the_handshake_leaves_no_listener() -> None:
    """The gate's own invariant: no listener outlives the connection that made it.

    A client can go away between the accept and the handshake write, by which
    point the listener is registered. If that failure escaped the teardown, the
    Hub would hold a listener for a connection nothing can reach — and would then
    admit a menu callback from that identity, since holding a listener is exactly
    what the registration gate checks for.
    """
    hub = Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=hub)
    lifecycle = factory.lifecycle
    clients = factory.clients
    router = CallbackRouter(clients)

    async def _drive() -> None:
        # The session binds the running loop at construction, so it is built here.
        session = HubListenSession(
            _GoneWebSocket(WebSocketDisconnect(code=1006)),  # type: ignore[arg-type]  # structural fake
            _CONN,
            ClientIdentity(kind="app", name="voxd", host="test-host", repo="/w/vox"),
            ListenPorts(hub, lifecycle, router, ClientCalls()),
        )
        await session.run()

    with pytest.raises(WebSocketDisconnect):
        asyncio.run(_drive())

    session = clients.session_of(_CONN)
    assert session is not None
    assert not session.is_push_reachable  # nothing is left holding the gate open


def test_a_second_live_session_of_one_identity_takes_the_connection() -> None:
    """Two sessions of one identity share a connection, and the newest owns it.

    The id is derived from the identity, so a second process — or a reconnect
    that beats its predecessor's teardown — lands on the same slot. Whoever
    connected last is the one a click must reach.
    """
    wired = _wired()
    client, clients = wired.client, wired.clients
    with client.websocket_connect("/ws", headers=_HEADERS) as first:
        first.receive_json()  # ready
        first_leg = _leg_of(clients)
        with client.websocket_connect("/ws", headers=_HEADERS) as second:
            second.receive_json()  # ready
            second_leg = _leg_of(clients)

            assert second_leg is not None
            assert second_leg is not first_leg


def test_a_new_leg_arrives_with_none_of_its_predecessors_menu_entries() -> None:
    """Reachable with no interleaving at all — just a connect while one is live.

    Left in place, the predecessor's entries stay in the bar with every click
    routed to the newcomer, and nothing would ever withdraw them: the session
    that could has lost the slot.
    """
    wired = _wired()
    client, clients, menus = wired.client, wired.clients, wired.menus
    with client.websocket_connect("/ws", headers=_HEADERS) as first:
        first.receive_json()  # ready
        _register(wired.lifecycle, "notes")
        assert _owns(clients, "notes")
        pushes = menus.pushes

        with client.websocket_connect("/ws", headers=_HEADERS) as second:
            second.receive_json()  # ready
            assert not _owns(clients, "notes")
            # The bar must lose them here. Nothing else would: this session may
            # register nothing, and a click on a cleared entry finds the fault
            # rather than repairing it.
            assert menus.pushes == pushes + 1


def test_a_first_leg_with_no_entries_to_clear_asks_for_no_menu_push() -> None:
    """The mark tracks entries that stopped being deliverable, not connects."""
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        assert wired.menus.pushes == 0


def test_a_superseded_sessions_teardown_leaves_its_successor_whole() -> None:
    """The stale teardown: the defect this whole design exists to rule out.

    The predecessor departs *after* the successor has taken the slot — the order
    a reconnect after a backoff produces, with the predecessor still suspended
    awaiting its cancelled writer. Unguarded, its teardown removes the
    successor's leg and callbacks, and nothing repairs that: the successor keeps
    renewing its lease, so no sweep ever reaches it, and it goes on believing it
    is push-reachable while owning nothing.
    """
    wired = _wired()
    client, clients, router = wired.client, wired.clients, wired.router
    predecessor = contextlib.ExitStack()
    first = predecessor.enter_context(client.websocket_connect("/ws", headers=_HEADERS))
    first.receive_json()  # ready

    with client.websocket_connect("/ws", headers=_HEADERS) as second:
        second.receive_json()  # ready
        successor = _leg_of(clients)
        _register(wired.lifecycle, "notes")

        # It departs while the successor is live and pumping. Closing the client
        # side joins the server task, so its teardown has run by the time this
        # returns — removing the ownership guard makes the asserts below fail.
        predecessor.close()

        assert _leg_of(clients) is successor  # the slot was not taken
        assert _owns(clients, "notes")  # nor were its entries
        # And it is still reachable: a click routes and lands on its socket.
        assert router.route(CallbackInvocation(_CONN, "notes")) == "routed"
        assert second.receive_json() == {"kind": "callback", "callback_id": "notes"}


def test_a_stale_teardown_leaves_the_successors_subscriptions_and_writer() -> None:
    """A stale teardown must not drop the successor's subscriptions or writer.

    The connection's writer and its subscriptions belong, by the time a
    superseded session resumes, to the session that replaced it. Removing them
    wholesale would silence a live leg — so the departing session removes only
    what its own writer installed, which here is nothing.
    """
    wired = _wired()
    client, hub = wired.client, wired.hub
    predecessor = contextlib.ExitStack()
    first = predecessor.enter_context(client.websocket_connect("/ws", headers=_HEADERS))
    first.receive_json()  # ready

    with client.websocket_connect("/ws", headers=_HEADERS) as second:
        second.receive_json()  # ready
        second.send_json({"kind": "subscribe", "topics": ["music.play"]})
        _eventually(lambda: Topic("music.play") in hub.topics_for(_CONN))

        predecessor.close()  # its teardown runs before this returns

        assert hub.has_writer(_CONN)  # the successor's binding stands
        assert Topic("music.play") in hub.topics_for(_CONN)
        hub.publish(_CONN, Topic("music.play"), {"album_id": "jazz-1"})
        assert second.receive_json() == {
            "kind": "event",
            "topic": "music.play",
            "payload": {"album_id": "jazz-1"},
        }


def test_a_superseded_leg_takes_the_subscriptions_it_made_when_it_goes() -> None:
    """The other half of ownership: a departing session's own topics must go too.

    A subscription's handler is the subscribing session's ``deliver_event``, and
    the registry keys handlers under the connection, which its successor shares.
    Left behind, every publish on that topic feeds an outbound queue whose write
    task was cancelled — counted as delivered, growing without bound, pinning a
    dead session and its socket for the life of the process — and nothing can
    withdraw it, because ``unsubscribe`` resolves the connection's current
    writer, which is the successor's. So removal is by the handler's own
    identity, on every path, whoever holds the slot.
    """
    wired = _wired()
    client, hub = wired.client, wired.hub
    predecessor = contextlib.ExitStack()
    first = predecessor.enter_context(client.websocket_connect("/ws", headers=_HEADERS))
    first.receive_json()  # ready
    first.send_json({"kind": "subscribe", "topics": ["music.play"]})
    _eventually(lambda: Topic("music.play") in hub.topics_for(_CONN))

    with client.websocket_connect("/ws", headers=_HEADERS) as second:
        second.receive_json()  # ready
        second.send_json({"kind": "subscribe", "topics": ["music.stop"]})
        _eventually(lambda: Topic("music.stop") in hub.topics_for(_CONN))

        predecessor.close()  # its teardown runs before this returns

        assert hub.topics_for(_CONN) == frozenset({Topic("music.stop")})
        assert hub.publish(_CONN, Topic("music.play"), {"album_id": "jazz-1"}) == 0
        assert hub.publish(_CONN, Topic("music.stop"), {}) == 1
        assert second.receive_json() == {
            "kind": "event",
            "topic": "music.stop",
            "payload": {},
        }


def test_a_departed_session_still_has_its_writer_and_subscriptions_released() -> None:
    """Nothing holds the slot, so nothing else will ever clean up after this leg.

    A short-lease session whose socket lingers past its lease is departed —
    deregistered and released — by the registry's single atomic coordinator
    while the socket is still open, exactly as the background reap timer would
    on an idle Hub. Its teardown then finds no session at all — neither its
    own nor a successor's — and skipping the release there strands the writer
    binding and its subscriptions with nobody left to withdraw them. The bar
    is re-pushed for the same reason: whatever entries the session showed went
    with it. A mere read (``live_sessions``) is deliberately not what departs
    it — reads change nothing here (see ``HubClientRegistry``'s own reads).
    """
    clock = _Clock()
    wired = _wired(clock)
    hub, clients, menus = wired.hub, wired.clients, wired.menus
    headers = {**_HEADERS, "X-Lux-Client-Lease-Ttl": "5"}

    with wired.client.websocket_connect("/ws", headers=headers) as ws:
        ws.receive_json()  # ready
        ws.send_json({"kind": "subscribe", "topics": ["music.play"]})
        _eventually(lambda: Topic("music.play") in hub.topics_for(_CONN))
        wired.lifecycle.register_callback(
            _CONN, SessionCallback(id="m", label="M"), UNOBSERVED
        )
        marked = menus.pushes

        clock.advance(6.0)  # past the declared 5s lease
        assert clients.live_sessions() == {}  # a read: still just a filter
        assert _CONN in clients.sessions()  # unchanged — reads never depart
        wired.lifecycle.depart_lapsed(frozenset())  # the coordinator's atomic sweep

    _eventually(lambda: not hub.has_writer(_CONN))
    assert hub.topics_for(_CONN) == frozenset()
    # The sweep marks the bar once, through the sink the registration bound; the
    # teardown that finds no session adds nothing and binds nothing.
    assert menus.pushes == marked + 1


def test_the_teardown_contains_no_await() -> None:
    """The condition the whole teardown rests on, checked structurally.

    Nothing may interleave between the detach, the menu mark, and the release of
    this session's writer and subscriptions. On a single event loop that holds
    exactly as long as the teardown has no suspension point. An ``await`` added
    here would reopen the window and quietly invalidate the model this design was
    verified against, so it is caught at the source rather than waited for in
    production.
    """
    source = Path(inspect.getsourcefile(HubListenSession) or "").read_text()
    teardown = next(
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name == "_teardown"
    )
    suspensions = [
        node
        for node in ast.walk(teardown)
        if isinstance(node, ast.Await | ast.AsyncWith | ast.AsyncFor)
    ]
    assert suspensions == [], "_teardown must stay await-free; see its docstring"


_VOX_IDENTITY = ClientIdentity(
    kind="app", name="voxd", host="test-host", repo="/w/vox", lease_ttl=5.0
)


def _listen_session(
    hub: Hub, lifecycle: ClientLifecycle, clients: HubClientRegistry
) -> HubListenSession:
    """Build a session bound to a fresh loop, for calling its sync methods directly."""

    async def _build() -> HubListenSession:
        return HubListenSession(
            _GoneWebSocket(WebSocketDisconnect(code=1006)),  # type: ignore[arg-type]  # never driven
            _CONN,
            _VOX_IDENTITY,
            ListenPorts(hub, lifecycle, CallbackRouter(clients), ClientCalls()),
        )

    return asyncio.run(_build())


def _agent_listen_session(
    hub: Hub, lifecycle: ClientLifecycle, clients: HubClientRegistry
) -> HubListenSession:
    """Build an agent's session on a fresh loop, for calling its sync methods."""

    async def _build() -> HubListenSession:
        return HubListenSession(
            _GoneWebSocket(WebSocketDisconnect(code=1006)),  # type: ignore[arg-type]  # never driven
            _AGENT_CONN,
            _AGENT_IDENTITY,
            ListenPorts(hub, lifecycle, CallbackRouter(clients), ClientCalls()),
        )

    return asyncio.run(_build())


def test_ws_reconnect_never_lands_inside_an_open_departure_cascade() -> None:
    """A same-identity WS reconnect must never land inside an open cascade.

    Concretely: a Vox music-control listener's ``TimedReap`` races its own
    reconnect. Without ``_attach_and_register_writer`` holding the same
    ``StoreLock`` a departure cascade holds across its registry-removal-to-
    cascade-tail span, the reconnect's fresh listener and writer land, then
    the stale reap's delayed ``Hub.on_disconnect`` wipes them out -- no event
    delivery until the connection reconnects yet again.

    The interleaving is forced deterministically, the same shape as the
    register_client-vs-reap race: the cascade tail is wrapped to signal it
    has been reached, then sleep briefly -- an explicit window for the
    reconnecting thread to attempt landing its own listener and writer.
    """
    clock = _Clock()
    hub = Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    lifecycle = factory.lifecycle

    clients = factory.clients
    original = _listen_session(hub, lifecycle, clients)
    original._attach_and_register_writer()
    clock.advance(6.0)  # past the declared 5s lease; nothing else ever renews it

    tail_reached = threading.Event()
    original_run_all = DepartureCascade.run_all

    def _paused_run_all(
        self: DepartureCascade, connection_ids: frozenset[ConnectionId]
    ) -> None:
        tail_reached.set()
        threading.Event().wait(timeout=0.2)  # window for the racing reconnect
        original_run_all(self, connection_ids)

    new_writer_installed = threading.Event()

    def _reconnect() -> None:
        tail_reached.wait(timeout=2.0)
        reconnect = _listen_session(hub, lifecycle, clients)
        reconnect._attach_and_register_writer()  # blocks on StoreLock when fixed
        new_writer_installed.set()

    reconnect_thread = threading.Thread(target=_reconnect)

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(DepartureCascade, "run_all", _paused_run_all)
        reconnect_thread.start()
        lifecycle.depart_lapsed(frozenset())
        reconnect_thread.join(timeout=2.0)

    assert new_writer_installed.is_set()
    assert hub.has_writer(_CONN)


_AGENT_IDENTITY = ClientIdentity(
    kind="mcp-session", name="claude", host="test-host", repo="/w/lux"
)


def _agent_labels(clients: HubClientRegistry) -> list[str]:
    """Every entry label under the Clients menu, as the next send would carry."""
    return [
        entry.label
        for menu in CallbackMenu().read(clients.named_sessions())
        for submenu in menu.items
        if isinstance(submenu, Menu)
        for entry in submenu.items
        if isinstance(entry, MenuAction)
    ]


def test_a_listen_attach_of_an_agent_marks_menus_and_its_lapse_withdraws_it() -> None:
    """The second identify path: the handshake identity must reach the Display too."""
    clock, menus, hub = _Clock(), _MenuFlag(), Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.present_as(menus, MarkMenusSink(menus))
    app = FastAPI()
    # Production hands the transport the display's own registry, so the reaper
    # and the listen leg see one set of sessions.
    HubListenTransport(
        hub,
        lifecycle,
        CallbackRouter(clients),
        ClientCalls(),
    ).mount(app)
    headers = {
        "X-Lux-Client-Kind": "mcp-session",
        "X-Lux-Client-Name": "claude",
        "X-Lux-Client-Repo": "/w/lux",
        "X-Lux-Client-Lease-Ttl": "5",
    }

    with TestClient(app).websocket_connect("/ws", headers=headers) as ws:
        ws.receive_json()  # ready
        assert menus.pushes >= 1
        assert _agent_labels(clients) == ["claude"]
        before = menus.pushes

        clock.advance(6.0)  # past the declared lease; nothing renews it
        lifecycle.depart_lapsed(frozenset())

        assert menus.pushes > before
        assert _agent_labels(clients) == []


_AGENT_HEADERS = {
    "X-Lux-Client-Kind": "mcp-session",
    "X-Lux-Client-Name": "claude",
    "X-Lux-Client-Host": "test-host",
    "X-Lux-Client-Repo": "/w/lux",
}
_AGENT_CONN = ConnectionSeed(
    {"kind": "mcp-session", "name": "claude", "host": "test-host", "repo": "/w/lux"}
).connection_id
_RENEW = {"kind": "renew"}
_FAR_FUTURE = 1_000_000.0  # past any kind's lease; nothing renews


@dataclass(frozen=True, slots=True)
class _AgentRig:
    """A listen transport over a display whose clock and menu marks the test owns."""

    client: TestClient
    lifecycle: ClientLifecycle
    clients: HubClientRegistry
    clock: _Clock
    menus: _MenuFlag

    def departure_marks(self) -> int:
        """How many menu marks one departure of the agent raises: its sinks."""
        before = self.menus.pushes
        self.lifecycle.depart(_AGENT_CONN)
        return self.menus.pushes - before


def _agent_rig() -> _AgentRig:
    clock, menus, hub = _Clock(), _MenuFlag(), Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.present_as(menus, MarkMenusSink(menus))
    app = FastAPI()
    HubListenTransport(
        hub,
        lifecycle,
        CallbackRouter(clients),
        ClientCalls(),
    ).mount(app)
    return _AgentRig(TestClient(app), lifecycle, clients, clock, menus)


def test_a_read_loop_frame_on_a_live_session_only_renews() -> None:
    rig = _agent_rig()
    with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
        ws.receive_json()  # ready
        before = rig.menus.pushes

        ws.send_json(_RENEW)
        ws.send_json(_RENEW)
        _eventually(lambda: rig.clients.session_of(_AGENT_CONN) is not None)

        assert rig.menus.pushes == before


def test_renewing_a_lapsed_agent_marks_menus_and_restores_its_entry() -> None:
    rig = _agent_rig()
    with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
        ws.receive_json()  # ready
        rig.clock.advance(_FAR_FUTURE)  # lapsed, unswept: the roster omits it
        assert _agent_labels(rig.clients) == []
        before = rig.menus.pushes

        ws.send_json(_RENEW)

        _eventually(lambda: _agent_labels(rig.clients) == ["claude"])
        assert rig.menus.pushes > before


def test_reviving_a_swept_socket_marks_menus_and_binds_one_sink() -> None:
    """D3: a swept session whose socket lingers is revived by its next frame."""
    rig = _agent_rig()
    with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
        ws.receive_json()  # ready
        rig.clock.advance(_FAR_FUTURE)
        rig.lifecycle.depart_lapsed(frozenset())
        assert not (rig.clients.session_of(_AGENT_CONN) is not None)
        before = rig.menus.pushes

        ws.send_json(_RENEW)

        _eventually(lambda: rig.clients.session_of(_AGENT_CONN) is not None)
        assert rig.menus.pushes > before
        assert _agent_labels(rig.clients) == ["claude"]
        assert rig.departure_marks() == 1


def test_a_revived_session_departs_with_a_mark_not_a_ghost() -> None:
    rig = _agent_rig()
    with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
        ws.receive_json()  # ready
        rig.clock.advance(_FAR_FUTURE)
        rig.lifecycle.depart_lapsed(frozenset())
        ws.send_json(_RENEW)
        _eventually(lambda: rig.clients.session_of(_AGENT_CONN) is not None)
        before = rig.menus.pushes

        rig.lifecycle.depart(_AGENT_CONN)

        assert rig.menus.pushes > before
        assert _agent_labels(rig.clients) == []


def test_reconnecting_the_same_identity_n_times_leaves_one_menu_sink() -> None:
    rig = _agent_rig()
    for _ in range(3):
        with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
            ws.receive_json()  # ready

    assert rig.departure_marks() == 1


def test_the_menu_sink_ws_listen_binds_is_the_same_object_on_every_attach() -> None:
    rig = _agent_rig()
    bound: list[DepartureSink] = []
    real_bind = DepartureCascade.bind_sink

    def _recording(
        self: DepartureCascade, connection_id: ConnectionId, sink: DepartureSink
    ) -> None:
        bound.append(sink)
        real_bind(self, connection_id, sink)

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(DepartureCascade, "bind_sink", _recording)
        for _ in range(3):
            with rig.client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
                ws.receive_json()  # ready

    assert bound
    assert all(sink == bound[0] for sink in bound)


def test_no_bound_sink_references_a_departed_listen_session() -> None:
    clock, hub = _Clock(), Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    lifecycle = factory.lifecycle
    clients = factory.clients
    session = _agent_listen_session(hub, lifecycle, clients)
    session._attach_and_register_writer()
    session._teardown()

    closures = [r for r in gc.get_referrers(session) if isinstance(r, CellType)]

    assert closures == []  # a sink closing over the session would pin it


@final
class _SceneMarker:
    """A DirtyMarker recording which scenes a revival retitles."""

    scenes: list[SceneId]
    __slots__ = ("scenes",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.scenes = []
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.scenes.append(scene_id)

    def mark_menus(self) -> None:
        """Menus are not what this test observes."""


def test_a_read_loop_frame_from_a_lapsed_survivor_marks_its_scenes() -> None:
    clock, marker, hub = _Clock(), _SceneMarker(), Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), clock=clock, hub=hub)
    factory.lifecycle.present_as(marker, MarkMenusSink(marker))
    app = FastAPI()
    HubListenTransport(
        hub, factory.lifecycle, CallbackRouter(factory.clients), ClientCalls()
    ).mount(app)
    client = TestClient(app)
    with client.websocket_connect("/ws", headers=_AGENT_HEADERS) as ws:
        ws.receive_json()  # ready
        scene = SceneId("claude-scene")
        factory.display.replace_scene(
            Scope.in_process(_AGENT_CONN), scene, [TextElement(id="t", content="x")]
        )
        clock.advance(_FAR_FUTURE)  # lapsed, unswept
        marker.scenes.clear()

        ws.send_json(_RENEW)

        _eventually(lambda: scene in marker.scenes)


def _session_of(wired: _Wiring) -> HubListenSession:
    """The live listen session holding the connection's slot."""
    leg = _leg_of(wired.clients)
    assert isinstance(leg, HubListenSession)
    return leg


def test_a_relayed_request_reaches_the_client_and_its_reply_resolves_the_call() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        call = _session_of(wired).relay("terminal", "ls", {"x": 1})

        frame = ws.receive_json()
        assert frame == {
            "kind": "request",
            "request_id": call.frame.request_id,
            "service": "terminal",
            "operation": "ls",
            "payload": {"x": 1},
            "origin": "",
        }
        ws.send_text(
            ReplyFrame(
                request_id=call.frame.request_id, payload={"ok": 1}
            ).model_dump_json()
        )

        assert call.wait() == Replied({"ok": 1})


def test_a_disconnect_resolves_the_calls_pending_on_the_session_as_lost() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        call = _session_of(wired).relay("terminal", "new", {})
        ws.receive_json()  # the request reached the client; it never answers

    assert call.wait() == Lost()


def test_a_frame_over_the_size_limit_closes_the_leg_as_too_big() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        ws.send_text("x" * (ClientCalls.MAX_FRAME_BYTES + 1))

        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == 1009


def test_a_reply_larger_than_the_cap_resolves_the_call_as_a_fault() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        call = _session_of(wired).relay("terminal", "ls", {})
        ws.receive_json()
        big = ReplyFrame(
            request_id=call.frame.request_id,
            payload={"blob": "x" * (ClientCalls.MAX_REPLY_BYTES + 1)},
        )
        ws.send_text(big.model_dump_json())

        outcome = call.wait()

    assert isinstance(outcome, Refused)
    assert outcome.code == "fault"


def test_the_ninth_relayed_request_on_a_session_is_refused_without_a_frame() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        session = _session_of(wired)
        for _ in range(ClientCalls.PER_SESSION_LIMIT):
            session.relay("terminal", "ls", {})

        with pytest.raises(ProviderBusyError):
            session.relay("terminal", "ls", {})


def test_a_reply_over_the_cap_in_bytes_is_refused_even_when_short_in_characters() -> (
    None
):
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        call = _session_of(wired).relay("terminal", "ls", {})
        ws.receive_json()
        blob = "é" * (ClientCalls.MAX_REPLY_BYTES // 2 + 100)  # 2 bytes each
        assert len(blob) < ClientCalls.MAX_REPLY_BYTES
        ws.send_text(
            ReplyFrame(
                request_id=call.frame.request_id, payload={"blob": blob}
            ).model_dump_json()
        )

        outcome = call.wait()

    assert isinstance(outcome, Refused)
    assert outcome.code == "fault"


def test_a_session_whose_writer_has_ended_ends_and_its_calls_are_lost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def writer_fails_on_its_first_send(self: HubListenSession) -> None:
        await self._outbound.get()  # taken off the queue, then the socket fails

    monkeypatch.setattr(HubListenSession, "_write_loop", writer_fails_on_its_first_send)
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        call = _session_of(wired).relay("terminal", "ls", {})

        outcome = call.wait()

    assert outcome == Lost()


def test_a_request_whose_call_ended_while_it_was_queued_is_never_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    wired = _wired(call_clock=lambda: now[0])
    release = threading.Event()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()  # ready
        session = _session_of(wired)
        socket = session._ws  # the one place a test can hold the socket's writer
        send = socket.send_text

        async def held(text: str) -> None:
            await asyncio.to_thread(release.wait)
            await send(text)

        monkeypatch.setattr(socket, "send_text", held)  # a backed-up socket
        first = session.relay("terminal", "ls", {})
        stale = session.relay("terminal", "ls", {})
        now[0] += ClientCalls.DEADLINE_S + 1  # the second call's deadline passes
        assert stale.wait() == TimedOut()
        release.set()
        third = session.relay("terminal", "ls", {})

        sent = [ws.receive_json()["request_id"] for _ in range(2)]

    assert sent == [first.frame.request_id, third.frame.request_id]


_INBOX_PROTOCOLS = ["lux.mcp-inbox", "lux.mcp-inbox.notify", "lux.mcp-inbox.scenes"]
_WINDOW = ConnectionScopedId.compose(_AGENT_CONN, "board")
_GAME = SceneId(ConnectionScopedId.compose(_AGENT_CONN, "game"))


@pytest.fixture
def agent_inbox() -> Iterator[None]:
    """Drop the agent's inbox however the test left it."""
    yield
    drop_session(_AGENT_CONN)


def _show_owner_window(wired: _Wiring) -> None:
    wired.display.show_scene(
        Scope.in_process(_AGENT_CONN),
        _GAME,
        [TextElement(id="t", content="x")],
        ScenePresentation(
            frame_id=_WINDOW,
            ending=FrameEnding(lifetime="owned", end_action="owner"),
        ),
    )


@pytest.mark.parametrize("protocol", _INBOX_PROTOCOLS)
def test_a_leg_that_only_accompanies_an_inbox_is_not_asked_to_end_a_window(
    protocol: str, agent_inbox: None
) -> None:
    wired = _wired()
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=[protocol]
    ) as ws:
        ws.receive_json()  # ready
        inbox = inbox_for(_AGENT_CONN)
        _show_owner_window(wired)
        frames = wired.display.frames

        outcome = frames.end_current(_WINDOW)

        assert isinstance(outcome, FrameEnded), outcome
        assert not wired.display.scene_roots(_GAME)
        assert [end.frame_id for end in frames.owed_ends(_AGENT_CONN)] == ["board"]
        assert [message.topic for message in inbox.drain()] == ["lux.frame"]


def test_an_applet_leg_is_still_asked_and_keeps_its_window_until_it_answers() -> None:
    wired = _wired()
    with wired.client.websocket_connect("/ws", headers=dict(_AGENT_HEADERS)) as ws:
        ws.receive_json()  # ready
        _show_owner_window(wired)

        outcome = wired.display.frames.end_current(_WINDOW)

        assert isinstance(outcome, FrameEndRelayed), outcome
        assert wired.display.scene_roots(_GAME)
        assert wired.display.frames.owed_ends(_AGENT_CONN) == ()


def test_unplaced_receive_claims_only_its_owed_close(agent_inbox: None) -> None:
    wired = _wired()
    p = Placement()
    rooms = RoomAccess(wired.display, p)
    owner = Scope.in_process(_AGENT_CONN)
    ops = PubSubOperations(wired.hub, wired.lifecycle, _ports(), rooms)
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=["lux.mcp-inbox"]
    ) as ws:
        ws.receive_json()
        inbox = inbox_for(_AGENT_CONN)
        _show_owner_window(wired)
        inbox.put(ObserverMessage(topic="private", payload={"hidden": True}))
        assert isinstance(wired.display.frames.end_current(_WINDOW), FrameEnded)
        answer = asyncio.run(ops.receive(scope=owner, wait=RecvWait(0)))
        assert isinstance(answer, Received) and answer.event
        assert answer.event.topic == "lux.frame"
        assert answer.event.payload["frame_id"] == "board"
        assert not wired.display.frames.owed_ends(_AGENT_CONN)
        assert inbox.drain()[0].topic == "private"


def test_a_paired_window_of_a_session_with_no_inbox_goes_and_stays_owed(
    agent_inbox: None,
) -> None:
    wired = _wired()
    with wired.client.websocket_connect(
        "/ws", headers=dict(_AGENT_HEADERS), subprotocols=["lux.mcp-inbox"]
    ) as ws:
        ws.receive_json()  # ready
        _show_owner_window(wired)
        frames = wired.display.frames

        outcome = frames.end_current(_WINDOW)

        assert isinstance(outcome, FrameEnded), outcome
        assert not wired.display.scene_roots(_GAME)
        assert len(frames.owed_ends(_AGENT_CONN)) == 1
        # A later subscribe makes an inbox, which holds no notice of the close.
        assert inbox_for(_AGENT_CONN).drain() == ()
        assert len(frames.owed_ends(_AGENT_CONN)) == 1
