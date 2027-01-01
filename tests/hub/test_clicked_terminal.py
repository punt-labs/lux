"""A terminal click follows its own frame, not a caller-selected origin."""

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


def test_terminal_click_is_bound_to_its_showing_and_uninterrupted_room() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    client = make_client(factory=factory)
    store = factory.display
    session = "0a1b2c3d.1"
    scene = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "shell"))
    element = ElementId("t")
    body = {
        "scene_id": "shell",
        "elements": [{"kind": "terminal", "session": session, "id": "t"}],
    }

    def show() -> None:
        assert client.put("/scenes/shell", json=body).status_code == 200

    def place(color: str, serial: int) -> None:
        decision = RoomPlacement(
            layout_id="1" * 32,
            generation=store.frames.generation_of(scene),
            serial=serial,
            room=color * 32,
            minimized=not color,
        )
        assert store.rooms.receive(scene, scene, decision)

    show()
    assert store.rooms.terminal_click(scene, element, session) is None
    place("a", 1)
    assert store.rooms.terminal_click(scene, element, "0a1b2c3d.2") is None
    assert store.rooms.terminal_click(scene, ElementId("other"), session) is None
    origin = TerminalOrigin(session)
    untrusted = Scope.on_behalf_of(DEFAULT_CONNECTION).from_terminal(origin)
    assert store.rooms.room_for(untrusted) is None
    assert (
        store.rooms.room_for(Scope.in_process(DEFAULT_CONNECTION).from_terminal(origin))
        is None
    )
    click = store.rooms.terminal_click(scene, element, session)
    assert click and not click.is_contact
    assert store.rooms.room_for(click) == "a" * 32
    place("b", 2)
    place("a", 3)
    assert store.rooms.room_for(click) is None
    queued = store.rooms.terminal_click(scene, element, session)
    assert queued
    assert client.delete("/scenes/shell").status_code == 200
    show()
    place("a", 4)
    assert store.rooms.room_for(queued) is None
    place("", 5)
    assert store.rooms.terminal_click(scene, element, session) is None
