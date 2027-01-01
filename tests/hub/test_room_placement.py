"""Drive placement through Display dispatch and real REST operations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import punt_lux.hub as hub
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.rest._fakes import DEFAULT_CONNECTION, SilentListener, make_client

if TYPE_CHECKING:
    import pytest

SESSION = "0a1b2c3d.1"
BLUE = "a" * 32
GOLD = "b" * 32


def test_status_without_scenes(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    monkeypatch.setattr(hub, "hub_display", factory.display)
    headers = {TerminalOrigin.HEADER: SESSION}
    client = make_client(factory=factory)
    assert client.get("/room", headers=headers).json() == {"room_id": None, "local": []}
    daemon = make_client(
        factory=factory,
        identity=ClientHeaders.to_wire(ClientIdentity.terminal_daemon(30)),
    )
    scene = f"terminal-{SESSION}"
    result = daemon.put(
        f"/scenes/{scene}",
        json={
            "scene_id": scene,
            "elements": [{"id": "shell", "kind": "terminal", "session": SESSION}],
        },
    )
    assert result.status_code == 200, result.text
    (sid,) = factory.display.live_scene_ids()
    frame = factory.display.frames.presentation_for(sid).frame_id
    generation = factory.display.frames.generation_of(frame)

    def move(room: str, serial: int) -> None:
        msg = RemoteEventHandlerInvocation(
            element_id=frame,
            scene_id=str(sid),
            action="room_placement",
            value={
                "room": room,
                "generation": generation.model_dump(),
                "serial": serial,
                "minimized": not room,
            },
        )
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation.from_dict(msg.to_dict())
        )

    move(BLUE, 1)
    rooms = factory.display.rooms
    scope = Scope.in_process(DEFAULT_CONNECTION).from_terminal(TerminalOrigin(SESSION))
    other = Scope.in_process(DEFAULT_CONNECTION).from_terminal(
        TerminalOrigin("0a1b2c3d.2")
    )
    blue_visit = rooms.revision_for(scope)
    other_visit = rooms.revision_for(other)
    assert client.get("/room", headers=headers).json() == {
        "room_id": BLUE,
        "local": ["rest-test"],
    }
    assert client.get("/room").json() == {"room_id": None, "local": []}
    move(GOLD, 2)
    gold_visit = rooms.revision_for(scope)
    assert gold_visit > blue_visit
    move("", 3)
    move(BLUE, 1)
    assert client.get("/room", headers=headers).json()["room_id"] is None
    move(GOLD, 4)
    assert rooms.revision_for(scope) > gold_visit
    assert rooms.revision_for(other) == other_visit
    assert client.get("/room", headers=headers).json()["room_id"] == GOLD
    owner = ClientIdentity.terminal_daemon(30)
    first, second = SilentListener(), SilentListener()
    for helper in (first, second):
        factory.lifecycle.attach(owner.connection_id, owner, helper, UNOBSERVED)
    factory.lifecycle.detach(owner.connection_id, first)
    assert client.get("/room", headers=headers).json()["room_id"] == GOLD
    assert factory.clients.session_of(owner.connection_id) is not None
    visit = rooms.revision_for(scope)
    factory.lifecycle.depart(DEFAULT_CONNECTION)
    assert rooms.revision_for(scope) > visit
    assert rooms.room_for(scope) is None
    assert client.get("/room", headers=headers).json()["room_id"] == GOLD
    assert rooms.revision_for(scope) > visit
    revision = factory.display.rooms.revision
    assert daemon.delete(f"/scenes/{scene}").status_code == 200
    assert client.get("/room", headers=headers).json()["room_id"] is None
    assert factory.display.rooms.revision > revision
    assert (
        daemon.put(
            f"/scenes/{scene}",
            json={
                "scene_id": scene,
                "elements": [{"id": "shell", "kind": "terminal", "session": SESSION}],
            },
        ).status_code
        == 200
    )
    move(BLUE, 20)
    assert client.get("/room", headers=headers).json()["room_id"] is None
