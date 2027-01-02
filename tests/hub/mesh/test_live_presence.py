"""Two independent Hub stores exchange only locally confirmed participants."""

from __future__ import annotations

import asyncio
import re
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.mesh.link import RoomMesh
from punt_lux.trust import CertificateAuthority
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.room_status import RemoteParticipant
from tests.hub.mesh.link.test_mesh import _node
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.wire.operations.room_status import RoomStatus

LAYOUT = "1" * 32
BLUE = "2" * 32
GOLD = "3" * 32


class Desk:
    """A real client with a writer window and an independently movable panel."""

    def __init__(self) -> None:
        self.factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        self.rooms = self.factory.display.rooms
        self.caller = Scope.in_process(DEFAULT_CONNECTION)
        self.serial = 0
        self.dial = ""
        self.client = make_client(factory=self.factory)
        for name in ("writer", "panel"):
            response = self.client.put(
                "/scenes/" + name,
                json={
                    "scene_id": name,
                    "elements": [
                        {"kind": "text", "id": "private", "content": "secret payload"}
                    ],
                },
            )
            assert response.is_success, response.text

    def move(
        self,
        room: str,
        *,
        name: str = "writer",
        docked: bool = False,
        layout: str = LAYOUT,
    ) -> None:
        self.serial += 1
        frame = ConnectionScopedId.compose(DEFAULT_CONNECTION, name)
        decision = RoomPlacement(
            room=room,
            layout_id=layout,
            generation=self.factory.display.frames.generation_of(frame),
            serial=self.serial,
            minimized=docked,
            user_placed=True,
        )
        assert self.rooms.receive(frame, frame, decision, received_on=self.dial)

    def reconnect(self, dial: str) -> None:
        self.dial = dial
        self.rooms.connected(dial)

    def status(self) -> RoomStatus:
        return self.rooms.status(self.caller)


def test_unplaced_caller_cannot_consult_or_acquire_a_remote_seat() -> None:
    desk = Desk()
    calls: list[tuple[str, str]] = []

    def remote(layout: str, room: str) -> tuple[RemoteParticipant, ...]:
        calls.append((layout, room))
        return (RemoteParticipant(hub_id="a" * 32, lifetime="b" * 32),)

    desk.rooms.bind_presence(lambda _: None, remote)
    assert not desk.status().remote
    assert not calls
    with desk.rooms.hold(desk.caller) as seat:
        assert seat is None
    desk.move(GOLD)
    assert len(desk.status().remote) == 1
    assert calls == [(LAYOUT, GOLD)]
    desk.move(GOLD, docked=True)
    assert not desk.status().remote
    assert calls == [(LAYOUT, GOLD)]
    assert not desk.rooms.placements(LAYOUT)


def test_projection_is_local_opaque_and_scoped_to_one_layout() -> None:
    desk = Desk()
    desk.move(BLUE)
    first = desk.rooms.placements(LAYOUT)
    (lifetime,) = first
    assert re.fullmatch("[a-f0-9]{32}", lifetime)
    assert first == {lifetime: BLUE}
    assert not desk.rooms.placements("4" * 32)
    desk.move(GOLD, name="panel", docked=True)
    assert desk.rooms.placements(LAYOUT) == first
    desk.move(GOLD)
    assert desk.rooms.placements(LAYOUT) == {lifetime: GOLD}
    desk.move(GOLD, docked=True)
    assert not desk.rooms.placements(LAYOUT)
    desk.move(BLUE)
    desk.factory.lifecycle.depart(DEFAULT_CONNECTION)
    assert not desk.rooms.placements(LAYOUT)
    assert desk.client.get("/room").is_success
    assert lifetime not in desk.rooms.placements(LAYOUT)


def test_new_layout_never_reuses_a_remote_participant_token() -> None:
    desk = Desk()
    desk.move(BLUE)
    (first,) = desk.rooms.placements(LAYOUT)
    desk.reconnect("new-display")
    desk.move(BLUE, layout="f" * 32)
    assert not desk.rooms.placements(LAYOUT)
    assert first not in desk.rooms.placements("f" * 32)


@pytest.mark.integration
def test_private_pair_with_real_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from punt_lux.hub.mesh.live_presence import LivePresence

    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    a, client = _node(tmp_path, ca, "a")
    b, server = _node(tmp_path, ca, "b")
    one, two = Desk(), Desk()
    one.move(BLUE)
    two.move(BLUE)

    async def run() -> None:
        with (
            LivePresence(one.rooms).running() as source,
            LivePresence(two.rooms).running() as sink,
        ):
            left = RoomMesh(a, client, source)
            right = RoomMesh(b, server, sink)
            right.update(LAYOUT, 1, [a, b])
            left.update(LAYOUT, 1, [a, b])
            try:
                while not two.status().remote or not one.status().remote:
                    await asyncio.sleep(0.01)
                (alice,) = two.status().remote
                assert alice.hub_id == a.instance_id
                with monkeypatch.context() as clock:
                    # Advance only the synchronous reader. No real-time wait and
                    # no interference with TLS, the event loop, or other readers.
                    clock.setattr(
                        "punt_lux.hub.mesh.dispatch.time",
                        SimpleNamespace(monotonic=lambda: time.monotonic() + 31),
                    )
                    assert two.status().remote == ()
                    assert two.status().room_id == BLUE
                assert source.members(LAYOUT, b.instance_id) == two.rooms.placements(
                    LAYOUT
                )
                assert two.status().local == ("rest-test",)
                assert alice.lifetime in one.rooms.placements(LAYOUT)
                assert len(two.rooms.placements(LAYOUT)) == 1
                await asyncio.to_thread(one.move, GOLD)
                while two.status().remote:
                    await asyncio.sleep(0.01)
                assert not one.status().remote
                assert two.rooms.room_for(two.caller) == BLUE
                two.move(GOLD)
                while not two.status().remote:
                    await asyncio.sleep(0.01)
                assert two.status().remote == (alice,)
                one.move(BLUE, name="panel", docked=True)
                assert two.status().remote == (alice,)
                one.move(GOLD, docked=True)
                while two.status().remote:
                    await asyncio.sleep(0.01)
                assert one.status().room_id is None and not one.status().remote
                assert one.rooms.placements(LAYOUT) == {}
                one.move(GOLD)
                while not two.status().remote:
                    await asyncio.sleep(0.01)
                one.reconnect("replacement")
                while two.status().remote:
                    await asyncio.sleep(0.01)
                assert not one.status().remote
                assert not one.rooms.placements(LAYOUT)
                other = "f" * 32
                one.move(GOLD, layout=other)
                assert one.status().room_id == GOLD
                assert not one.status().remote and not two.status().remote
                assert alice.lifetime not in one.rooms.placements(other)
                one.reconnect("original")
                one.move(GOLD)
                while not two.status().remote:
                    await asyncio.sleep(0.01)
                # A link failure must clear a currently visible peer, while
                # preserving local placement and the caller's existing stay.
                before = two.rooms.revision_for(two.caller)
                await left.close()
                while sink.members(LAYOUT, a.instance_id):
                    await asyncio.sleep(0.01)
                assert not two.status().remote
                assert two.rooms.revision_for(two.caller) == before
                assert two.rooms.room_for(two.caller) == GOLD
            finally:
                await asyncio.gather(left.close(), right.close())

    asyncio.run(asyncio.wait_for(run(), 15))
