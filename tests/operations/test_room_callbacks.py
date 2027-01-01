"""Room changes between callback registration, click, drain and delivery."""

from __future__ import annotations

import asyncio
import json

import pytest
from starlette.websockets import WebSocket, WebSocketDisconnect

from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.hub.hub import Hub
from punt_lux.hub.ws_listen import HubListenSession, ListenPorts
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.model.messages.listen import CallbackFrame
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import RegisterCallbackRequest
from punt_lux.wire.operations.menu_results import Ok
from tests.hub.test_owed_end_notices import _asked, _close, _show
from tests.hub.test_ws_listen import _CONN, _HEADERS, _wired
from tests.operations.test_room_access import ALICE, Placement
from tests.rest._fakes import SilentListener, make_facade

CLICK = CallbackInvocation(ALICE.connection_id, "notes")


def test_user_close_reaches_docked_window_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wired = _wired()
    p = Placement()
    owner = Scope.in_process(_CONN)
    p.seats[owner] = "blue"
    wired.hub.restrict(RoomAccess(wired.display, p))
    wired.router.restrict()
    with wired.client.websocket_connect("/ws", headers=_HEADERS) as ws:
        ws.receive_json()
        generation = _show(wired)
        del p.seats[owner]
        _close(monkeypatch, wired)
        request = _asked(ws)
        assert request["operation"] == "end"
        assert request["payload"] == {
            "frame_id": "board",
            "generation": generation.model_dump(),
        }


def test_hub_publish_local_visit_never_crosses_the_wire() -> None:
    hub = Hub()
    received: list[ObserverMessage] = []

    def writer(message: ObserverMessage) -> bool:
        received.append(message)
        return True

    conn = ALICE.connection_id
    topic = Topic("music.play")
    hub.register_writer(conn, writer)
    hub.subscribe(conn, topic)
    assert hub.publish(conn, topic, {"track": "Blue"}, visit=("blue", 3)) == 1
    assert hub.publish(conn, topic, {"track": "Gold"}) == 1
    assert [message.visit for message in received] == [("blue", 3), None]
    assert "visit" not in received[0].to_dict()


def resident(p: Placement) -> CallbackRouter:
    router = CallbackRouter(p.factory.clients)
    ops = make_facade(factory=p.factory, rooms=p.access, router=router, display_port=p)
    p.factory.lifecycle.attach(
        ALICE.connection_id,
        ClientIdentity(kind="mcp-session", name="Alice", repo="/w/lux"),
        SilentListener(),
        UNOBSERVED,
    )
    request = RegisterCallbackRequest.parse(CallbackFields("notes", "Notes"))
    assert isinstance(ops.register_callback(request, scope=ALICE), Ok)
    return router


@pytest.mark.parametrize("away", ["gold", ""])
def test_click_requires_the_registered_room(away: str) -> None:
    p = Placement()
    router = resident(p)
    assert router.route(CLICK) == "routed"
    assert router.take(ALICE.connection_id) == (CLICK,)
    p.move(away)
    assert router.route(CLICK) != "routed"
    assert not router.pending(ALICE.connection_id)
    p.move("blue")
    assert router.route(CLICK) == "routed"
    assert router.take(ALICE.connection_id) == (CLICK,)


@pytest.mark.parametrize("away", ["gold", ""])
def test_stale_hold_cannot_follow_owner_back(away: str) -> None:
    p = Placement()
    router = resident(p)
    assert router.route(CLICK) == "routed"
    p.move(away)
    p.move("blue")
    assert not router.pending(ALICE.connection_id)
    assert router.route(CLICK) == "routed"
    assert router.take(ALICE.connection_id) == (CLICK,)


class Socket(WebSocket):
    def __init__(self) -> None:
        self.scope = {"type": "websocket", "headers": []}
        self.sent: list[dict[str, object]] = []

    async def send_text(self, data: str) -> None:
        self.sent.append(json.loads(data))
        raise WebSocketDisconnect(code=1000)


def test_move_after_drain_before_socket_write() -> None:
    async def send() -> None:
        p = Placement()
        router = resident(p)
        socket = Socket()
        session = HubListenSession(
            socket,
            ALICE.connection_id,
            ClientIdentity(kind="app", name="notes"),
            ListenPorts(Hub(), p.factory.lifecycle, router, ClientCalls()),
        )
        assert router.route(CLICK) == "routed"
        session._drain_callbacks()
        p.move("gold")
        p.move("blue")
        session._outbound.put_nowait(CallbackFrame(callback_id="fresh"))
        await session._write_loop()
        assert socket.sent == [{"kind": "callback", "callback_id": "fresh"}]

    asyncio.run(send())


def test_launch_requires_the_same_listener_through_socket_delivery() -> None:
    p = Placement()
    router = resident(p)
    owner = ALICE.connection_id
    p.move("")
    assert router.route(CLICK) == "provider_gone"
    assert router.route(CallbackInvocation(owner, "notes", "forged")) == "provider_gone"
    issued = p.store.launches.issue(owner, "a" * 32, "notes")
    assert issued
    assert router.route(CallbackInvocation(owner, "notes", issued)) == "routed"
    (held,) = router.drain(owner)
    deferred = held.frame()
    assert not isinstance(deferred, CallbackFrame)
    assert deferred.resolve() == CallbackFrame(callback_id="notes", launch=issued)
    p.factory.lifecycle.attach(
        owner,
        ClientIdentity(kind="mcp-session", name="Alice", repo="/w/lux"),
        SilentListener(),
        UNOBSERVED,
    )
    assert deferred.resolve() is None
