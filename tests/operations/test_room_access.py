"""Room access at the scene store and delayed Display reply boundaries."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.display_reply import DisplayReplied, DisplayReply
from punt_lux.operations.display_state_proxy import DisplayStateProxy
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import (
    Cleared,
    OpError,
    RenderRequest,
    SceneShown,
    UpdateRequest,
)
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

ALICE = Scope.in_process(ConnectionId("alice"))
BOB = Scope.in_process(ConnectionId("bob"))
PANEL = ConnectionScopedId.compose(ALICE.connection_id, "panel")
SHOW = RenderRequest.parse(
    {"scene_id": "panel", "elements": [{"kind": "text", "id": "t", "content": "one"}]}
)
PATCH = UpdateRequest.parse([{"id": "t", "set": {"content": "two"}}])


class Placement:
    def __init__(self) -> None:
        self.seats = {ALICE: "blue", BOB: "blue"}
        self.frames: dict[str, str] = {}
        self.serial = 0
        self.factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        self.store = self.factory.display
        self.access = RoomAccess(self.store, self)
        self.ops = SceneOperations(
            SceneOperationsDeps(self.store, self, hub_element_factory, Hub()),
            self.access,
        )

    def room_for(self, scope: Scope) -> str | None:
        return self.seats.get(scope)

    def revision_for(self, scope: Scope) -> int:
        return self.serial if scope == ALICE else 0

    def frame_room(self, frame_id: str) -> str | None:
        return self.frames.get(frame_id)

    def inherit(self, frame_id: str, room: str) -> None:
        self.frames.setdefault(frame_id, room)

    def move(self, room: str) -> None:
        with self.store.write_lock():
            self.seats.pop(ALICE, None)
            if room:
                self.seats[ALICE] = room
            self.serial += 1

    def mark_dirty(self, scene_id: SceneId) -> None:
        pass

    def mark_menus(self) -> None:
        pass

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        self.move("gold")
        self.move("blue")
        return DisplayReplied({"scenes": {PANEL: {"secret": 42}}, "frames": []})

    def ping(self, wait: float | None) -> DisplayReply:
        raise AssertionError

    @property
    def is_connected(self) -> bool:
        return True


def test_owner_moves_separately_from_panel() -> None:
    p = Placement()
    assert isinstance(p.ops.render(SHOW, scope=ALICE), SceneShown)
    assert p.frames[PANEL] == "blue"
    assert isinstance(p.ops.update("panel", PATCH, scope=ALICE), SceneShown)
    assert isinstance(p.ops.update("panel", PATCH, scope=BOB), OpError)
    assert isinstance(p.ops.clear(scene_id="panel", scope=BOB), OpError)
    p.move("gold")
    assert isinstance(p.ops.update("panel", PATCH, scope=ALICE), OpError)
    assert isinstance(p.ops.render(SHOW, scope=ALICE), OpError)
    p.move("blue")
    assert isinstance(p.ops.update("panel", PATCH, scope=ALICE), SceneShown)
    p.frames[PANEL] = "gold"
    assert isinstance(p.ops.update("panel", PATCH, scope=ALICE), OpError)
    p.move("")
    assert isinstance(p.ops.render(SHOW, scope=ALICE), OpError)
    assert isinstance(p.ops.clear(scene_id="panel", scope=ALICE), Cleared)


@pytest.mark.parametrize("away", ["gold", ""])
def test_late_cancel_and_write_after_return(away: str) -> None:
    p = Placement()
    old = p.access.begin(ALICE)
    other = p.access.begin(BOB)
    assert not isinstance(old, OpError) and not isinstance(other, OpError)
    p.move(away)
    p.move("blue")
    current = p.access.begin(ALICE)
    assert not isinstance(current, OpError)
    assert not current.cancel(old.request_id)
    assert isinstance(
        current.commit(old.request_id, lambda: pytest.fail("wrong ID")), OpError
    )
    assert isinstance(
        old.commit(old.request_id, lambda: pytest.fail("late write")), OpError
    )
    assert current.commit(current.request_id, lambda: "new") == "new"
    assert isinstance(current.commit(current.request_id, lambda: "replay"), OpError)
    assert other.commit(other.request_id, lambda: "bob") == "bob"


def test_discard_display_reply_after_return() -> None:
    p = Placement()
    assert isinstance(p.ops.render(SHOW, scope=ALICE), SceneShown)
    assert isinstance(DisplayStateProxy(p, p.access).snapshot(ALICE), OpError)


def test_departure_during_decode_cannot_install_after_return() -> None:
    p = Placement()

    def decoder(connection: ConnectionId) -> JsonElementFactory:
        p.move("gold")
        p.move("blue")
        return hub_element_factory(connection)

    ops = SceneOperations(SceneOperationsDeps(p.store, p, decoder, Hub()), p.access)
    assert isinstance(ops.render(SHOW, scope=ALICE), OpError)
    assert not p.store.all_scene_ids()
    assert p.frames == {}
    assert isinstance(p.ops.render(SHOW, scope=ALICE), SceneShown)


def test_cancel_retires_only_one_pending_request() -> None:
    p = Placement()
    first = p.access.begin(ALICE)
    second = p.access.begin(ALICE)
    assert not isinstance(first, OpError) and not isinstance(second, OpError)
    assert first.cancel(first.request_id)
    assert not first.cancel(first.request_id)
    assert isinstance(first.commit(first.request_id, lambda: "stale"), OpError)
    assert second.commit(second.request_id, lambda: "active") == "active"


def test_moved_panel_drops_cached_widget_and_active_tab() -> None:
    class Moved(Placement):
        def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
            self.frames[PANEL] = "gold"
            return DisplayReplied(
                {
                    "scenes": {PANEL: {"secret": 42}},
                    "frames": [{"frame_id": PANEL, "active_tab": PANEL}],
                }
            )

    p = Moved()
    assert isinstance(p.ops.render(SHOW, scope=ALICE), SceneShown)
    result = DisplayStateProxy(p, p.access).snapshot(ALICE)
    assert not isinstance(result, OpError)
    assert result.scenes == {} and result.frames == []


def test_rest_move_return_and_owner_close() -> None:
    p = Placement()
    caller = Scope.in_process(DEFAULT_CONNECTION)
    p.seats[caller] = "blue"
    body = {
        "scene_id": "s",
        "elements": [{"kind": "text", "id": "t", "content": "secret"}],
    }
    with make_client(factory=p.factory, rooms=p.access) as client:
        assert client.put("/scenes/s", json=body).status_code == 200
        assert client.get("/scenes/s").status_code == 200
        p.seats[caller] = "gold"
        assert client.get("/scenes/s").status_code == 404
        assert client.get("/scenes").json()["scenes"] == []
        assert client.put("/scenes/s", json=body).status_code == 409
        p.seats[caller] = "blue"
        assert len(client.get("/scenes").json()["scenes"]) == 1
        del p.seats[caller]
        assert client.get("/scenes").status_code == 409
        assert client.delete("/scenes/s").status_code == 200
