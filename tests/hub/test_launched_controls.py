"""A listener receives only input from the live launched window that fired it."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from starlette.websockets import WebSocket

from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.hub.element_invocation_resolver import ElementInvocationResolver
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.launched_controls import ControlSource
from punt_lux.hub.ws_listen import HubListenSession, ListenPorts
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.ids import SceneId, Topic
from punt_lux.wire.model.messages.listen import EventFrame, SubscribeFrame
from punt_lux.wire.model.messages.observer import ObserverMessage
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import SessionCallback
from tests.rest._fakes import SilentListener

if TYPE_CHECKING:
    from starlette.types import Message

    from punt_lux.hub.room_delivery import DeferredFrame

_BLUE = "a" * 32
_GOLD = "b" * 32
_TOPIC = Topic("music.play")
_APP = ClientIdentity(kind="app", name="player")


class Player:
    def __init__(self) -> None:
        self.hub = Hub()
        self.factory = HubStoreFactory(
            GraceSetting(GracePeriod.default()), hub=self.hub
        )
        self.store = self.factory.display
        self.access = RoomAccess(self.store, self.store.rooms)
        self.hub.restrict(self.access)
        self.owner = _APP.connection_id
        self.listener = SilentListener()
        self.factory.lifecycle.attach(self.owner, _APP, self.listener, UNOBSERVED)
        self.hub.register_writer(self.owner, lambda _: True)
        self.hub.listen(self.owner, _TOPIC, UNOBSERVED, {})
        assert _TOPIC in self.hub.topics_for(self.owner)

    def show(
        self, name: str, *, launch: bool = True, identity: ClientIdentity = _APP
    ) -> SceneId:
        owner = identity.connection_id
        lifecycle = self.factory.lifecycle
        if owner != self.owner:
            lifecycle.attach(owner, identity, SilentListener(), UNOBSERVED)
        scope = Scope.in_process(owner)
        if launch:
            entry = SessionCallback(id=name, label=name, frame_id=name)
            assert lifecycle.register_callback(owner, entry, UNOBSERVED) == "registered"
            key = self.store.launches.issue(owner, _BLUE, name)
            assert key
            scope = scope.from_click(key)
        scene = SceneId(ConnectionScopedId.compose(owner, name))
        self.store.show_scene(
            scope,
            scene,
            [ButtonElement(id="play", label="Play")],
            ScenePresentation(scene),
        )
        return scene

    def place(
        self, scene: SceneId, room: str = _BLUE, serial: int = 1, *, dock: bool = False
    ) -> None:
        assert self.store.rooms.receive(
            scene,
            scene,
            RoomPlacement(
                generation=self.store.frames.generation_of(scene),
                room=room,
                layout_id="1" * 32,
                serial=serial,
                minimized=dock,
            ),
        )

    def queued(self, scene: SceneId, **payload: str) -> DeferredFrame | None:
        invocation = RemoteEventHandlerInvocation(
            scene_id=scene, element_id="play", action="button_clicked"
        )
        with self.store.write_lock():
            resolved = ElementInvocationResolver(self.store).resolve(invocation)
            assert resolved is not None
            with ControlSource(resolved, "").firing():
                message = ObserverMessage(topic=_TOPIC, payload=payload)
                visit = self.hub.delivery(self.owner, message)
                if visit is None:
                    return None
                return visit.defer(EventFrame(topic=_TOPIC, payload=dict(payload)))


def test_only_the_actual_owned_launched_scene_may_supply_input() -> None:
    player = Player()
    music = player.show("music")
    assert player.queued(music) is None  # no Display confirmation yet
    player.place(music)
    panel = player.show("output", launch=False)
    player.place(panel)
    other = player.show("music", identity=ClientIdentity(kind="app", name="other"))
    player.place(other)
    assert player.queued(panel) is None
    assert player.queued(other) is None
    assert player.queued(music, scene_id="output") is None
    assert player.queued(music, element_id="missing") is None
    good = player.queued(music, scene_id="music", element_id="play")
    assert good is not None and good.resolve() is not None
    # Outside the real dispatch a matching payload still has no authority.
    assert player.hub.publish(player.owner, _TOPIC, {"scene_id": "music"}) == 0
    assert player.hub.publish(player.owner, _TOPIC, {}) == 0
    scope = Scope.in_process(player.owner)
    assert player.access.visit_for(scope) is None
    assert player.access.event_visit(scope, "music") is None


def test_move_and_dock_invalidate_only_the_affected_window() -> None:
    player = Player()
    first, second = player.show("one"), player.show("two")
    player.place(first)
    player.place(second, _GOLD)
    old, other = player.queued(first), player.queued(second)
    assert old is not None and other is not None
    player.place(first, _GOLD, 2)
    player.place(first, _BLUE, 3)
    assert old.resolve() is None
    fresh = player.queued(first)
    assert fresh is not None and fresh.resolve() is not None
    player.place(first, _BLUE, 4, dock=True)
    assert player.queued(first) is None
    assert fresh.resolve() is None
    assert other.resolve() is not None


@pytest.mark.parametrize(
    "change", ["close", "refresh", "disconnect", "replace", "dial"]
)
def test_stale_input_dies_before_socket_write(change: str) -> None:
    player = Player()
    music = player.show("music")
    player.place(music)
    queued = player.queued(music)
    assert queued is not None and queued.resolve() is not None
    if change == "close":
        player.store.frames.remove_frame(music)
        player.place(player.show("music"))
    elif change == "refresh":
        player.show("music", launch=False)
    elif change == "disconnect":
        player.factory.lifecycle.detach(player.owner, player.listener)
    elif change == "replace":
        player.factory.lifecycle.attach(
            player.owner, _APP, SilentListener(), UNOBSERVED
        )
    else:
        player.store.rooms.connected("replacement")
    assert queued.resolve() is None


def test_terminal_and_files_listeners_do_not_acquire_the_control_path() -> None:
    player = Player()
    terminal = ClientIdentity.terminal_daemon(30)
    helper = terminal.connection_id
    lifecycle = player.factory.lifecycle
    lifecycle.attach(helper, terminal, SilentListener(), UNOBSERVED)
    assert player.access.controls_for(Scope.in_process(helper)) is None
    assert (
        lifecycle.register_service(player.owner, "files.maintenance", UNOBSERVED)
        == "registered"
    )
    assert player.access.controls_for(Scope.in_process(player.owner)) is None


def test_replaced_listener_cannot_subscribe_its_successor() -> None:
    asyncio.run(_replace())


async def _replace() -> None:
    async def receive() -> Message:
        raise AssertionError("no socket reads during subscription")

    async def send(_message: Message) -> None:
        raise AssertionError("no socket writes during subscription")

    hub = Hub()
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=hub)
    hub.restrict(RoomAccess(factory.display, factory.display.rooms))
    ports = ListenPorts(
        hub, factory.lifecycle, CallbackRouter(factory.clients), ClientCalls()
    )
    owner = _APP.connection_id

    def attach() -> HubListenSession:
        socket = WebSocket({"type": "websocket", "headers": []}, receive, send)
        session = HubListenSession(socket, owner, _APP, ports)
        assert session._attach_and_register_writer()
        return session

    old, current = attach(), attach()
    try:
        current._apply(SubscribeFrame(topics=(_TOPIC,)), 1)
        old._apply(SubscribeFrame(topics=("late",)), 1)
        assert hub.topics_for(owner) == frozenset({_TOPIC})
        fabricated = ObserverMessage(topic=_TOPIC, payload={"scene_id": "music"})
        assert not current.deliver_event(fabricated)
        assert not old.deliver_event(fabricated)
    finally:
        old._teardown()
        current._teardown()
    assert not hub.topics_for(owner)
