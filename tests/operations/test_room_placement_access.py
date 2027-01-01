"""Check operations against actual Hub placement changes and separate panel lives."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.operations.room_requests import RoomAccess, RoomRequest
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError
from tests.rest._fakes import DEFAULT_CONNECTION, make_client


def test_writer_and_output_have_independent_assignments() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    display = factory.display
    access = RoomAccess(display, display.rooms)
    writer = ConnectionScopedId.compose(DEFAULT_CONNECTION, "writer")
    panel = ConnectionScopedId.compose(DEFAULT_CONNECTION, "panel")
    blue, gold = "a" * 32, "b" * 32
    text = [{"kind": "text", "id": "item", "content": "initial"}]
    # Supply a window which already exists when the user first assigns it.
    with make_client(factory=factory) as setup:
        assert (
            setup.put(
                "/scenes/writer", json={"scene_id": "writer", "elements": text}
            ).status_code
            == 200
        )

    def place(frame: str, serial: int, room: str, *, minimized: bool = False) -> None:
        decision = RoomPlacement(
            layout_id="1" * 32,
            generation=display.frames.generation_of(frame),
            serial=serial,
            room=room,
            minimized=minimized,
            user_placed=True,
        )
        assert display.rooms.receive(frame, frame, decision)

    with make_client(factory=factory, rooms=access) as client:

        def submit() -> int:
            return client.put(
                "/scenes/panel", json={"scene_id": "panel", "elements": text}
            ).status_code

        assert submit() == 409
        place(writer, 1, blue)
        assert submit() == 200
        assert display.rooms.frame_room(panel) == blue
        place(panel, 2, blue, minimized=True)
        assert submit() == 200
        request = access.begin(Scope.in_process(DEFAULT_CONNECTION))
        assert isinstance(request, RoomRequest)
        place(writer, 3, gold)
        assert submit() == 409
        assert client.get("/scenes/panel").status_code == 404
        place(writer, 4, blue)
        assert isinstance(request.commit(request.request_id, lambda: "late"), OpError)
        assert submit() == 200
        place(writer, 5, blue, minimized=True)
        assert submit() == 409
        assert display.rooms.frame_room(panel) == blue
        place(writer, 6, blue)
        place(panel, 7, gold)
        assert submit() == 409
        assert client.get("/scenes/panel").status_code == 404
